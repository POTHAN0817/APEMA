"""
Causal Feature Engineering for APEMA Advanced Demand Forecasting (Phase 12).

All lagged and rolling statistics strictly use past observations (tau < t)
so no target leakage can occur during training, validation, testing, or
recursive multi-step MPC inference.
"""

import math
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd

ADVANCED_FEATURE_COLUMNS: List[str] = [
    "hour",
    "day_of_week",
    "month",
    "is_weekend",
    "hour_sin",
    "hour_cos",
    "lag_1",
    "lag_2",
    "lag_24",
    "lag_168",
    "rolling_mean_6h",
    "rolling_mean_24h",
    "rolling_std_24h",
    "hist_hour_dow_mean",
]


def compute_training_pattern_stats(train_df: pd.DataFrame) -> Dict[str, Any]:
    """
    Compute historical (hour, day_of_week) average demand strictly from the
    chronological training subset to prevent validation/test data leakage.
    """
    df = train_df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df["hour"] = df["timestamp"].dt.hour
    df["day_of_week"] = df["timestamp"].dt.day_of_week

    grouped = df.groupby(["hour", "day_of_week"])["demand"].mean()
    hour_dow_map = {f"{int(h)}_{int(d)}": float(val) for (h, d), val in grouped.items()}
    global_mean = float(df["demand"].mean())

    return {
        "hour_dow_mean": hour_dow_map,
        "global_mean": global_mean,
    }


def _lookup_pattern_mean(
    hours: pd.Series,
    dows: pd.Series,
    pattern_stats: Dict[str, Any],
) -> np.ndarray:
    mapping = pattern_stats.get("hour_dow_mean", {})
    fallback = float(pattern_stats.get("global_mean", 950.0))
    return np.array(
        [mapping.get(f"{int(h)}_{int(d)}", fallback) for h, d in zip(hours, dows)],
        dtype=float,
    )


def build_causal_features(
    df: pd.DataFrame,
    pattern_stats: Optional[Dict[str, Any]] = None,
    drop_na: bool = True,
) -> pd.DataFrame:
    """
    Construct strictly causal calendar, lag, and rolling features from a
    chronologically ordered DataFrame with columns ['timestamp', 'demand'].

    If `pattern_stats` is None, temporary global mean is NOT computed across future
    splits; caller should pass `compute_training_pattern_stats(train_raw)`.
    """
    work = df.copy()
    work["timestamp"] = pd.to_datetime(work["timestamp"])
    work = work.sort_values("timestamp").reset_index(drop=True)

    # Calendar features
    work["hour"] = work["timestamp"].dt.hour
    work["day_of_week"] = work["timestamp"].dt.day_of_week
    work["month"] = work["timestamp"].dt.month
    work["is_weekend"] = (work["day_of_week"] >= 5).astype(int)
    work["hour_sin"] = np.sin(2.0 * np.pi * work["hour"] / 24.0)
    work["hour_cos"] = np.cos(2.0 * np.pi * work["hour"] / 24.0)

    # Strictly causal lags (using shifted past values only)
    demand = work["demand"].astype(float)
    work["lag_1"] = demand.shift(1)
    work["lag_2"] = demand.shift(2)
    work["lag_24"] = demand.shift(24)
    work["lag_168"] = demand.shift(168)

    # Rolling statistics over past window ONLY (shifted by 1 step before rolling)
    past_demand = demand.shift(1)
    work["rolling_mean_6h"] = past_demand.rolling(window=6, min_periods=6).mean()
    work["rolling_mean_24h"] = past_demand.rolling(window=24, min_periods=24).mean()
    work["rolling_std_24h"] = past_demand.rolling(window=24, min_periods=24).std(ddof=0)

    if pattern_stats is not None:
        work["hist_hour_dow_mean"] = _lookup_pattern_mean(
            work["hour"], work["day_of_week"], pattern_stats
        )
    else:
        # Causal expanding mean fallback if pattern_stats not supplied
        work["hist_hour_dow_mean"] = past_demand.expanding(min_periods=1).mean()

    if drop_na:
        work = work.dropna(subset=ADVANCED_FEATURE_COLUMNS + ["demand"]).reset_index(drop=True)

    return work


