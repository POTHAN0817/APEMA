"""
Forecasting Model Evaluation Metrics and Diagnostic Plot Generation (Phase 12).

Implements:
- MAE, RMSE, safe MAPE (handles zero / near-zero actuals), sMAPE, R^2
- Hourly and daily aggregated error analysis
- Publication-quality evaluation plots saved to results/plots/
"""

from pathlib import Path
from typing import Dict, List, Optional
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score


def compute_regression_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    epsilon: float = 1e-6,
) -> Dict[str, float]:
    """
    Compute MAE, RMSE, safe MAPE, sMAPE, and R^2.
    For MAPE, observations with |y_true| <= epsilon are excluded to prevent division by zero.
    """
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)

    if len(yt) == 0:
        raise ValueError("Cannot compute metrics on empty arrays.")

    mae = float(mean_absolute_error(yt, yp))
    rmse = float(np.sqrt(mean_squared_error(yt, yp)))
    r2 = float(r2_score(yt, yp)) if len(yt) > 1 and np.std(yt) > 0 else 0.0

    # Safe MAPE handling zero / near-zero actuals
    non_zero_mask = np.abs(yt) > epsilon
    if np.any(non_zero_mask):
        mape = float(
            np.mean(np.abs((yt[non_zero_mask] - yp[non_zero_mask]) / yt[non_zero_mask])) * 100.0
        )
    else:
        mape = 0.0

    # Symmetric MAPE
    denom = (np.abs(yt) + np.abs(yp)) / 2.0
    valid_smape = denom > epsilon
    if np.any(valid_smape):
        smape = float(
            np.mean(np.abs(yt[valid_smape] - yp[valid_smape]) / denom[valid_smape]) * 100.0
        )
    else:
        smape = 0.0

    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "mape_percent": round(mape, 4),
        "smape_percent": round(smape, 4),
        "r2": round(r2, 4),
        "zero_or_near_zero_excluded": int(np.sum(~non_zero_mask)),
        "sample_count": int(len(yt)),
    }


def compute_temporal_breakdowns(
    timestamps: pd.Series,
    y_true: np.ndarray,
    y_pred: np.ndarray,
) -> Dict[str, pd.DataFrame]:
    """Compute hourly (0-23) and daily performance metrics."""
    df = pd.DataFrame({
        "timestamp": pd.to_datetime(timestamps),
        "actual": np.asarray(y_true, dtype=float),
        "predicted": np.asarray(y_pred, dtype=float),
    })
    df["abs_error"] = np.abs(df["actual"] - df["predicted"])
    df["sq_error"] = (df["actual"] - df["predicted"]) ** 2
    df["hour"] = df["timestamp"].dt.hour
    df["date"] = df["timestamp"].dt.date.astype(str)

    hourly = (
        df.groupby("hour")
        .agg(
            mean_actual_kw=("actual", "mean"),
            mean_predicted_kw=("predicted", "mean"),
            mae_kw=("abs_error", "mean"),
            rmse_kw=("sq_error", lambda s: float(np.sqrt(np.mean(s)))),
            samples=("actual", "count"),
        )
        .reset_index()
    )

    daily = (
        df.groupby("date")
        .agg(
            total_actual_kwh=("actual", "sum"),
            total_predicted_kwh=("predicted", "sum"),
            mae_kw=("abs_error", "mean"),
            rmse_kw=("sq_error", lambda s: float(np.sqrt(np.mean(s)))),
            samples=("actual", "count"),
        )
        .reset_index()
    )

    return {"hourly": hourly, "daily": daily}


