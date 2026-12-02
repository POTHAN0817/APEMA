"""
Backend Service Layer for APEMA Phase 12 Advanced Forecasting & Predictive Analytics.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import joblib
import pandas as pd

from evaluation.predictive_analytics import (
    compute_predictive_battery_analytics,
    forecast_24h_energy_cost,
)
from forecasting.feature_engineering import ADVANCED_FEATURE_COLUMNS, forecast_recursive
from forecasting.uncertainty import ResidualUncertaintyEstimator
from solar.solar_forecaster import PhysicalSolarForecaster, SYNTHETIC_SOLAR_SCENARIOS

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class PredictiveService:
    """Service coordinating forecast loading, prediction generation, uncertainty, and analytics."""

    def __init__(self) -> None:
        self.models_dir = PROJECT_ROOT / "forecasting" / "models"
        self.results_dir = PROJECT_ROOT / "results"
        self.data_path = PROJECT_ROOT / "data" / "processed" / "commercial_demand.csv"
        self._cached_models: Dict[str, Any] = {}

    def _load_metadata(self) -> Dict[str, Any]:
        meta_path = self.models_dir / "forecasting_metadata.json"
        if not meta_path.exists():
            raise FileNotFoundError(
                "Forecasting metadata not found. Run forecasting/advanced_demand_forecasting.py first."
            )
        with open(meta_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _load_model(self, model_name: str) -> Any:
        if model_name not in ("xgboost", "random_forest"):
            raise ValueError("Model must be 'xgboost' or 'random_forest'.")

        if model_name not in self._cached_models:
            filename = (
                "xgboost_demand_model.pkl"
                if model_name == "xgboost"
                else "rf_advanced_model.pkl"
            )
            path = self.models_dir / filename
            if not path.exists():
                raise FileNotFoundError(f"Model file not found: {path}")
            model = joblib.load(path)
            if hasattr(model, "n_jobs"):
                model.n_jobs = 1
            self._cached_models[model_name] = model
        return self._cached_models[model_name]

    def get_models_comparison(self) -> Dict[str, Any]:
        comp_path = self.results_dir / "forecast_model_comparison.csv"
        if not comp_path.exists():
            raise FileNotFoundError("Model comparison CSV not found.")
        comp_df = pd.read_csv(comp_path)
        meta = self._load_metadata()

        mpc_comp_path = self.results_dir / "mpc_rf_vs_xgb_comparison.csv"
        mpc_comparison: List[Dict[str, Any]] = []
        if mpc_comp_path.exists():
            mpc_comparison = pd.read_csv(mpc_comp_path).to_dict(orient="records")

        return {
            "selected_model": meta.get("selected_model", "xgboost"),
            "selection_criterion": meta.get("selection_criterion", "lowest_validation_rmse"),
            "split_sizes": meta.get("split_sizes", {}),
            "model_configs": meta.get("model_configs", {}),
            "metrics": comp_df.to_dict(orient="records"),
            "mpc_comparison": mpc_comparison,
        }

    def generate_demand_forecast(
        self,
        model_name: str = "xgboost",
        horizon: int = 24,
        start_timestamp: Optional[str] = "2017-09-01 00:00:00",
    ) -> Dict[str, Any]:
        meta = self._load_metadata()
        model = self._load_model(model_name)
        pattern_stats = meta.get("pattern_stats", {})
        uncertainty = ResidualUncertaintyEstimator.from_dict(meta.get("uncertainty_calibration", {}))

        raw_df = pd.read_csv(self.data_path)
        raw_df["timestamp"] = pd.to_datetime(raw_df["timestamp"])
        raw_df = raw_df.sort_values("timestamp").reset_index(drop=True)

        if start_timestamp:
            start_ts = pd.Timestamp(start_timestamp)
            hist_df = raw_df[raw_df["timestamp"] < start_ts]
            if len(hist_df) < 24:
                start_ts = raw_df["timestamp"].iloc[-horizon]
                hist_df = raw_df[raw_df["timestamp"] < start_ts]
        else:
            start_ts = raw_df["timestamp"].iloc[-1] + pd.Timedelta(hours=1)
            hist_df = raw_df

        past_demands = hist_df["demand"].tail(200).tolist()
        fc_df = forecast_recursive(
            model=model,
            start_timestamp=start_ts,
            horizon_hours=horizon,
            past_demands=past_demands,
            pattern_stats=pattern_stats,
            feature_columns=ADVANCED_FEATURE_COLUMNS,
        )

        hours_arr = pd.to_datetime(fc_df["timestamp"]).dt.hour.to_numpy(dtype=int)
        intervals = uncertainty.predict_intervals(fc_df["predicted_demand_kw"].to_numpy(), hours=hours_arr)

        # Attach actuals if window lies inside historical benchmark dataset
        actual_slice = raw_df[
            (raw_df["timestamp"] >= start_ts)
            & (raw_df["timestamp"] < start_ts + pd.Timedelta(hours=horizon))
        ]
        actual_map = {str(r["timestamp"]): float(r["demand"]) for _, r in actual_slice.iterrows()}

        series = []
        for i in range(len(fc_df)):
            ts_str = str(fc_df["timestamp"].iloc[i])
            series.append({
                "timestamp": ts_str,
                "predicted_demand_kw": round(float(fc_df["predicted_demand_kw"].iloc[i]), 2),
                "actual_demand_kw": round(actual_map[ts_str], 2) if ts_str in actual_map else None,
                "lower_80_kw": round(float(intervals["lower_80"].iloc[i]), 2),
                "upper_80_kw": round(float(intervals["upper_80"].iloc[i]), 2),
                "lower_95_kw": round(float(intervals["lower_95"].iloc[i]), 2),
                "upper_95_kw": round(float(intervals["upper_95"].iloc[i]), 2),
            })

        return {
            "model": model_name,
            "horizon_hours": horizon,
            "start_timestamp": str(start_ts),
            "dataset_source": "BDG2 Hog_office_Byron (Measured Benchmark Demand)",
            "uncertainty_note": "Empirical validation-residual prediction intervals; not guaranteed confidence bounds.",
            "forecast": series,
        }

    def get_uncertainty_summary(self, sample_limit: int = 168) -> Dict[str, Any]:
        meta = self._load_metadata()
        preds_path = self.results_dir / "forecast_test_predictions.csv"
        if not preds_path.exists():
            raise FileNotFoundError("Test predictions CSV not found.")
        df = pd.read_csv(preds_path).head(sample_limit)
        return {
            "selected_model": meta.get("selected_model", "xgboost"),
            "evaluation": meta.get("uncertainty_test_evaluation", {}),
            "sample_count": len(df),
            "series": df.to_dict(orient="records"),
        }

    def get_evaluation_metrics(self, sample_limit: int = 168) -> Dict[str, Any]:
        comp_path = self.results_dir / "forecast_model_comparison.csv"
        hourly_path = self.results_dir / "forecast_hourly_performance.csv"
        daily_path = self.results_dir / "forecast_daily_performance.csv"
        preds_path = self.results_dir / "forecast_test_predictions.csv"

        if not all(p.exists() for p in [comp_path, hourly_path, daily_path, preds_path]):
            raise FileNotFoundError("Evaluation artifacts incomplete. Run forecasting/advanced_demand_forecasting.py.")

        meta = self._load_metadata()
        preds_df = pd.read_csv(preds_path)

        return {
            "selected_model": meta.get("selected_model", "xgboost"),
            "split_sizes": meta.get("split_sizes", {}),
            "comparison_metrics": pd.read_csv(comp_path).to_dict(orient="records"),
            "hourly_performance": pd.read_csv(hourly_path).to_dict(orient="records"),
            "daily_performance": pd.read_csv(daily_path).to_dict(orient="records"),
            "test_predictions_sample": preds_df.head(sample_limit).to_dict(orient="records"),
        }

    def get_solar_forecast(
        self,
        scenario: str = "clear_sky",
        horizon: int = 24,
    ) -> Dict[str, Any]:
        forecaster = PhysicalSolarForecaster()
        df = forecaster.forecast(
            start_timestamp=pd.Timestamp("2018-01-01 00:00:00"),
            horizon_hours=horizon,
            scenario=scenario,
        )
        rows = []
        for _, r in df.iterrows():
            rows.append({
                "timestamp": str(r["timestamp"]),
                "irradiance_w_per_m2": float(r["irradiance_w_per_m2"]),
                "solar_generation_kw": float(r["solar_generation_kw"]),
                "scenario": str(r["scenario"]),
                "is_simulated": True,
            })

        return {
            "forecaster": forecaster.forecaster_name,
            "scenario": scenario,
            "scenario_description": SYNTHETIC_SOLAR_SCENARIOS[scenario]["description"],
            "available_scenarios": list(SYNTHETIC_SOLAR_SCENARIOS.keys()),
            "installed_capacity_kw": forecaster.capacity_kw,
            "total_daily_solar_kwh": round(float(df["solar_generation_kw"].sum()), 2),
            "peak_solar_kw": round(float(df["solar_generation_kw"].max()), 2),
            "is_simulated": True,
            "disclaimer": "Simulated solar generation from physical PV model; no real meteorological/PV dataset exists.",
            "forecast": rows,
        }

    def get_cost_forecast(
        self,
        mode: str = "balanced",
        model_name: str = "xgboost",
        solar_scenario: str = "clear_sky",
        initial_soc: float = 0.50,
    ) -> Dict[str, Any]:
        return forecast_24h_energy_cost(
            mode=mode,
            model_name=model_name,
            solar_scenario=solar_scenario,
            initial_soc=initial_soc,
        )

    def get_battery_predictive_analytics(self, mode: str = "balanced") -> Dict[str, Any]:
        return compute_predictive_battery_analytics(mode=mode)


_predictive_service_instance: Optional[PredictiveService] = None


def get_predictive_service() -> PredictiveService:
    global _predictive_service_instance
    if _predictive_service_instance is None:
        _predictive_service_instance = PredictiveService()
    return _predictive_service_instance
