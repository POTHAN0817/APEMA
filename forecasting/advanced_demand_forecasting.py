"""
APEMA Phase 12: Advanced Demand Forecasting & Controlled Model Comparison.

Trains and compares:
1. Naive Persistence Baseline (lag_1)
2. Random Forest Regressor (engineered causal features, preserving existing demand_model.pkl)
3. XGBoost Regressor (tuned with early stopping on validation set)

Strict Chronological Split (no shuffling, no leakage):
- Train:      70%
- Validation: 15% (used for XGBoost early stopping, model selection & uncertainty calibration)
- Test:       15% (held out strictly for unbiased final evaluation)
"""

import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
import xgboost as xgb

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from forecasting.feature_engineering import (
    ADVANCED_FEATURE_COLUMNS,
    build_causal_features,
    compute_training_pattern_stats,
    forecast_recursive,
    split_chronological,
)
from forecasting.model_evaluation import (
    compute_regression_metrics,
    compute_temporal_breakdowns,
    generate_evaluation_plots,
)
from forecasting.uncertainty import ResidualUncertaintyEstimator


class AdvancedDemandForecastPipeline:
    """
    Reproducible pipeline for training, comparing, calibrating uncertainty,
    and persisting APEMA Phase 12 forecasting models.
    """

    def __init__(
        self,
        data_path: Optional[Path] = None,
        models_dir: Optional[Path] = None,
        results_dir: Optional[Path] = None,
    ):
        self.data_path = data_path or (PROJECT_ROOT / "data" / "processed" / "commercial_demand.csv")
        self.models_dir = models_dir or (PROJECT_ROOT / "forecasting" / "models")
        self.results_dir = results_dir or (PROJECT_ROOT / "results")
        self.plots_dir = self.results_dir / "plots"

    def run(self, generate_plots: bool = True) -> Dict[str, Any]:
        raw_df = pd.read_csv(self.data_path)
        raw_df["timestamp"] = pd.to_datetime(raw_df["timestamp"])
        raw_df = raw_df.sort_values("timestamp").reset_index(drop=True)

        # Split raw data chronologically FIRST so training pattern statistics never see val/test
        train_raw, _, _ = split_chronological(raw_df, train_ratio=0.70, val_ratio=0.15)
        pattern_stats = compute_training_pattern_stats(train_raw)

        # Build causal features across full sorted series (lag >= 1h, rolling shifted by 1h)
        feat_df = build_causal_features(raw_df, pattern_stats=pattern_stats, drop_na=True)
        train_df, val_df, test_df = split_chronological(feat_df, train_ratio=0.70, val_ratio=0.15)

        X_train = train_df[ADVANCED_FEATURE_COLUMNS]
        y_train = train_df["demand"].to_numpy(dtype=float)

        X_val = val_df[ADVANCED_FEATURE_COLUMNS]
        y_val = val_df["demand"].to_numpy(dtype=float)

        X_test = test_df[ADVANCED_FEATURE_COLUMNS]
        y_test = test_df["demand"].to_numpy(dtype=float)

        # ---------------------------------------------------------
        # 1. Naive Persistence Baseline (lag_1)
        # ---------------------------------------------------------
        t0 = time.time()
        val_pred_pers = val_df["lag_1"].to_numpy(dtype=float)
        test_pred_pers = test_df["lag_1"].to_numpy(dtype=float)
        pers_time = time.time() - t0

        # ---------------------------------------------------------
        # 2. Random Forest Regressor (same causal features)
        # ---------------------------------------------------------
        t0 = time.time()
        rf_model = RandomForestRegressor(
            n_estimators=150,
            max_depth=18,
            min_samples_leaf=2,
            random_state=42,
            n_jobs=-1,
        )
        rf_model.fit(X_train, y_train)
        rf_train_time = time.time() - t0
        # Set n_jobs=1 after fit for fast single-row inference without parallel overhead
        rf_model.n_jobs = 1
        val_pred_rf = rf_model.predict(X_val)
        test_pred_rf = rf_model.predict(X_test)

        # ---------------------------------------------------------
        # 3. XGBoost Regressor (early stopping on validation split)
        # ---------------------------------------------------------
        t0 = time.time()
        xgb_model = xgb.XGBRegressor(
            n_estimators=600,
            learning_rate=0.04,
            max_depth=6,
            subsample=0.85,
            colsample_bytree=0.85,
            reg_lambda=1.5,
            reg_alpha=0.2,
            random_state=42,
            n_jobs=1,
            early_stopping_rounds=40,
            eval_metric="rmse",
        )
        xgb_model.fit(
            X_train,
            y_train,
            eval_set=[(X_val, y_val)],
            verbose=False,
        )
        xgb_train_time = time.time() - t0
        val_pred_xgb = xgb_model.predict(X_val)
        test_pred_xgb = xgb_model.predict(X_test)

        # ---------------------------------------------------------
        # Evaluate Validation & Test Metrics Separately
        # ---------------------------------------------------------
        models_eval = {
            "persistence": {
                "display_name": "Naive Persistence (t-1h)",
                "val_pred": val_pred_pers,
                "test_pred": test_pred_pers,
                "train_seconds": pers_time,
                "config": {"strategy": "y_hat[t] = demand[t-1]"},
            },
            "random_forest": {
                "display_name": "Random Forest (Causal Features)",
                "val_pred": val_pred_rf,
                "test_pred": test_pred_rf,
                "train_seconds": rf_train_time,
                "config": {"n_estimators": 150, "max_depth": 18, "min_samples_leaf": 2},
            },
            "xgboost": {
                "display_name": "XGBoost Regressor",
                "val_pred": val_pred_xgb,
                "test_pred": test_pred_xgb,
                "train_seconds": xgb_train_time,
                "config": {
                    "n_estimators": 600,
                    "best_iteration": int(getattr(xgb_model, "best_iteration", 600)),
                    "learning_rate": 0.04,
                    "max_depth": 6,
                    "subsample": 0.85,
                    "colsample_bytree": 0.85,
                },
            },
        }

        comparison_rows: List[Dict[str, Any]] = []
        val_rmse_scores: Dict[str, float] = {}

        for key, info in models_eval.items():
            val_m = compute_regression_metrics(y_val, info["val_pred"])
            test_m = compute_regression_metrics(y_test, info["test_pred"])
            val_rmse_scores[key] = val_m["rmse"]

            comparison_rows.append({
                "model": key,
                "display_name": info["display_name"],
                "split": "validation",
                **val_m,
                "train_seconds": round(info["train_seconds"], 3),
            })
            comparison_rows.append({
                "model": key,
                "display_name": info["display_name"],
                "split": "test",
                **test_m,
                "train_seconds": round(info["train_seconds"], 3),
            })

        # Select best model strictly from VALIDATION performance (lowest validation RMSE)
        selected_model_key = min(val_rmse_scores, key=val_rmse_scores.get)
        selected_info = models_eval[selected_model_key]

        comparison_df = pd.DataFrame(comparison_rows)

        # ---------------------------------------------------------
        # Calibrate Uncertainty strictly on Validation Residuals
        # ---------------------------------------------------------
        uncertainty = ResidualUncertaintyEstimator()
        uncertainty.fit(
            y_true_val=y_val,
            y_pred_val=selected_info["val_pred"],
            hours_val=val_df["hour"].to_numpy(dtype=int),
        )
        uncertainty_eval = uncertainty.evaluate_coverage(
            y_true=y_test,
            y_pred=selected_info["test_pred"],
            hours=test_df["hour"].to_numpy(dtype=int),
        )
        test_intervals = uncertainty.predict_intervals(
            selected_info["test_pred"],
            hours=test_df["hour"].to_numpy(dtype=int),
        )

        # Temporal error breakdowns for the selected model on held-out test set
        breakdowns = compute_temporal_breakdowns(
            timestamps=test_df["timestamp"],
            y_true=y_test,
            y_pred=selected_info["test_pred"],
        )

        # ---------------------------------------------------------
        # Save Models & Artifacts (Preserving existing demand_model.pkl)
        # ---------------------------------------------------------
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.results_dir.mkdir(parents=True, exist_ok=True)

        joblib.dump(xgb_model, self.models_dir / "xgboost_demand_model.pkl")
        joblib.dump(rf_model, self.models_dir / "rf_advanced_model.pkl")

        metadata = {
            "selected_model": selected_model_key,
            "selection_criterion": "lowest_validation_rmse",
            "feature_columns": ADVANCED_FEATURE_COLUMNS,
            "pattern_stats": pattern_stats,
            "uncertainty_calibration": uncertainty.to_dict(),
            "uncertainty_test_evaluation": uncertainty_eval,
            "split_sizes": {
                "total_feature_rows": int(len(feat_df)),
                "train_rows": int(len(train_df)),
                "validation_rows": int(len(val_df)),
                "test_rows": int(len(test_df)),
                "train_range": [str(train_df["timestamp"].iloc[0]), str(train_df["timestamp"].iloc[-1])],
                "validation_range": [str(val_df["timestamp"].iloc[0]), str(val_df["timestamp"].iloc[-1])],
                "test_range": [str(test_df["timestamp"].iloc[0]), str(test_df["timestamp"].iloc[-1])],
            },
            "model_configs": {k: v["config"] for k, v in models_eval.items()},
        }
        with open(self.models_dir / "forecasting_metadata.json", "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2)

        comparison_df.to_csv(self.results_dir / "forecast_model_comparison.csv", index=False)
        breakdowns["hourly"].to_csv(self.results_dir / "forecast_hourly_performance.csv", index=False)
        breakdowns["daily"].to_csv(self.results_dir / "forecast_daily_performance.csv", index=False)
        pd.DataFrame([uncertainty_eval]).to_csv(
            self.results_dir / "forecast_uncertainty_evaluation.csv", index=False
        )

        # Save test predictions table (with all 3 models + selected prediction intervals)
        test_preds_df = pd.DataFrame({
            "timestamp": test_df["timestamp"].astype(str),
            "hour": test_df["hour"],
            "actual_kw": np.round(y_test, 3),
            "persistence_kw": np.round(test_pred_pers, 3),
            "random_forest_kw": np.round(test_pred_rf, 3),
            "xgboost_kw": np.round(test_pred_xgb, 3),
            "selected_point_kw": np.round(test_intervals["point_forecast"], 3),
            "lower_80_kw": np.round(test_intervals["lower_80"], 3),
            "upper_80_kw": np.round(test_intervals["upper_80"], 3),
            "lower_95_kw": np.round(test_intervals["lower_95"], 3),
            "upper_95_kw": np.round(test_intervals["upper_95"], 3),
            "residual_kw": np.round(y_test - selected_info["test_pred"], 3),
        })
        test_preds_df.to_csv(self.results_dir / "forecast_test_predictions.csv", index=False)

        plot_paths: List[str] = []
        if generate_plots:
            plot_paths = generate_evaluation_plots(
                test_df=test_df,
                predictions_map={
                    "persistence": test_pred_pers,
                    "random_forest": test_pred_rf,
                    "xgboost": test_pred_xgb,
                },
                best_model_key=selected_model_key,
                comparison_df=comparison_df,
                intervals_df=test_intervals,
                hourly_df=breakdowns["hourly"],
                daily_df=breakdowns["daily"],
                plots_dir=self.plots_dir,
            )

        return {
            "selected_model": selected_model_key,
            "comparison": comparison_df.to_dict(orient="records"),
            "uncertainty_evaluation": uncertainty_eval,
            "split_sizes": metadata["split_sizes"],
            "plots_saved": plot_paths,
        }


if __name__ == "__main__":
    pipeline = AdvancedDemandForecastPipeline()
    summary = pipeline.run(generate_plots=True)
    print("\nAPEMA PHASE 12: DEMAND FORECASTING MODEL COMPARISON")
    print("=" * 72)
    print("Selected model (by validation RMSE):", summary["selected_model"])
    print("\nComparison Metrics:")
    print(pd.DataFrame(summary["comparison"]).to_string(index=False))
    print("\nUncertainty Evaluation (Held-out Test):")
    print(json.dumps(summary["uncertainty_evaluation"], indent=2))
