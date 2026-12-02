"""
APEMA Phase 12 Predictive Analytics:
1. Energy Cost Forecasting (combining demand forecast + uncertainty bounds + solar + TOU tariff)
2. Predictive Battery Analytics (throughput, EFC, multi-horizon degradation proxy & cost)

IMPORTANT:
- Electricity tariffs are illustrative synthetic schedules (INR 4.0 to 8.0 / kWh).
- Solar generation is simulated (100 kW capacity, 0.80 PR).
- Battery degradation & replacement metrics are mathematical throughput proxies, NOT measured SOH.
"""

import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
import joblib
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from battery.degradation_model import BatteryDegradationModel
from forecasting.feature_engineering import ADVANCED_FEATURE_COLUMNS, forecast_recursive
from forecasting.uncertainty import ResidualUncertaintyEstimator
from optimization.apema_modes import APEMA_MODES
from optimization.apema_optimizer import APEMAOptimizer
from optimization.degradation_settings import (
    ASSUMED_CYCLE_LIFE,
    BATTERY_CAPACITY_KWH,
    BATTERY_REPLACEMENT_COST_INR,
    DEGRADATION_COST_PER_KWH,
)
from solar.solar_forecaster import PhysicalSolarForecaster
from tariff.tariff_model import TariffModel


