"""
Phase 11 Automated Tests: Hardware-Independent Integration & Digital Twin.
Covers:
- Device registration & discovery
- Virtual energy meter, solar inverter, and battery BMS physics & constraints
- Single source of truth for BatteryModel <-> VirtualBatteryBMS
- Data validation (missing, negative, bounds, NaN, staleness, inconsistency, no silent mutation)
- Fault detection & offline devices
- Protocol interface stubs (Modbus TCP / MQTT)
- Integration with MonitoringService (DigitalTwinDataSource) and Optimizer (read-only)
- FastAPI /devices* endpoints (200, 404, 503) via ASGI router
"""

import asyncio
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import sys
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.devices import (
    ConnectionStatus,
    DeviceDataValidator,
    DeviceManager,
    DeviceRegistry,
    DeviceType,
    DigitalTwinDataSource,
    ModbusTCPAdapterStub,
    MQTTAdapterStub,
    OperationalStatus,
    VirtualBatteryBMS,
    VirtualEnergyMeter,
    VirtualSolarInverter,
)
from backend.monitoring.monitoring_service import MonitoringService
from tests.test_api_integration import _asgi_request


def test_device_registration_and_discovery():
    registry = DeviceRegistry()
    meter = VirtualEnergyMeter(device_id="m1")
    inv = VirtualSolarInverter(device_id="inv1")
    bms = VirtualBatteryBMS(device_id="bms1")

    registry.register(meter)
    registry.register(inv)
    registry.register(bms)

    assert registry.count() == 3
    assert registry.get("m1") is meter
    assert len(registry.get_by_type(DeviceType.SOLAR_INVERTER)) == 1

    with pytest.raises(ValueError, match="already registered"):
        registry.register(VirtualEnergyMeter(device_id="m1"))

    registry.unregister("m1")
    assert registry.count() == 2
    assert registry.get("m1") is None


def test_virtual_energy_meter_three_phase_consistency():
    meter = VirtualEnergyMeter(seed=10)
    r = meter.read_latest()

    assert r["is_simulated"] is True
    assert r["active_power_kw"] > 0
    assert r["energy_consumption_kwh"] > 12450.0
    assert 48.5 <= r["frequency_hz"] <= 51.5
    assert 0.8 <= r["power_factor"] <= 1.0

    # Verify V*I*PF == active_power_kw across all 3 phases
    calc_kw = (
        r["voltage_l1_v"] * r["current_l1_a"]
        + r["voltage_l2_v"] * r["current_l2_a"]
        + r["voltage_l3_v"] * r["current_l3_a"]
    ) * r["power_factor"] / 1000.0
    assert calc_kw == pytest.approx(r["active_power_kw"], abs=0.25)


def test_virtual_solar_inverter_day_night_capacity_and_fault():
    inv = VirtualSolarInverter(capacity_kw=100.0, seed=7)

    # Daytime peak (12:30 local) -> running <= 100 kW
    noon = datetime.now().astimezone().replace(hour=12, minute=30, second=0, microsecond=0)
    day_r = inv.read_latest(override_now=noon)
    assert day_r["is_simulated"] is True
    assert day_r["operating_status"] == OperationalStatus.RUNNING.value
    assert 0.0 < day_r["solar_generation_kw"] <= 100.0
    assert day_r["efficiency_percent"] > 90.0

    # Nighttime (02:00 local) -> standby with 0 kW
    night = noon.replace(hour=2, minute=0)
    night_r = inv.read_latest(override_now=night)
    assert night_r["operating_status"] == OperationalStatus.STANDBY.value
    assert night_r["solar_generation_kw"] == 0.0

    # Fault state
    inv.inject_fault("INVERTER_GRID_OVERFREQ")
    fault_r = inv.read_latest(override_now=noon)
    assert fault_r["operating_status"] == OperationalStatus.FAULT.value
    assert fault_r["solar_generation_kw"] == 0.0
    inv.clear_fault()


