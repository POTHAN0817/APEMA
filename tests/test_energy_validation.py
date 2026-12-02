"""
Phase 10 Energy System Validation Tests.
Verifies physical power balance, equipment operating bounds, efficiency accounting,
mutual exclusion, and non-negative degradation across:
- All 5 APEMA static MILP operating modes
- All 3 heuristic baseline strategies
- Real-time simulated telemetry generator (SimulatedDataSource)
"""

import numpy as np
import pandas as pd
import pytest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from optimization.apema_optimizer import APEMAOptimizer
from optimization.apema_modes import APEMA_MODES
from optimization.baseline_strategies import BaselineStrategies
from backend.monitoring.simulated_data_source import SimulatedDataSource


@pytest.fixture(scope="module")
def canonical_optimizer_input():
    input_path = PROJECT_ROOT / "data" / "processed" / "apema_optimizer_input.csv"
    return pd.read_csv(input_path)


@pytest.mark.parametrize("mode", list(APEMA_MODES.keys()))
def test_static_apema_physical_constraints_all_modes(mode, canonical_optimizer_input):
    """
    Validate all physical energy system constraints for every APEMA operating mode.
    """
    settings = APEMA_MODES[mode]
    optimizer = APEMAOptimizer(mode=mode)
    res, obj = optimizer.optimize(canonical_optimizer_input)

    assert np.isfinite(obj)
    assert len(res) == len(canonical_optimizer_input)

    # 1. Power balance: P_grid + P_solar + P_discharge = P_demand + P_charge + P_curtailment
    lhs = res["grid_import_kw"] + res["solar_kw"] + res["battery_discharge_kw"]
    rhs = res["demand_kw"] + res["battery_charge_kw"] + res["solar_curtailment_kw"]
    assert np.allclose(lhs, rhs, atol=1e-4), f"Power balance mismatch in mode {mode}"

    # 2. Non-negative grid import & solar capacity cap
    assert (res["grid_import_kw"] >= -1e-6).all()
    assert (res["solar_kw"] >= 0.0).all()
    assert (res["solar_kw"] <= 100.0 + 1e-6).all()
    assert (res["solar_curtailment_kw"] >= -1e-6).all()
    assert (res["solar_curtailment_kw"] <= res["solar_kw"] + 1e-6).all()

    # 3. Battery converter power limits
    assert (res["battery_charge_kw"] >= -1e-6).all()
    assert (res["battery_charge_kw"] <= 50.0 + 1e-5).all()
    assert (res["battery_discharge_kw"] >= -1e-6).all()
    assert (res["battery_discharge_kw"] <= 50.0 + 1e-5).all()

    # 4. SOC limits (global 20%-90% and mode reserve_soc)
    min_allowed = max(0.20, settings["reserve_soc"])
    assert (res["battery_soc"] >= min_allowed - 1e-5).all()
    assert (res["battery_soc"] <= 0.90 + 1e-5).all()
    assert res["battery_soc"].iloc[-1] >= settings["terminal_soc"] - 1e-5

    # 5. No simultaneous charging and discharging
    simultaneous = (res["battery_charge_kw"] > 1e-4) & (res["battery_discharge_kw"] > 1e-4)
    assert not simultaneous.any(), f"Simultaneous charge/discharge detected in mode {mode}"

    # 6. Efficiency and energy accounting consistency across every step
    eff = optimizer.efficiency
    dt = optimizer.dt
    e_prev = optimizer.initial_soc * optimizer.battery_capacity
    for t in range(len(res)):
        expected_e = (
            e_prev
            + res["battery_charge_kw"].iloc[t] * dt * eff
            - res["battery_discharge_kw"].iloc[t] * dt / eff
        )
        actual_e = res["battery_energy_kwh"].iloc[t]
        assert actual_e == pytest.approx(expected_e, abs=1e-3), (
            f"Energy accounting mismatch at step {t} in mode {mode}"
        )
        assert res["battery_soc"].iloc[t] == pytest.approx(actual_e / optimizer.battery_capacity, abs=1e-5)
        e_prev = actual_e

    # 7. Degradation and cost calculations remain non-negative
    assert (res["battery_throughput_kwh"] >= -1e-6).all()
    assert (res["degradation_cost_inr"] >= -1e-6).all()
    assert (res["grid_cost_inr"] >= -1e-6).all()


@pytest.mark.parametrize("strategy", ["solar_first", "price_only", "degradation_aware"])
def test_baseline_strategies_physical_constraints(strategy, canonical_optimizer_input):
    """
    Validate physical energy balance, SOC bounds, and power limits for baseline strategies.
    """
    runner = BaselineStrategies()
    res = runner.run(canonical_optimizer_input, strategy=strategy)

    lhs = res["grid_import_kw"] + res["solar_kw"] + res["battery_discharge_kw"]
    rhs = res["demand_kw"] + res["battery_charge_kw"] + res["solar_curtailment_kw"]
    assert np.allclose(lhs, rhs, atol=1e-4), f"Power balance mismatch in baseline {strategy}"

    assert (res["grid_import_kw"] >= -1e-6).all()
    assert (res["battery_charge_kw"] <= 50.0 + 1e-5).all()
    assert (res["battery_discharge_kw"] <= 50.0 + 1e-5).all()
    assert (res["battery_soc"] >= 0.20 - 1e-5).all()
    assert (res["battery_soc"] <= 0.90 + 1e-5).all()

    simultaneous = (res["battery_charge_kw"] > 1e-4) & (res["battery_discharge_kw"] > 1e-4)
    assert not simultaneous.any()
    assert (res["battery_throughput_kwh"] >= 0.0).all()


def test_simulated_monitoring_energy_balance_and_bounds():
    """
    Validate SimulatedDataSource maintains exact energy balance (including curtailment),
    battery bounds, solar capacity cap, and is_simulated=True across 100 ticks.
    """
    source = SimulatedDataSource(seed=99)
    for _ in range(100):
        r = source.get_latest_reading()
        assert r.is_simulated is True

        # Exact power balance check (2-decimal rounding yields <= 0.03 kW difference)
        lhs = r.grid_import_kw + r.solar_generation_kw + r.battery_discharge_kw
        rhs = r.demand_kw + r.battery_charge_kw + r.solar_curtailment_kw
        assert abs(lhs - rhs) <= 0.05, f"Balance mismatch: lhs={lhs}, rhs={rhs}"

        assert r.grid_import_kw >= 0.0
        assert 0.0 <= r.solar_generation_kw <= 100.0
        assert 0.0 <= r.battery_charge_kw <= 50.0
        assert 0.0 <= r.battery_discharge_kw <= 50.0
        assert 20.0 <= r.battery_soc_percent <= 90.0
        assert not (r.battery_charge_kw > 0.01 and r.battery_discharge_kw > 0.01)
