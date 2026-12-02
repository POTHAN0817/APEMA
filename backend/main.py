from contextlib import asynccontextmanager
import logging
import os
import sys
from pathlib import Path
from typing import Optional

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

# Configure structured application logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("apema.api")

# Project root directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Add project root to Python path
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Import optimizer and simulation components using package paths
from optimization.apema_optimizer import APEMAOptimizer
from optimization.apema_modes import APEMA_MODES
from simulation.rolling_horizon_controller import RollingHorizonController
from backend.monitoring.monitoring_service import get_monitoring_service
from backend.monitoring.schemas import (
    EnergyReading,
    MonitoringStatus,
    MonitoringHistoryResponse,
)
from backend.devices.device_manager import get_device_manager
from backend.devices.schemas import (
    DeviceHistoryResponse,
    DeviceManagerStatusResponse,
    DeviceReadingResponse,
    DeviceSummary,
    OptimizerContextResponse,
    SystemSnapshotResponse,
)
from backend.forecasting_service import get_predictive_service


class RollingOptimizationRequest(BaseModel):
    mode: str = Field(default="balanced", description="APEMA operating mode")
    initial_soc: float = Field(
        default=0.50,
        ge=0.20,
        le=0.90,
        description="Initial battery SOC (0.20 to 0.90)",
    )
    simulation_duration: int = Field(
        default=24,
        ge=1,
        le=168,
        description="Simulation duration in hours",
    )
    optimization_horizon: int = Field(
        default=24,
        ge=1,
        le=48,
        description="Planning horizon in hours",
    )
    start_time: Optional[str] = Field(
        default=None,
        description="Start timestamp string",
    )
    use_device_state: bool = Field(
        default=False,
        description="Use validated current SOC from Digital Twin virtual BMS (read-only)",
    )
    forecast_model: str = Field(
        default="random_forest",
        description="Demand forecasting model ('random_forest', 'rf_advanced', or 'xgboost')",
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Initialize and run monitoring service telemetry loop
    logger.info("Starting APEMA Energy Management API and Monitoring Service...")
    service = get_monitoring_service()
    await service.start()
    try:
        yield
    finally:
        # Shutdown: Stop monitoring service gracefully
        logger.info("Shutting down APEMA Monitoring Service...")
        await service.stop()


# Initialize FastAPI
app = FastAPI(
    title="APEMA Energy Management API",
    description="Adaptive Price-Aware Energy Management Algorithm",
    version="1.0.0",
    lifespan=lifespan,
)


# Frontend connection settings (configurable via APEMA_ALLOWED_ORIGINS)
_raw_origins = os.getenv("APEMA_ALLOWED_ORIGINS", "*")
ALLOWED_ORIGINS = [
    origin.strip() for origin in _raw_origins.split(",") if origin.strip()
] or ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials="*" not in ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Optimizer input dataset
INPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "apema_optimizer_input.csv"
)


@app.get("/")
def home():
    """API health check and system metadata."""
    service = get_monitoring_service()
    return {
        "message": "Welcome to APEMA Energy Management API",
        "status": "running",
        "version": "1.0.0",
        "available_modes_count": len(APEMA_MODES),
        "monitoring_active": service.is_running,
    }


@app.get("/modes")
def get_modes():
    """Return available APEMA operating modes and their weights."""
    return {
        "available_modes": APEMA_MODES,
    }


