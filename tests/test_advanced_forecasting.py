"""
Phase 12 Automated Tests: Advanced AI Forecasting & Predictive Energy Management.
"""

import asyncio
import json
from pathlib import Path
import sys
import joblib
import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from evaluation.predictive_analytics import (
    compute_predictive_battery_analytics,
    forecast_24h_energy_cost,
)
from forecasting.feature_engineering import (
    ADVANCED_FEATURE_COLUMNS,
    build_causal_features,
    compute_training_pattern_stats,
    forecast_recursive,
    split_chronological,
)
from forecasting.model_evaluation import compute_regression_metrics
from forecasting.uncertainty import ResidualUncertaintyEstimator
from optimization.apema_modes import APEMA_MODES
from simulation.rolling_horizon_controller import RollingHorizonController
from solar.solar_forecaster import PhysicalSolarForecaster
from tests.test_api_integration import _asgi_request


@pytest.fixture(scope="module")
def raw_demand_df():
    df = pd.read_csv(PROJECT_ROOT / "data" / "processed" / "commercial_demand.csv")
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df.sort_values("timestamp").reset_index(drop=True)


def test_feature_generation_and_chronological_splitting(raw_demand_df):
    train_raw, val_raw, test_raw = split_chronological(raw_demand_df, train_ratio=0.70, val_ratio=0.15)
    assert len(train_raw) + len(val_raw) + len(test_raw) == len(raw_demand_df)
    assert train_raw["timestamp"].max() < val_raw["timestamp"].min()
    assert val_raw["timestamp"].max() < test_raw["timestamp"].min()

    stats = compute_training_pattern_stats(train_raw)
    feat_df = build_causal_features(raw_demand_df, pattern_stats=stats, drop_na=True)
    for col in ADVANCED_FEATURE_COLUMNS:
        assert col in feat_df.columns
    assert not feat_df[ADVANCED_FEATURE_COLUMNS].isnull().any().any()


def test_leakage_prevention_causal_invariance(raw_demand_df):
    """
    Mutating future demand values (in test period) must NEVER alter
    computed features for earlier validation/training timestamps.
    """
    train_raw, _, _ = split_chronological(raw_demand_df, train_ratio=0.70, val_ratio=0.15)
    stats = compute_training_pattern_stats(train_raw)

    base_feats = build_causal_features(raw_demand_df, pattern_stats=stats, drop_na=True)

    mutated = raw_demand_df.copy()
    cutoff_idx = int(len(mutated) * 0.85)
    mutated.loc[cutoff_idx:, "demand"] = 99999.0  # Extreme future corruption
    mut_feats = build_causal_features(mutated, pattern_stats=stats, drop_na=True)

    # All rows prior to cutoff_idx - 168 must be bit-for-bit identical
    check_end = cutoff_idx - 200
    assert np.allclose(
        base_feats[ADVANCED_FEATURE_COLUMNS].iloc[:check_end].to_numpy(),
        mut_feats[ADVANCED_FEATURE_COLUMNS].iloc[:check_end].to_numpy(),
        atol=1e-12,
    )


def test_random_forest_and_xgboost_predictions(raw_demand_df):
    xgb_path = PROJECT_ROOT / "forecasting" / "models" / "xgboost_demand_model.pkl"
    rf_path = PROJECT_ROOT / "forecasting" / "models" / "rf_advanced_model.pkl"
    meta_path = PROJECT_ROOT / "forecasting" / "models" / "forecasting_metadata.json"

    assert xgb_path.exists()
    assert rf_path.exists()
    assert meta_path.exists()
    # Existing Phase 2 RF model preserved
    assert (PROJECT_ROOT / "forecasting" / "models" / "demand_model.pkl").exists()

    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    xgb_model = joblib.load(xgb_path)
    rf_model = joblib.load(rf_path)
    if hasattr(rf_model, "n_jobs"):
        rf_model.n_jobs = 1

    past_200 = raw_demand_df["demand"].iloc[-224:-24].tolist()
    start_ts = raw_demand_df["timestamp"].iloc[-24]

    xgb_fc = forecast_recursive(xgb_model, start_ts, 24, past_200, pattern_stats=meta["pattern_stats"])
    rf_fc = forecast_recursive(rf_model, start_ts, 24, past_200, pattern_stats=meta["pattern_stats"])

    assert len(xgb_fc) == 24
    assert len(rf_fc) == 24
    assert (xgb_fc["predicted_demand_kw"] > 0).all()
    assert (rf_fc["predicted_demand_kw"] > 0).all()


def test_evaluation_metrics_handles_near_zero_actuals():
    y_true = np.array([0.0, 100.0, 200.0, 300.0])
    y_pred = np.array([5.0, 110.0, 190.0, 300.0])

    metrics = compute_regression_metrics(y_true, y_pred)
    assert metrics["zero_or_near_zero_excluded"] == 1
    assert np.isfinite(metrics["mape_percent"])
    assert np.isfinite(metrics["smape_percent"])
    assert metrics["mae"] == pytest.approx(6.25, abs=1e-4)
    assert metrics["r2"] > 0.9


