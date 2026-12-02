"""
Forecast Uncertainty Estimation & Empirical Prediction Interval Calibration.

Uses historical validation residuals (y_val - y_hat_val) to construct:
- 80% empirical prediction intervals (10th to 90th percentile quantiles)
- 95% empirical prediction intervals (2.5th to 97.5th percentile quantiles)
- Hour-of-day residual quantile scaling when hourly sample size suffices

Note: These are empirical validation-residual prediction intervals, NOT
distribution-free guaranteed confidence bounds under regime shifts.
"""

from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd


class ResidualUncertaintyEstimator:
    """
    Calibrates and applies empirical prediction intervals from validation residuals.
    """

    def __init__(self) -> None:
        self.global_quantiles: Dict[str, float] = {}
        self.hourly_quantiles: Dict[int, Dict[str, float]] = {}
        self.is_calibrated: bool = False

    def fit(
        self,
        y_true_val: np.ndarray,
        y_pred_val: np.ndarray,
        hours_val: Optional[np.ndarray] = None,
    ) -> "ResidualUncertaintyEstimator":
        """Calibrate residual quantiles strictly on validation predictions."""
        y_t = np.asarray(y_true_val, dtype=float)
        y_p = np.asarray(y_pred_val, dtype=float)
        residuals = y_t - y_p

        if len(residuals) == 0:
            raise ValueError("Cannot calibrate uncertainty estimator on empty validation residuals.")

        self.global_quantiles = {
            "q025": float(np.quantile(residuals, 0.025)),
            "q10": float(np.quantile(residuals, 0.10)),
            "q50": float(np.quantile(residuals, 0.50)),
            "q90": float(np.quantile(residuals, 0.90)),
            "q975": float(np.quantile(residuals, 0.975)),
            "residual_std": float(np.std(residuals, ddof=1)) if len(residuals) > 1 else 0.0,
            "residual_mean": float(np.mean(residuals)),
        }

        self.hourly_quantiles = {}
        if hours_val is not None and len(hours_val) == len(residuals):
            hrs = np.asarray(hours_val, dtype=int)
            for h in range(24):
                mask = hrs == h
                if np.sum(mask) >= 20:
                    hr_res = residuals[mask]
                    self.hourly_quantiles[h] = {
                        "q025": float(np.quantile(hr_res, 0.025)),
                        "q10": float(np.quantile(hr_res, 0.10)),
                        "q90": float(np.quantile(hr_res, 0.90)),
                        "q975": float(np.quantile(hr_res, 0.975)),
                    }

        self.is_calibrated = True
        return self

    def predict_intervals(
        self,
        y_pred: np.ndarray,
        hours: Optional[np.ndarray] = None,
    ) -> pd.DataFrame:
        """
        Compute lower and upper prediction interval bounds (80% and 95%)
        clipped at non-negative demand floor (0.0 kW).
        """
        if not self.is_calibrated:
            raise RuntimeError("ResidualUncertaintyEstimator must be fitted before calling predict_intervals.")

        preds = np.asarray(y_pred, dtype=float)
        n = len(preds)

        lower_80 = np.zeros(n, dtype=float)
        upper_80 = np.zeros(n, dtype=float)
        lower_95 = np.zeros(n, dtype=float)
        upper_95 = np.zeros(n, dtype=float)

        for i in range(n):
            q = self.global_quantiles
            if hours is not None and int(hours[i]) in self.hourly_quantiles:
                q = self.hourly_quantiles[int(hours[i])]

            lower_80[i] = max(0.0, preds[i] + q["q10"])
            upper_80[i] = max(lower_80[i], preds[i] + q["q90"])
            lower_95[i] = max(0.0, preds[i] + q["q025"])
            upper_95[i] = max(lower_95[i], preds[i] + q["q975"])

        return pd.DataFrame({
            "point_forecast": preds,
            "lower_80": lower_80,
            "upper_80": upper_80,
            "lower_95": lower_95,
            "upper_95": upper_95,
        })

    def evaluate_coverage(
        self,
        y_true: np.ndarray,
        y_pred: np.ndarray,
        hours: Optional[np.ndarray] = None,
    ) -> Dict[str, Any]:
        """Evaluate empirical coverage (%) and mean width (kW) on held-out test set."""
        intervals = self.predict_intervals(y_pred, hours=hours)
        y_t = np.asarray(y_true, dtype=float)

        in_80 = (y_t >= intervals["lower_80"].to_numpy()) & (y_t <= intervals["upper_80"].to_numpy())
        in_95 = (y_t >= intervals["lower_95"].to_numpy()) & (y_t <= intervals["upper_95"].to_numpy())

        width_80 = intervals["upper_80"].to_numpy() - intervals["lower_80"].to_numpy()
        width_95 = intervals["upper_95"].to_numpy() - intervals["lower_95"].to_numpy()

        return {
            "nominal_80_coverage_percent": 80.0,
            "empirical_80_coverage_percent": round(float(np.mean(in_80) * 100.0), 2),
            "mean_80_interval_width_kw": round(float(np.mean(width_80)), 2),
            "nominal_95_coverage_percent": 95.0,
            "empirical_95_coverage_percent": round(float(np.mean(in_95) * 100.0), 2),
            "mean_95_interval_width_kw": round(float(np.mean(width_95)), 2),
            "test_samples": int(len(y_t)),
            "note": "Empirical validation-residual prediction intervals; not guaranteed confidence bounds.",
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "global_quantiles": self.global_quantiles,
            "hourly_quantiles": {str(k): v for k, v in self.hourly_quantiles.items()},
            "is_calibrated": self.is_calibrated,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ResidualUncertaintyEstimator":
        est = cls()
        est.global_quantiles = {k: float(v) for k, v in data.get("global_quantiles", {}).items()}
        est.hourly_quantiles = {
            int(k): {qk: float(qv) for qk, qv in v.items()}
            for k, v in data.get("hourly_quantiles", {}).items()
        }
        est.is_calibrated = bool(data.get("is_calibrated", False))
        return est