@app.get("/optimize/{mode}")
def run_optimization(
    mode: str,
    use_device_state: bool = Query(
        default=False,
        description="Initialize optimizer SOC from validated Digital Twin virtual BMS state",
    ),
):
    """Execute static 24-hour MILP optimization for the requested APEMA mode."""
    try:
        if mode not in APEMA_MODES:
            logger.warning("Rejected optimization request for invalid mode: %s", mode)
            raise HTTPException(
                status_code=400,
                detail=f"Invalid APEMA operating mode: '{mode}'. Valid modes: {list(APEMA_MODES.keys())}",
            )

        if not INPUT_FILE.exists():
            logger.error("Optimizer input dataset missing at %s", INPUT_FILE)
            raise HTTPException(
                status_code=404,
                detail="Optimizer input dataset not found.",
            )

        try:
            data = pd.read_csv(INPUT_FILE)
        except pd.errors.EmptyDataError:
            logger.error("Optimizer input CSV is empty: %s", INPUT_FILE)
            raise HTTPException(
                status_code=422,
                detail="Optimizer input dataset is empty.",
            )

        initial_soc_override = None
        if use_device_state:
            ctx = get_device_manager().get_optimizer_context()
            if not ctx.is_valid_for_optimization:
                raise HTTPException(
                    status_code=422,
                    detail="Digital Twin device validation failed; cannot initialize optimizer from device telemetry.",
                )
            initial_soc_override = ctx.initial_soc

        optimizer = APEMAOptimizer(mode=mode)
        results, objective_value = optimizer.optimize(data, initial_soc=initial_soc_override)

        output_file = (
            PROJECT_ROOT
            / "results"
            / f"api_{mode}_results.csv"
        )
        output_file.parent.mkdir(parents=True, exist_ok=True)
        results.to_csv(output_file, index=False)

        logger.info(
            "Static optimization completed for mode=%s, grid_cost=%.2f INR",
            mode,
            float(results["grid_cost_inr"].sum()),
        )

        return {
            "mode": mode,
            "objective_value": float(objective_value),
            "total_grid_cost_inr": float(results["grid_cost_inr"].sum()),
            "battery_throughput_kwh": float(results["battery_throughput_kwh"].sum()),
            "final_soc_percent": float(results["battery_soc"].iloc[-1] * 100),
            "results_file": str(output_file),
        }

    except HTTPException:
        raise

    except ValueError as err:
        logger.warning("Validation error during static optimization: %s", err)
        raise HTTPException(status_code=422, detail=str(err))

    except Exception as error:
        logger.exception("Unhandled error during static optimization for mode=%s", mode)
        raise HTTPException(status_code=500, detail=str(error))


@app.post("/rolling-optimize")
def run_rolling_optimization(request: RollingOptimizationRequest):
    """Execute closed-loop Rolling-Horizon MPC optimization."""
    try:
        if request.mode not in APEMA_MODES:
            logger.warning("Rejected MPC request for invalid mode: %s", request.mode)
            raise HTTPException(
                status_code=400,
                detail=f"Invalid APEMA operating mode: '{request.mode}'. Valid modes: {list(APEMA_MODES.keys())}",
            )

        initial_soc = request.initial_soc
        if request.use_device_state:
            ctx = get_device_manager().get_optimizer_context()
            if not ctx.is_valid_for_optimization:
                raise HTTPException(
                    status_code=422,
                    detail="Digital Twin device validation failed; cannot initialize MPC from device telemetry.",
                )
            initial_soc = ctx.initial_soc

        logger.info(
            "Starting Rolling-Horizon MPC: mode=%s, initial_soc=%.2f, duration=%dh, horizon=%dh",
            request.mode,
            initial_soc,
            request.simulation_duration,
            request.optimization_horizon,
        )

        controller = RollingHorizonController(
            mode=request.mode,
            initial_soc=initial_soc,
            simulation_duration=request.simulation_duration,
            planning_horizon=request.optimization_horizon,
            start_time=request.start_time,
            forecast_model_type=request.forecast_model,
        )

        results = controller.run()
        if results.empty:
            raise HTTPException(
                status_code=500,
                detail="Rolling-horizon controller produced empty results.",
            )

        output_file = (
            PROJECT_ROOT
            / "results"
            / f"api_rolling_{request.mode}_results.csv"
        )
        controller.save_results(output_path=str(output_file))

        total_grid_cost = float(results["grid_cost_inr"].sum())
        total_throughput = float(results["battery_throughput_kwh"].sum())
        total_degradation_cost = float(results["degradation_cost_inr"].sum())
        final_soc = float(results["battery_soc"].iloc[-1] * 100)

        logger.info(
            "Rolling-Horizon MPC completed: mode=%s, steps=%d, grid_cost=%.2f INR",
            request.mode,
            len(results),
            total_grid_cost,
        )

        return {
            "simulation_status": "completed",
            "mode": request.mode,
            "total_grid_cost": total_grid_cost,
            "total_grid_cost_inr": total_grid_cost,
            "total_battery_throughput": total_throughput,
            "battery_throughput_kwh": total_throughput,
            "estimated_degradation_cost": total_degradation_cost,
            "degradation_cost_inr": total_degradation_cost,
            "final_soc": final_soc,
            "final_soc_percent": final_soc,
            "results_file": str(output_file),
            "number_of_iterations": len(results),
            "iterations_completed": len(results),
        }

    except HTTPException:
        raise

    except ValueError as err:
        logger.warning("Validation error during rolling MPC: %s", err)
        raise HTTPException(status_code=422, detail=str(err))

    except Exception as error:
        logger.exception("Unhandled error during rolling MPC for mode=%s", request.mode)
        raise HTTPException(status_code=500, detail=str(error))