def generate_evaluation_plots(
    test_df: pd.DataFrame,
    predictions_map: Dict[str, np.ndarray],
    best_model_key: str,
    comparison_df: pd.DataFrame,
    intervals_df: Optional[pd.DataFrame],
    hourly_df: pd.DataFrame,
    daily_df: pd.DataFrame,
    plots_dir: Path,
) -> List[str]:
    """Generate and save all Phase 12 forecast evaluation charts."""
    plots_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: List[str] = []

    ts = pd.to_datetime(test_df["timestamp"])
    y_true = test_df["demand"].to_numpy(dtype=float)
    y_best = np.asarray(predictions_map[best_model_key], dtype=float)

    # 1. Actual vs Predicted (7-day window in test set for crisp readability)
    window = min(168, len(test_df))
    plt.figure(figsize=(13, 5.5))
    plt.plot(ts.iloc[:window], y_true[:window], label="Actual Demand (BDG2)", color="#0f172a", linewidth=2.0)
    colors = {"xgboost": "#0284c7", "random_forest": "#10b981", "persistence": "#f97316"}
    for name, preds in predictions_map.items():
        plt.plot(
            ts.iloc[:window],
            preds[:window],
            label=name.replace("_", " ").title(),
            linestyle="--" if name == "persistence" else "-",
            alpha=0.85,
            color=colors.get(name, "#6366f1"),
        )
    plt.title("Actual vs. Predicted Commercial Building Demand (Held-Out Test Window)")
    plt.xlabel("Timestamp")
    plt.ylabel("Demand (kW)")
    plt.legend()
    plt.grid(alpha=0.25)
    plt.tight_layout()
    p1 = plots_dir / "forecast_actual_vs_predicted.png"
    plt.savefig(p1, dpi=220)
    plt.close()
    saved_paths.append(str(p1))

    # 2. Residuals & Error Distribution
    residuals = y_true - y_best
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    axes[0].scatter(y_best, residuals, alpha=0.25, s=12, color="#0284c7")
    axes[0].axhline(0.0, color="#ef4444", linestyle="--", linewidth=1.2)
    axes[0].set_title(f"Residuals vs. Predicted ({best_model_key.upper()})")
    axes[0].set_xlabel("Predicted Demand (kW)")
    axes[0].set_ylabel("Residual (Actual - Predicted, kW)")
    axes[0].grid(alpha=0.25)

    axes[1].hist(residuals, bins=45, color="#0ea5e9", edgecolor="#0f172a", alpha=0.85)
    axes[1].axvline(0.0, color="#ef4444", linestyle="--", linewidth=1.2)
    axes[1].set_title(f"Residual Error Distribution ({best_model_key.upper()})")
    axes[1].set_xlabel("Residual Error (kW)")
    axes[1].set_ylabel("Frequency")
    axes[1].grid(alpha=0.25)
    plt.tight_layout()
    p2 = plots_dir / "forecast_residuals_and_distribution.png"
    plt.savefig(p2, dpi=220)
    plt.close()
    saved_paths.append(str(p2))

    # 3. Hourly & Daily Forecasting Performance
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    axes[0].bar(hourly_df["hour"], hourly_df["mae_kw"], color="#38bdf8", label="MAE (kW)")
    axes[0].plot(hourly_df["hour"], hourly_df["rmse_kw"], color="#f43f5e", marker="o", label="RMSE (kW)")
    axes[0].set_title("Hourly Forecasting Error Profile (Test Set)")
    axes[0].set_xlabel("Hour of Day")
    axes[0].set_ylabel("Error (kW)")
    axes[0].legend()
    axes[0].grid(alpha=0.25)

    axes[1].plot(range(len(daily_df)), daily_df["mae_kw"], color="#8b5cf6", linewidth=1.8)
    axes[1].set_title("Daily Mean Absolute Error Across Held-Out Test Days")
    axes[1].set_xlabel("Test Day Index")
    axes[1].set_ylabel("Daily MAE (kW)")
    axes[1].grid(alpha=0.25)
    plt.tight_layout()
    p3 = plots_dir / "forecast_hourly_daily_performance.png"
    plt.savefig(p3, dpi=220)
    plt.close()
    saved_paths.append(str(p3))

    # 4. Model Comparison Chart (Test MAE & RMSE)
    test_comp = comparison_df[comparison_df["split"] == "test"].copy()
    x = np.arange(len(test_comp))
    width = 0.35
    plt.figure(figsize=(10, 5.5))
    plt.bar(x - width / 2, test_comp["mae"], width, label="MAE (kW)", color="#0284c7")
    plt.bar(x + width / 2, test_comp["rmse"], width, label="RMSE (kW)", color="#f97316")
    plt.xticks(x, test_comp["display_name"], rotation=15, ha="right")
    plt.title("Forecasting Model Comparison on Held-Out Test Split")
    plt.ylabel("Error (kW)")
    plt.legend()
    plt.grid(axis="y", alpha=0.25)
    plt.tight_layout()
    p4 = plots_dir / "forecast_model_comparison.png"
    plt.savefig(p4, dpi=220)
    plt.close()
    saved_paths.append(str(p4))

    # 5. Forecast Uncertainty Intervals Plot
    if intervals_df is not None and len(intervals_df) >= window:
        plt.figure(figsize=(13, 5.5))
        t_sub = ts.iloc[:window]
        plt.fill_between(
            t_sub,
            intervals_df["lower_95"].iloc[:window],
            intervals_df["upper_95"].iloc[:window],
            color="#bae6fd",
            alpha=0.5,
            label="95% Empirical Prediction Interval",
        )
        plt.fill_between(
            t_sub,
            intervals_df["lower_80"].iloc[:window],
            intervals_df["upper_80"].iloc[:window],
            color="#38bdf8",
            alpha=0.4,
            label="80% Empirical Prediction Interval",
        )
        plt.plot(t_sub, y_true[:window], color="#0f172a", linewidth=1.8, label="Actual Demand")
        plt.plot(t_sub, intervals_df["point_forecast"].iloc[:window], color="#0369a1", linestyle="--", linewidth=1.6, label="Point Forecast")
        plt.title("Demand Forecast with Empirical Validation-Residual Prediction Intervals")
        plt.xlabel("Timestamp")
        plt.ylabel("Demand (kW)")
        plt.legend()
        plt.grid(alpha=0.25)
        plt.tight_layout()
        p5 = plots_dir / "forecast_uncertainty_intervals.png"
        plt.savefig(p5, dpi=220)
        plt.close()
        saved_paths.append(str(p5))

    return saved_paths