def test_virtual_battery_bms_single_source_of_truth():
    bms = VirtualBatteryBMS(initial_soc=0.50, capacity_kwh=200.0, seed=5)

    # Dispatch 40 kW charge for 1 hour -> stored = 40 * 0.95 = 38 kWh -> 138 kWh (69%)
    ch, dis = bms.apply_dispatch(charge_kw=40.0, discharge_kw=0.0, duration_hours=1.0)
    assert ch == pytest.approx(40.0, abs=0.1)
    assert dis == 0.0

    reading = bms.read_latest()
    assert reading["is_simulated"] is True
    assert reading["soh_is_estimate"] is True
    assert "not a measured" in reading["soh_note"].lower()
    # Single source of truth check against underlying BatteryModel
    assert reading["stored_energy_kwh"] == pytest.approx(bms.battery.energy_kwh, abs=0.05)
    assert reading["battery_soc_percent"] == pytest.approx(bms.battery.soc * 100.0, abs=0.05)
    assert reading["stored_energy_kwh"] == pytest.approx(138.0, abs=0.1)
    assert 20.0 <= reading["battery_soc_percent"] <= 90.0
    assert reading["estimated_soh_percent"] < 100.0


def test_data_validation_rejects_invalid_and_stale_without_mutation():
    validator = DeviceDataValidator(max_staleness_seconds=30.0)
    now = datetime.now().astimezone()

    # 1. Valid BMS reading passes
    bms = VirtualBatteryBMS()
    valid_bms = bms.read_latest(override_now=now)
    res_ok = validator.validate_device_reading(DeviceType.BATTERY_BMS, valid_bms, now=now)
    assert res_ok.is_valid is True
    assert len(res_ok.errors) == 0

    # 2. Invalid SOC, simultaneous charge/discharge, extreme temp -> NOT silently fixed
    bad_bms = dict(valid_bms)
    bad_bms["battery_soc_percent"] = 97.5  # > 90%
    bad_bms["charge_power_kw"] = 30.0
    bad_bms["discharge_power_kw"] = 20.0
    bad_bms["battery_temp_c"] = 72.0
    res_bad = validator.validate_device_reading(DeviceType.BATTERY_BMS, bad_bms, now=now)
    assert res_bad.is_valid is False
    codes = {e.code for e in res_bad.errors}
    assert "SOC_OUT_OF_LIMITS" in codes
    assert "SIMULTANEOUS_CHARGE_DISCHARGE" in codes
    assert "BATTERY_OVERTEMP" in codes
    # Verify no silent mutation occurred
    assert bad_bms["battery_soc_percent"] == 97.5

    # 3. Stale timestamp detection
    stale_bms = dict(valid_bms)
    stale_bms["timestamp"] = (now - timedelta(seconds=120)).isoformat()
    res_stale = validator.validate_device_reading(DeviceType.BATTERY_BMS, stale_bms, now=now)
    assert res_stale.is_valid is False
    assert any(e.code == "STALE_TIMESTAMP" for e in res_stale.errors)

    # 4. Solar exceeding capacity + NaN voltage + missing field
    bad_inv = {
        "timestamp": now.isoformat(),
        "solar_generation_kw": 145.0,
        "daily_generation_kwh": 20.0,
        "dc_voltage_v": float("nan"),
        "ac_voltage_v": 400.0,
        "inverter_temp_c": 42.0,
        "efficiency_percent": 96.0,
    }
    res_inv = validator.validate_device_reading(DeviceType.SOLAR_INVERTER, bad_inv, now=now)
    assert res_inv.is_valid is False
    inv_codes = {e.code for e in res_inv.errors}
    assert "INVALID_NUMERIC_VALUE" in inv_codes

    # Separate check without NaN to confirm SOLAR_EXCEEDS_CAPACITY triggers cleanly
    bad_inv["dc_voltage_v"] = 600.0
    res_inv2 = validator.validate_device_reading(DeviceType.SOLAR_INVERTER, bad_inv, now=now)
    assert any(e.code == "SOLAR_EXCEEDS_CAPACITY" for e in res_inv2.errors)