# IMPORTANT: Static and more-specific /results/* routes MUST be registered BEFORE
# the parameterized /results/{mode} route so Starlette routes /results/comparison
# and /results/rolling/{mode} properly instead of matching {mode}="comparison".

@app.get("/results/comparison")
def get_comparison_results():
    """Download the multi-strategy MPC vs Static vs Baselines comparison CSV."""
    results_file = (
        PROJECT_ROOT
        / "results"
        / "mpc_vs_static_comparison.csv"
    )

    if not results_file.exists():
        logger.warning("Comparison CSV not found at %s", results_file)
        raise HTTPException(
            status_code=404,
            detail="Comparison benchmark results not found. Run simulation/compare_mpc_vs_static.py first.",
        )

    return FileResponse(
        path=results_file,
        media_type="text/csv",
        filename="mpc_vs_static_comparison.csv",
    )


@app.get("/results/rolling/{mode}")
def get_rolling_results(mode: str):
    """Download the hourly Rolling-Horizon MPC results CSV for the given mode."""
    if mode not in APEMA_MODES:
        raise HTTPException(
            status_code=404,
            detail=f"Invalid APEMA mode: '{mode}'.",
        )

    results_file = (
        PROJECT_ROOT
        / "results"
        / f"api_rolling_{mode}_results.csv"
    )

    if not results_file.exists():
        fallback_file = (
            PROJECT_ROOT
            / "results"
            / f"rolling_horizon_{mode}_results.csv"
        )
        if fallback_file.exists():
            results_file = fallback_file
        else:
            raise HTTPException(
                status_code=404,
                detail="Rolling-horizon optimization results not found. Run rolling optimization first.",
            )

    return FileResponse(
        path=results_file,
        media_type="text/csv",
        filename=f"apema_rolling_{mode}_results.csv",
    )


@app.get("/results/{mode}")
def get_optimization_results(mode: str):
    """Download the static optimization results CSV for the given mode."""
    if mode not in APEMA_MODES:
        raise HTTPException(
            status_code=404,
            detail=f"Invalid APEMA mode: '{mode}'.",
        )

    results_file = (
        PROJECT_ROOT
        / "results"
        / f"api_{mode}_results.csv"
    )

    if not results_file.exists():
        raise HTTPException(
            status_code=404,
            detail="Optimization results not found. Run optimization first.",
        )

    return FileResponse(
        path=results_file,
        media_type="text/csv",
        filename=f"apema_{mode}_results.csv",
    )


# ---------------------------------------------------------
# Real-Time Energy Monitoring Endpoints (Phase 9)
# ---------------------------------------------------------

@app.get("/monitoring/status", response_model=MonitoringStatus)
def get_monitoring_status():
    """Return status, telemetry health, and subscriber count."""
    service = get_monitoring_service()
    return service.get_status()