def compute_predictive_battery_analytics(
    mode: str = "balanced",
    results_df: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """
    Compute cumulative energy throughput, Equivalent Full Cycles (EFC),
    utilization, estimated replacement cost, and 1-day / 30-day / 365-day
    simulated degradation projections using APEMA's official degradation proxy.
    """
    if mode not in APEMA_MODES:
        raise ValueError(f"Unknown APEMA mode: {mode}")

    if results_df is None:
        # Prefer rolling API/canonical results if present, fallback to static API/canonical results
        candidates = [
            PROJECT_ROOT / "results" / f"api_rolling_{mode}_results.csv",
            PROJECT_ROOT / "results" / f"rolling_horizon_{mode}_results.csv",
            PROJECT_ROOT / "results" / f"api_{mode}_results.csv",
            PROJECT_ROOT / "results" / f"{mode}_results.csv",
        ]
        chosen = next((p for p in candidates if p.exists()), None)
        if chosen is None:
            # Run static optimization quickly on canonical input if no cached CSV exists
            input_df = pd.read_csv(PROJECT_ROOT / "data" / "processed" / "apema_optimizer_input.csv")
            opt = APEMAOptimizer(mode=mode)
            results_df, _ = opt.optimize(input_df)
            source_label = "fresh_static_optimization"
        else:
            results_df = pd.read_csv(chosen)
            source_label = chosen.name
    else:
        source_label = "provided_schedule"

    charge_kwh = float(results_df["battery_charge_kw"].sum())
    discharge_kwh = float(results_df["battery_discharge_kw"].sum())
    daily_throughput_kwh = charge_kwh + discharge_kwh
    hours_count = max(1, len(results_df))
    normalized_daily_throughput = daily_throughput_kwh * (24.0 / hours_count)

    deg_model = BatteryDegradationModel(
        battery_capacity_kwh=BATTERY_CAPACITY_KWH,
        cycle_life=ASSUMED_CYCLE_LIFE,
    )
    daily_deg_pct = deg_model.calculate_degradation(
        charge_energy=charge_kwh * (24.0 / hours_count),
        discharge_energy=discharge_kwh * (24.0 / hours_count),
    )
    daily_efc = normalized_daily_throughput / (2.0 * BATTERY_CAPACITY_KWH)

    # Usable energy capacity = 200 * (0.90 - 0.20) = 140 kWh
    usable_capacity_kwh = BATTERY_CAPACITY_KWH * 0.70
    # Daily utilization relative to 1 full usable charge+discharge cycle (2 * usable_capacity_kwh)
    utilization_percent = min(100.0, (normalized_daily_throughput / (2.0 * usable_capacity_kwh)) * 100.0)

    daily_replacement_cost_share = normalized_daily_throughput * DEGRADATION_COST_PER_KWH

    horizons = []
    for label, days in [("1_day", 1), ("30_days", 30), ("365_days", 365)]:
        proj_throughput = normalized_daily_throughput * days
        proj_efc = daily_efc * days
        proj_deg_pct = daily_deg_pct * days
        proj_soh_estimate = max(0.0, 100.0 - proj_deg_pct)
        proj_replacement_inr = proj_throughput * DEGRADATION_COST_PER_KWH
        horizons.append({
            "horizon": label,
            "days": days,
            "projected_throughput_kwh": round(proj_throughput, 2),
            "projected_efc": round(proj_efc, 4),
            "projected_degradation_percent": round(proj_deg_pct, 5),
            "projected_estimated_soh_percent": round(proj_soh_estimate, 4),
            "estimated_replacement_cost_inr": round(proj_replacement_inr, 2),
        })

    # Also build cross-mode summary for dashboard comparison
    mode_projections: List[Dict[str, Any]] = []
    for m in APEMA_MODES:
        m_candidates = [
            PROJECT_ROOT / "results" / f"rolling_horizon_{m}_results.csv",
            PROJECT_ROOT / "results" / f"{m}_results.csv",
        ]
        m_path = next((p for p in m_candidates if p.exists()), None)
        if m_path is not None:
            mdf = pd.read_csv(m_path)
            m_tp = float((mdf["battery_charge_kw"].sum() + mdf["battery_discharge_kw"].sum()) * (24.0 / max(1, len(mdf))))
            m_efc = m_tp / (2.0 * BATTERY_CAPACITY_KWH)
            m_deg = (m_efc / ASSUMED_CYCLE_LIFE) * 100.0
            mode_projections.append({
                "mode": m,
                "daily_throughput_kwh": round(m_tp, 2),
                "daily_efc": round(m_efc, 4),
                "annual_degradation_percent": round(m_deg * 365.0, 4),
                "annual_replacement_cost_inr": round(m_tp * 365.0 * DEGRADATION_COST_PER_KWH, 2),
            })

    return {
        "mode": mode,
        "source_schedule": source_label,
        "battery_capacity_kwh": BATTERY_CAPACITY_KWH,
        "assumed_cycle_life": ASSUMED_CYCLE_LIFE,
        "illustrative_replacement_cost_inr": BATTERY_REPLACEMENT_COST_INR,
        "degradation_cost_per_kwh_inr": DEGRADATION_COST_PER_KWH,
        "daily_charge_kwh": round(charge_kwh * (24.0 / hours_count), 2),
        "daily_discharge_kwh": round(discharge_kwh * (24.0 / hours_count), 2),
        "daily_throughput_kwh": round(normalized_daily_throughput, 2),
        "daily_efc": round(daily_efc, 5),
        "daily_degradation_percent": round(daily_deg_pct, 6),
        "battery_utilization_percent": round(utilization_percent, 2),
        "daily_replacement_cost_share_inr": round(daily_replacement_cost_share, 2),
        "projections": horizons,
        "mode_comparison": mode_projections,
        "is_proxy_estimate": True,
        "disclaimer": (
            "Mathematical throughput-based degradation proxy using illustrative cycle life (4000 cycles) "
            "and replacement cost (INR 100,000); NOT a measured battery State of Health (SOH)."
        ),
    }


def forecast_24h_energy_cost(
    mode: str = "balanced",
    model_name: str = "xgboost",
    solar_scenario: str = "clear_sky",
    initial_soc: float = 0.50,
    eval_start_timestamp: Optional[str] = "2017-09-01 00:00:00",
) -> Dict[str, Any]:
    """
    Forecast next 24-hour energy dispatch & cost using the selected demand model
    (with validation-calibrated prediction intervals), PhysicalSolarForecaster,
    and illustrative TariffModel, and compare against actual historical outcome
    when `eval_start_timestamp` lies in the held-out historical dataset.
    """
    if mode not in APEMA_MODES:
        raise ValueError(f"Unknown APEMA mode: {mode}")

    demand_df = pd.read_csv(PROJECT_ROOT / "data" / "processed" / "commercial_demand.csv")
    demand_df["timestamp"] = pd.to_datetime(demand_df["timestamp"])
    demand_df = demand_df.sort_values("timestamp").reset_index(drop=True)

    meta_path = PROJECT_ROOT / "forecasting" / "models" / "forecasting_metadata.json"
    with open(meta_path, "r", encoding="utf-8") as f:
        metadata = json.load(f)

    pattern_stats = metadata.get("pattern_stats", {})
    uncertainty = ResidualUncertaintyEstimator.from_dict(metadata.get("uncertainty_calibration", {}))

    if eval_start_timestamp:
        start_ts = pd.Timestamp(eval_start_timestamp)
        hist_slice = demand_df[demand_df["timestamp"] < start_ts]
        if len(hist_slice) < 24:
            start_ts = demand_df["timestamp"].iloc[-24]
            hist_slice = demand_df[demand_df["timestamp"] < start_ts]
    else:
        start_ts = demand_df["timestamp"].iloc[-1] + pd.Timedelta(hours=1)
        hist_slice = demand_df

    past_demands = hist_slice["demand"].tail(200).tolist()

    # Generate 24h demand forecast
    if model_name == "xgboost":
        model_path = PROJECT_ROOT / "forecasting" / "models" / "xgboost_demand_model.pkl"
        model = joblib.load(model_path)
        fc_df = forecast_recursive(
            model=model,
            start_timestamp=start_ts,
            horizon_hours=24,
            past_demands=past_demands,
            pattern_stats=pattern_stats,
            feature_columns=ADVANCED_FEATURE_COLUMNS,
        )
    elif model_name == "random_forest":
        model_path = PROJECT_ROOT / "forecasting" / "models" / "rf_advanced_model.pkl"
        model = joblib.load(model_path)
        if hasattr(model, "n_jobs"):
            model.n_jobs = 1
        fc_df = forecast_recursive(
            model=model,
            start_timestamp=start_ts,
            horizon_hours=24,
            past_demands=past_demands,
            pattern_stats=pattern_stats,
            feature_columns=ADVANCED_FEATURE_COLUMNS,
        )
    else:
        raise ValueError("model_name must be 'xgboost' or 'random_forest'.")

    hours_arr = pd.to_datetime(fc_df["timestamp"]).dt.hour.to_numpy(dtype=int)
    intervals = uncertainty.predict_intervals(fc_df["predicted_demand_kw"].to_numpy(), hours=hours_arr)

    solar_fc = PhysicalSolarForecaster().forecast(
        start_timestamp=start_ts,
        horizon_hours=24,
        scenario=solar_scenario,
    )
    tariff_model = TariffModel()
    tariffs = [float(tariff_model.get_price(int(ts.hour))) for ts in pd.to_datetime(fc_df["timestamp"])]

    opt_input = pd.DataFrame({
        "timestamp": fc_df["timestamp"],
        "demand_kw": fc_df["predicted_demand_kw"],
        "solar_kw": solar_fc["solar_generation_kw"],
        "tariff_inr_per_kwh": tariffs,
    })

    optimizer = APEMAOptimizer(mode=mode, initial_soc=initial_soc)
    opt_res, _ = optimizer.optimize(opt_input)

    projected_grid_cost = float(opt_res["grid_cost_inr"].sum())
    projected_grid_import = float(opt_res["grid_import_kw"].sum())
    projected_demand_kwh = float(opt_res["demand_kw"].sum())
    projected_solar_used = float(opt_res["solar_used_kw"].sum())
    projected_solar_total = float(opt_res["solar_kw"].sum())
    projected_battery_discharge = float(opt_res["battery_discharge_kw"].sum())
    projected_peak_demand = float(opt_res["demand_kw"].max())

    # Uncertainty cost range (evaluating 80% lower/upper demand bounds with fixed dispatch)
    lower_opt_in = opt_input.copy()
    lower_opt_in["demand_kw"] = intervals["lower_80"]
    upper_opt_in = opt_input.copy()
    upper_opt_in["demand_kw"] = intervals["upper_80"]
    low_res, _ = APEMAOptimizer(mode=mode, initial_soc=initial_soc).optimize(lower_opt_in)
    high_res, _ = APEMAOptimizer(mode=mode, initial_soc=initial_soc).optimize(upper_opt_in)

    # Compare against actual historical outcome on the same 24h window if available
    actual_slice = demand_df[
        (demand_df["timestamp"] >= start_ts)
        & (demand_df["timestamp"] < start_ts + pd.Timedelta(hours=24))
    ]
    actual_comparison: Optional[Dict[str, Any]] = None
    if len(actual_slice) == 24:
        actual_opt_in = pd.DataFrame({
            "timestamp": actual_slice["timestamp"].values,
            "demand_kw": actual_slice["demand"].to_numpy(dtype=float),
            "solar_kw": solar_fc["solar_generation_kw"].to_numpy(dtype=float),
            "tariff_inr_per_kwh": tariffs,
        })
        act_res, _ = APEMAOptimizer(mode=mode, initial_soc=initial_soc).optimize(actual_opt_in)
        actual_cost = float(act_res["grid_cost_inr"].sum())
        actual_comparison = {
            "actual_grid_cost_inr": round(actual_cost, 2),
            "actual_demand_kwh": round(float(act_res["demand_kw"].sum()), 2),
            "actual_peak_demand_kw": round(float(act_res["demand_kw"].max()), 2),
            "actual_grid_import_kwh": round(float(act_res["grid_import_kw"].sum()), 2),
            "cost_forecast_error_inr": round(projected_grid_cost - actual_cost, 2),
            "cost_forecast_error_percent": round(
                ((projected_grid_cost - actual_cost) / actual_cost) * 100.0 if actual_cost > 0 else 0.0,
                2,
            ),
        }

    hourly_rows = []
    for i in range(24):
        hourly_rows.append({
            "timestamp": str(opt_res["timestamp"].iloc[i]),
            "predicted_demand_kw": round(float(opt_res["demand_kw"].iloc[i]), 2),
            "lower_80_kw": round(float(intervals["lower_80"].iloc[i]), 2),
            "upper_80_kw": round(float(intervals["upper_80"].iloc[i]), 2),
            "solar_kw": round(float(opt_res["solar_kw"].iloc[i]), 2),
            "tariff_inr_per_kwh": round(float(tariffs[i]), 2),
            "grid_import_kw": round(float(opt_res["grid_import_kw"].iloc[i]), 2),
            "grid_cost_inr": round(float(opt_res["grid_cost_inr"].iloc[i]), 2),
            "battery_charge_kw": round(float(opt_res["battery_charge_kw"].iloc[i]), 2),
            "battery_discharge_kw": round(float(opt_res["battery_discharge_kw"].iloc[i]), 2),
            "battery_soc_percent": round(float(opt_res["battery_soc"].iloc[i] * 100.0), 2),
        })

    return {
        "mode": mode,
        "forecast_model": model_name,
        "solar_scenario": solar_scenario,
        "start_timestamp": str(start_ts),
        "projected_24h_grid_cost_inr": round(projected_grid_cost, 2),
        "projected_cost_lower_80_inr": round(float(low_res["grid_cost_inr"].sum()), 2),
        "projected_cost_upper_80_inr": round(float(high_res["grid_cost_inr"].sum()), 2),
        "projected_demand_kwh": round(projected_demand_kwh, 2),
        "projected_peak_demand_kw": round(projected_peak_demand, 2),
        "expected_grid_import_kwh": round(projected_grid_import, 2),
        "solar_contribution_kwh": round(projected_solar_used, 2),
        "solar_utilization_percent": round(
            (projected_solar_used / projected_solar_total * 100.0) if projected_solar_total > 0 else 0.0,
            2,
        ),
        "battery_contribution_kwh": round(projected_battery_discharge, 2),
        "actual_outcome_comparison": actual_comparison,
        "hourly_forecast": hourly_rows,
        "disclosures": {
            "tariff": "Illustrative synthetic Time-of-Use tariff (INR 4.0 to 8.0/kWh); not an official utility tariff.",
            "solar": "Simulated PV generation from PhysicalSolarForecaster (100 kW, PR 0.80); not measured PV telemetry.",
        },
    }