def test_prediction_intervals_calibration_and_coverage():
    rng = np.random.default_rng(42)
    y_val_pred = np.full(480, 900.0)
    y_val_true = y_val_pred + rng.normal(0.0, 20.0, size=480)
    hours_val = np.tile(np.arange(24), 20)

    est = ResidualUncertaintyEstimator()
    est.fit(y_val_true, y_val_pred, hours_val=hours_val)

    y_test_pred = np.full(240, 920.0)
    y_test_true = y_test_pred + rng.normal(0.0, 20.0, size=240)
    hours_test = np.tile(np.arange(24), 10)

    intervals = est.predict_intervals(y_test_pred, hours=hours_test)
    assert (intervals["lower_95"] <= intervals["lower_80"]).all()
    assert (intervals["lower_80"] <= intervals["point_forecast"]).all()
    assert (intervals["point_forecast"] <= intervals["upper_80"]).all()
    assert (intervals["upper_80"] <= intervals["upper_95"]).all()

    cov = est.evaluate_coverage(y_test_true, y_test_pred, hours=hours_test)
    assert 60.0 <= cov["empirical_80_coverage_percent"] <= 95.0
    assert 80.0 <= cov["empirical_95_coverage_percent"] <= 100.0


def test_solar_forecast_constraints():
    forecaster = PhysicalSolarForecaster(capacity_kw=100.0, performance_ratio=0.80)
    for scenario in ["clear_sky", "partly_cloudy", "overcast"]:
        df = forecaster.forecast(pd.Timestamp("2018-01-01 00:00:00"), horizon_hours=24, scenario=scenario)
        assert len(df) == 24
        assert (df["is_simulated"] == True).all()  # noqa: E712
        assert (df["solar_generation_kw"] >= 0.0).all()
        assert (df["solar_generation_kw"] <= 100.0).all()
        # Night hours (0-4, 20-23) must be 0
        night = df[df["timestamp"].dt.hour.isin([0, 1, 2, 21, 22, 23])]
        assert (night["solar_generation_kw"] == 0.0).all()


def test_cost_prediction_and_battery_degradation_projections():
    cost_res = forecast_24h_energy_cost(mode="balanced", model_name="xgboost", solar_scenario="clear_sky")
    assert cost_res["projected_24h_grid_cost_inr"] > 0
    assert cost_res["projected_cost_lower_80_inr"] <= cost_res["projected_cost_upper_80_inr"]
    assert cost_res["expected_grid_import_kwh"] >= 0
    assert cost_res["actual_outcome_comparison"] is not None

    batt_res = compute_predictive_battery_analytics(mode="balanced")
    assert batt_res["is_proxy_estimate"] is True
    assert batt_res["daily_throughput_kwh"] >= 0
    assert batt_res["daily_efc"] >= 0
    assert len(batt_res["projections"]) == 3
    assert batt_res["projections"][2]["days"] == 365


@pytest.mark.parametrize("mode", list(APEMA_MODES.keys()))
def test_mpc_integration_xgboost_all_modes(mode):
    ctrl = RollingHorizonController(
        mode=mode,
        simulation_duration=3,
        forecast_model_type="xgboost",
        start_time="2017-09-01 00:00:00",
    )
    res = ctrl.run()
    assert len(res) == 3
    assert (res["grid_import_kw"] >= -1e-6).all()
    assert (res["battery_soc"] >= max(0.20, APEMA_MODES[mode]["reserve_soc"]) - 1e-4).all()
    assert (res["battery_soc"] <= 0.90 + 1e-4).all()
    lhs = res["grid_import_kw"] + res["solar_used_kw"] + res["battery_discharge_kw"]
    rhs = res["actual_demand_kw"] + res["battery_charge_kw"]
    assert np.allclose(lhs, rhs, atol=1e-3)


def test_asgi_phase12_predictive_endpoints():
    async def _run():
        endpoints = [
            "/forecast/models",
            "/forecast/demand?model=xgboost&horizon=24",
            "/forecast/uncertainty?sample_limit=48",
            "/forecast/evaluation?sample_limit=48",
            "/forecast/solar?scenario=partly_cloudy&horizon=24",
            "/forecast/cost?mode=balanced&model=xgboost",
            "/analytics/battery-predictive?mode=balanced",
        ]
        for ep in endpoints:
            st, _, body = await _asgi_request("GET", ep)
            assert st == 200, f"Endpoint {ep} returned {st}: {body.decode()}"

        # Invalid arguments return 400
        st, _, _ = await _asgi_request("GET", "/forecast/demand?model=invalid_model")
        assert st == 400
        st, _, _ = await _asgi_request("GET", "/forecast/solar?scenario=tornado")
        assert st == 400
        st, _, _ = await _asgi_request("GET", "/analytics/battery-predictive?mode=invalid_mode")
        assert st == 400

    asyncio.run(_run())