@app.get("/monitoring/latest", response_model=EnergyReading)
def get_monitoring_latest():
    """Return the most recent snapshot of energy metrics."""
    service = get_monitoring_service()
    return service.get_latest()


@app.get("/monitoring/history", response_model=MonitoringHistoryResponse)
def get_monitoring_history(limit: int = Query(default=100, ge=1, le=500)):
    """Return up to `limit` historical energy readings."""
    service = get_monitoring_service()
    return service.get_history(limit=limit)


@app.websocket("/ws/monitoring")
async def websocket_monitoring_endpoint(websocket: WebSocket):
    """
    WebSocket streaming endpoint for real-time dashboard telemetry.
    Pushes instantaneous energy metrics as JSON every tick.
    """
    service = get_monitoring_service()
    await service.connect(websocket)
    logger.info("WebSocket client connected (active=%d)", len(service.active_connections))
    try:
        while True:
            # Keep connection alive; accept any client messages/heartbeats
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        service.disconnect(websocket)
        logger.info("WebSocket client disconnected (active=%d)", len(service.active_connections))
    except Exception as exc:
        logger.warning("WebSocket connection error: %s", exc)
        service.disconnect(websocket)


# ---------------------------------------------------------
# Hardware-Independent Digital Twin / Virtual Devices API (Phase 11)
# ---------------------------------------------------------

@app.get("/devices")
def list_registered_devices():
    """Return all registered virtual/physical energy devices and their current metadata."""
    manager = get_device_manager()
    devices = manager.list_devices()
    all_simulated = all(d.is_simulated for d in devices) if devices else True
    return {
        "count": len(devices),
        "is_simulated": all_simulated,
        "data_source_label": "SIMULATED DIGITAL TWIN" if all_simulated else "MIXED / HARDWARE",
        "devices": devices,
    }


@app.get("/devices/status", response_model=DeviceManagerStatusResponse)
def get_devices_status():
    """Return central device manager availability, offline counts, and fault summary."""
    manager = get_device_manager()
    return manager.get_status()


@app.get("/devices/system-snapshot", response_model=SystemSnapshotResponse)
def get_devices_system_snapshot(step: bool = Query(default=True, description="Advance simulation step when polling")):
    """Return unified validated snapshot across Energy Meter, Solar Inverter, and Battery BMS."""
    manager = get_device_manager()
    return manager.get_system_snapshot(step_simulation=step)


@app.get("/devices/optimizer-context", response_model=OptimizerContextResponse)
def get_devices_optimizer_context():
    """Return read-only validated operating conditions suitable for APEMA optimizer initialization."""
    manager = get_device_manager()
    return manager.get_optimizer_context()


@app.get("/devices/{device_id}", response_model=DeviceSummary)
def get_device_details(device_id: str):
    """Return metadata and diagnostics for a specific registered device."""
    manager = get_device_manager()
    device = manager.get_device(device_id)
    if device is None:
        raise HTTPException(
            status_code=404,
            detail=f"Device '{device_id}' not found.",
        )
    return device.get_metadata()


@app.get("/devices/{device_id}/latest", response_model=DeviceReadingResponse)
def get_device_latest_reading(device_id: str):
    """Poll and validate the latest measurement snapshot from a specific device."""
    manager = get_device_manager()
    try:
        return manager.poll_device(device_id)
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail=f"Device '{device_id}' not found.",
        )
    except ConnectionError as err:
        raise HTTPException(
            status_code=503,
            detail=str(err),
        )


@app.get("/devices/{device_id}/history", response_model=DeviceHistoryResponse)
def get_device_history(
    device_id: str,
    limit: int = Query(default=100, ge=1, le=500),
):
    """Return historical telemetry frames recorded for a specific device."""
    manager = get_device_manager()
    device = manager.get_device(device_id)
    if device is None:
        raise HTTPException(
            status_code=404,
            detail=f"Device '{device_id}' not found.",
        )
    readings = device.get_history(limit=limit)
    return DeviceHistoryResponse(
        device_id=device.device_id,
        device_type=device.device_type,
        is_simulated=device.is_simulated,
        count=len(readings),
        readings=readings,
    )