def test_device_manager_offline_and_energy_balance():
    manager = DeviceManager(auto_register_virtual_devices=True)
    snap = manager.get_system_snapshot(step_simulation=True)

    assert snap.is_simulated is True
    assert snap.validation_passed is True
    eb = snap.energy_balance
    assert eb["grid_import_kw"] >= 0.0
    assert 0.0 <= eb["solar_generation_kw"] <= 100.0
    assert 20.0 <= eb["battery_soc_percent"] <= 90.0

    # Verify exact bus energy balance
    lhs = eb["grid_import_kw"] + eb["solar_generation_kw"] + eb["battery_discharge_kw"]
    rhs = eb["demand_kw"] + eb["battery_charge_kw"] + eb["solar_curtailment_kw"]
    assert abs(lhs - rhs) <= 0.05

    # Set meter offline and verify detection
    meter = manager.get_device("meter-main-01")
    meter.set_connection_status(ConnectionStatus.OFFLINE, "Simulated meter comm loss")

    status = manager.get_status()
    assert status.offline_devices == 1
    assert status.online_devices == 2
    assert status.status == "degraded"

    with pytest.raises(ConnectionError, match="offline"):
        manager.poll_device("meter-main-01")

    # Restore meter online
    meter.set_connection_status(ConnectionStatus.ONLINE)
    assert manager.get_status().offline_devices == 0


def test_digital_twin_integration_with_monitoring_and_protocol_stubs():
    # 1. DigitalTwinDataSource feeds MonitoringService
    manager = DeviceManager(auto_register_virtual_devices=True)
    dt_source = DigitalTwinDataSource(device_manager=manager)
    service = MonitoringService(data_source=dt_source, max_history=20)

    reading = service.get_latest()
    assert reading.is_simulated is True
    assert reading.demand_kw > 0
    assert 20.0 <= reading.battery_soc_percent <= 90.0

    # 2. Protocol adapters explicitly report disconnected and unimplemented
    modbus = ModbusTCPAdapterStub()
    mqtt = MQTTAdapterStub()
    assert modbus.is_hardware_connected is False
    assert mqtt.is_hardware_connected is False
    with pytest.raises(NotImplementedError):
        modbus.connect()
    with pytest.raises(NotImplementedError):
        mqtt.connect()


def test_asgi_devices_api_endpoints_and_error_handling():
    async def _run():
        # 1. GET /devices
        st, _, body = await _asgi_request("GET", "/devices")
        assert st == 200
        payload = json.loads(body)
        assert payload["count"] == 3
        assert payload["is_simulated"] is True

        # 2. GET /devices/status
        st, _, body = await _asgi_request("GET", "/devices/status")
        assert st == 200
        status_json = json.loads(body)
        assert status_json["total_devices"] == 3
        assert status_json["is_simulated"] is True

        # 3. GET /devices/system-snapshot
        st, _, body = await _asgi_request("GET", "/devices/system-snapshot")
        assert st == 200
        snap_json = json.loads(body)
        assert snap_json["validation_passed"] is True
        assert snap_json["is_simulated"] is True

        # 4. GET /devices/optimizer-context
        st, _, body = await _asgi_request("GET", "/devices/optimizer-context")
        assert st == 200
        ctx_json = json.loads(body)
        assert ctx_json["read_only_mode"] is True
        assert 0.20 <= ctx_json["initial_soc"] <= 0.90

        # 5. GET /devices/{device_id}, /latest, /history
        for dev_id in ["meter-main-01", "inverter-pv-01", "bms-bess-01"]:
            st, _, _ = await _asgi_request("GET", f"/devices/{dev_id}")
            assert st == 200
            st, _, body = await _asgi_request("GET", f"/devices/{dev_id}/latest")
            assert st == 200
            assert json.loads(body)["is_simulated"] is True
            st, _, body = await _asgi_request("GET", f"/devices/{dev_id}/history")
            assert st == 200
            assert json.loads(body)["count"] >= 1

        # 6. Unknown device -> 404, Offline device -> 503
        st, _, _ = await _asgi_request("GET", "/devices/unknown-device-999")
        assert st == 404
        st, _, _ = await _asgi_request("GET", "/devices/unknown-device-999/latest")
        assert st == 404

        from backend.devices.device_manager import get_device_manager
        mgr = get_device_manager()
        inv = mgr.get_device("inverter-pv-01")
        inv.set_connection_status(ConnectionStatus.OFFLINE, "Offline check")
        try:
            st, _, _ = await _asgi_request("GET", "/devices/inverter-pv-01/latest")
            assert st == 503
        finally:
            inv.set_connection_status(ConnectionStatus.ONLINE)

        # 7. Optimizer integration with read-only device state
        st, _, body = await _asgi_request("GET", "/optimize/balanced?use_device_state=true")
        assert st == 200
        assert json.loads(body)["mode"] == "balanced"

    asyncio.run(_run())
