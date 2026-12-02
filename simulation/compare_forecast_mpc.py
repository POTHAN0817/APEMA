"""
Controlled Rolling-Horizon MPC Benchmark (Phase 12):
Compares Random Forest vs. XGBoost demand forecasting inside RollingHorizonController
over an identical 24-hour evaluation period ('2017-09-01 00:00:00', initial_soc=0.50)
across all 5 APEMA operating modes.
"""

from pathlib import Path
import sys
import time
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from optimization.apema_modes import APEMA_MODES
from simulation.rolling_horizon_controller import RollingHorizonController


def run_forecast_mpc_comparison(
    start_time: str = "2017-09-01 00:00:00",
    simulation_duration: int = 24,
    initial_soc: float = 0.50,
) -> pd.DataFrame:
    rows = []
    for forecast_model_type in ["random_forest", "xgboost"]:
        for mode in APEMA_MODES:
            t0 = time.time()
            ctrl = RollingHorizonController(
                mode=mode,
                initial_soc=initial_soc,
                simulation_duration=simulation_duration,
                start_time=start_time,
                forecast_model_type=forecast_model_type,
            )
            res = ctrl.run()
            elapsed = time.time() - t0

            grid_cost = float(res["grid_cost_inr"].sum())
            throughput = float(res["battery_throughput_kwh"].sum())
            deg_cost = float(res["degradation_cost_inr"].sum())
            final_soc = float(res["battery_soc"].iloc[-1] * 100.0)
            solar_gen = float(res["solar_generation_kw"].sum())
            solar_used = float(res["solar_used_kw"].sum())
            solar_util = (solar_used / solar_gen * 100.0) if solar_gen > 0 else 0.0
            forecast_mae = float((res["actual_demand_kw"] - res["predicted_demand_kw"]).abs().mean())

            rows.append({
                "forecast_model": forecast_model_type,
                "mode": mode,
                "grid_cost_inr": round(grid_cost, 2),
                "battery_throughput_kwh": round(throughput, 2),
                "degradation_cost_inr": round(deg_cost, 2),
                "final_soc_percent": round(final_soc, 2),
                "solar_utilization_percent": round(solar_util, 2),
                "step1_forecast_mae_kw": round(forecast_mae, 2),
                "runtime_seconds": round(elapsed, 2),
            })

    out_df = pd.DataFrame(rows)
    out_path = PROJECT_ROOT / "results" / "mpc_rf_vs_xgb_comparison.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(out_path, index=False)
    return out_df


if __name__ == "__main__":
    df = run_forecast_mpc_comparison()
    print("\nAPEMA PHASE 12: MPC FORECAST MODEL COMPARISON (RF vs XGBoost)")
    print("=" * 88)
    print(df.to_string(index=False))