# ---------------------------------------------------------
# Advanced Forecasting & Predictive Analytics API (Phase 12)
# ---------------------------------------------------------

@app.get("/forecast/models")
def get_forecast_models_comparison():
    """Return comparison of Persistence, Random Forest, XGBoost and MPC benchmarks."""
    try:
        return get_predictive_service().get_models_comparison()
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err))
    except Exception as err:
        logger.exception("Error retrieving forecast models comparison")
        raise HTTPException(status_code=500, detail=str(err))


@app.get("/forecast/demand")
def get_demand_forecast(
    model: str = Query(default="xgboost", description="'xgboost' or 'random_forest'"),
    horizon: int = Query(default=24, ge=1, le=72),
    start_timestamp: Optional[str] = Query(default="2017-09-01 00:00:00"),
):
    """Generate multi-step recursive demand forecast with prediction intervals."""
    try:
        return get_predictive_service().generate_demand_forecast(
            model_name=model,
            horizon=horizon,
            start_timestamp=start_timestamp,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err))
    except Exception as err:
        logger.exception("Error generating demand forecast")
        raise HTTPException(status_code=500, detail=str(err))


@app.get("/forecast/uncertainty")
def get_forecast_uncertainty(
    sample_limit: int = Query(default=168, ge=24, le=1000),
):
    """Return empirical prediction interval coverage/width evaluation and test intervals."""
    try:
        return get_predictive_service().get_uncertainty_summary(sample_limit=sample_limit)
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err))
    except Exception as err:
        logger.exception("Error retrieving forecast uncertainty metrics")
        raise HTTPException(status_code=500, detail=str(err))


@app.get("/forecast/evaluation")
def get_forecast_evaluation(
    sample_limit: int = Query(default=168, ge=24, le=1000),
):
    """Return detailed model evaluation metrics (MAE, RMSE, MAPE, sMAPE, R^2) & temporal breakdowns."""
    try:
        return get_predictive_service().get_evaluation_metrics(sample_limit=sample_limit)
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err))
    except Exception as err:
        logger.exception("Error retrieving forecast evaluation metrics")
        raise HTTPException(status_code=500, detail=str(err))


@app.get("/forecast/solar")
def get_solar_forecast_endpoint(
    scenario: str = Query(default="clear_sky", description="'clear_sky', 'partly_cloudy', or 'overcast'"),
    horizon: int = Query(default=24, ge=1, le=72),
):
    """Return simulated solar PV generation forecast under selected synthetic scenario."""
    try:
        return get_predictive_service().get_solar_forecast(scenario=scenario, horizon=horizon)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    except Exception as err:
        logger.exception("Error generating solar forecast")
        raise HTTPException(status_code=500, detail=str(err))


@app.get("/forecast/cost")
def get_energy_cost_forecast(
    mode: str = Query(default="balanced"),
    model: str = Query(default="xgboost"),
    solar_scenario: str = Query(default="clear_sky"),
    initial_soc: float = Query(default=0.50, ge=0.20, le=0.90),
):
    """Predict next 24h electricity cost, imports, peak demand, solar/battery contributions."""
    try:
        return get_predictive_service().get_cost_forecast(
            mode=mode,
            model_name=model,
            solar_scenario=solar_scenario,
            initial_soc=initial_soc,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err))
    except Exception as err:
        logger.exception("Error generating energy cost forecast")
        raise HTTPException(status_code=500, detail=str(err))


@app.get("/analytics/battery-predictive")
def get_battery_predictive_analytics_endpoint(
    mode: str = Query(default="balanced"),
):
    """Return predictive battery throughput, EFC, degradation projections, and proxy replacement cost."""
    try:
        return get_predictive_service().get_battery_predictive_analytics(mode=mode)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    except Exception as err:
        logger.exception("Error computing predictive battery analytics")
        raise HTTPException(status_code=500, detail=str(err))