def split_chronological(
    df: pd.DataFrame,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Split a chronologically sorted DataFrame into Train / Validation / Test
    without shuffling.
    """
    if train_ratio + val_ratio >= 1.0:
        raise ValueError("train_ratio + val_ratio must be < 1.0 to leave held-out test set.")

    ordered = df.copy()
    ordered["timestamp"] = pd.to_datetime(ordered["timestamp"])
    ordered = ordered.sort_values("timestamp").reset_index(drop=True)

    n = len(ordered)
    train_end = int(n * train_ratio)
    val_end = int(n * (train_ratio + val_ratio))

    train_df = ordered.iloc[:train_end].copy().reset_index(drop=True)
    val_df = ordered.iloc[train_end:val_end].copy().reset_index(drop=True)
    test_df = ordered.iloc[val_end:].copy().reset_index(drop=True)

    return train_df, val_df, test_df


def build_single_step_feature_row(
    timestamp: pd.Timestamp,
    history_buffer: List[float],
    pattern_stats: Optional[Dict[str, Any]] = None,
) -> Dict[str, float]:
    """
    Build a single causal feature dictionary for `timestamp` using ONLY
    `history_buffer`, ordered oldest -> newest, where history_buffer[-1] is t-1.
    """
    if not history_buffer:
        raise ValueError("history_buffer cannot be empty.")

    ts = pd.Timestamp(timestamp)
    n = len(history_buffer)

    lag_1 = float(history_buffer[-1])
    lag_2 = float(history_buffer[-2]) if n >= 2 else lag_1
    lag_24 = float(history_buffer[-24]) if n >= 24 else lag_1
    lag_168 = float(history_buffer[-168]) if n >= 168 else lag_24

    win_6 = history_buffer[-6:] if n >= 6 else history_buffer
    win_24 = history_buffer[-24:] if n >= 24 else history_buffer

    roll_mean_6 = float(np.mean(win_6))
    roll_mean_24 = float(np.mean(win_24))
    roll_std_24 = float(np.std(win_24, ddof=0))

    hour = int(ts.hour)
    dow = int(ts.day_of_week)
    month = int(ts.month)
    is_weekend = 1 if dow >= 5 else 0
    hour_sin = math.sin(2.0 * math.pi * hour / 24.0)
    hour_cos = math.cos(2.0 * math.pi * hour / 24.0)

    if pattern_stats:
        hist_mean = float(
            pattern_stats.get("hour_dow_mean", {}).get(
                f"{hour}_{dow}", pattern_stats.get("global_mean", roll_mean_24)
            )
        )
    else:
        hist_mean = roll_mean_24

    return {
        "hour": hour,
        "day_of_week": dow,
        "month": month,
        "is_weekend": is_weekend,
        "hour_sin": hour_sin,
        "hour_cos": hour_cos,
        "lag_1": lag_1,
        "lag_2": lag_2,
        "lag_24": lag_24,
        "lag_168": lag_168,
        "rolling_mean_6h": roll_mean_6,
        "rolling_mean_24h": roll_mean_24,
        "rolling_std_24h": roll_std_24,
        "hist_hour_dow_mean": hist_mean,
    }


def forecast_recursive(
    model: Any,
    start_timestamp: pd.Timestamp,
    horizon_hours: int,
    past_demands: List[float],
    pattern_stats: Optional[Dict[str, Any]] = None,
    feature_columns: List[str] = ADVANCED_FEATURE_COLUMNS,
) -> pd.DataFrame:
    """
    Generate multi-step recursive demand forecast using only causal past values
    and recursively appended model predictions.
    """
    if horizon_hours < 1:
        raise ValueError("horizon_hours must be >= 1.")
    if not past_demands:
        raise ValueError("past_demands must contain at least 1 historical demand value.")

    history = [float(x) for x in past_demands[-200:]]  # Keep recent 200h tail
    timestamps = pd.date_range(start=pd.Timestamp(start_timestamp), periods=horizon_hours, freq="h")

    rows = []
    for ts in timestamps:
        feat_dict = build_single_step_feature_row(ts, history, pattern_stats=pattern_stats)
        feat_df = pd.DataFrame([[feat_dict[col] for col in feature_columns]], columns=feature_columns)
        pred = float(model.predict(feat_df)[0])
        pred = max(0.0, pred)
        rows.append({
            "timestamp": ts,
            "predicted_demand_kw": round(pred, 4),
        })
        history.append(pred)

    return pd.DataFrame(rows)
