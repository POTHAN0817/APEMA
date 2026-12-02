"""
Central Device Manager for APEMA Digital Twin & Hardware-Independent Integration.

Coordinates:
- Device registration and discovery via DeviceRegistry
- Safe polling of VirtualEnergyMeter, VirtualSolarInverter, VirtualBatteryBMS
- Offline detection and exception isolation
- Strict validation of device readings via DeviceDataValidator
- Price-aware simulated battery dispatch using TariffModel
- Unified SystemSnapshotResponse and read-only OptimizerContextResponse
"""

from datetime import datetime
import logging
import threading
from typing import Any, Dict, List, Optional, Tuple

from backend.devices.base_device import BaseDevice
from backend.devices.device_registry import DeviceRegistry
from backend.devices.schemas import (
    ConnectionStatus,
    DeviceManagerStatusResponse,
    DeviceReadingResponse,
    DeviceSummary,
    DeviceType,
    DeviceValidationIssue,
    DeviceValidationResult,
    OperationalStatus,
    OptimizerContextResponse,
    SystemSnapshotResponse,
)
from backend.devices.validation import DeviceDataValidator
from backend.devices.virtual_battery_bms import VirtualBatteryBMS
from backend.devices.virtual_energy_meter import VirtualEnergyMeter
from backend.devices.virtual_solar_inverter import VirtualSolarInverter
from tariff.tariff_model import TariffModel

logger = logging.getLogger("apema.devices")


class DeviceManager:
    """
    Central digital twin coordinator managing virtual devices and future
    physical hardware adapters uniformly.
    """

    def __init__(
        self,
        auto_register_virtual_devices: bool = True,
        step_duration_seconds: float = 2.0,
        validator: Optional[DeviceDataValidator] = None,
    ):
        self.registry = DeviceRegistry()
        self.validator = validator or DeviceDataValidator()
        self.tariff_model = TariffModel()
        self.step_duration_seconds = step_duration_seconds
        self.step_duration_hours = step_duration_seconds / 3600.0
        self._lock = threading.RLock()
        self._last_snapshot: Optional[SystemSnapshotResponse] = None
        self._last_update: Optional[str] = None

        if auto_register_virtual_devices:
            self._register_default_virtual_devices()

    def _register_default_virtual_devices(self) -> None:
        self.register_device(
            VirtualEnergyMeter(step_duration_seconds=self.step_duration_seconds)
        )
        self.register_device(
            VirtualSolarInverter(step_duration_seconds=self.step_duration_seconds)
        )
        self.register_device(
            VirtualBatteryBMS(step_duration_seconds=self.step_duration_seconds)
        )

    def register_device(self, device: BaseDevice) -> None:
        with self._lock:
            self.registry.register(device)
            logger.info("Registered device %s (%s)", device.device_id, device.device_type.value)

    def unregister_device(self, device_id: str) -> None:
        with self._lock:
            self.registry.unregister(device_id)
            logger.info("Unregistered device %s", device_id)

    def get_device(self, device_id: str) -> Optional[BaseDevice]:
        return self.registry.get(device_id)

    def list_devices(self) -> List[DeviceSummary]:
        with self._lock:
            return [device.get_metadata() for device in self.registry.list_all()]

    def _decide_simulated_bms_dispatch(
        self,
        bms: VirtualBatteryBMS,
        tariff: float,
        solar_kw: float,
        demand_kw: float,
    ) -> Tuple[float, float]:
        """Price-aware digital-twin battery dispatch heuristic (simulation only)."""
        desired_charge = 0.0
        desired_discharge = 0.0
        soc = bms.battery.soc

        if tariff >= 7.0:
            if soc > (bms.battery.min_soc + 0.02):
                desired_discharge = min(bms.battery.max_discharge_kw, demand_kw)
        elif tariff <= 4.0:
            if soc < (bms.battery.max_soc - 0.02):
                desired_charge = bms.battery.max_charge_kw
        else:
            surplus_solar = max(0.0, solar_kw - demand_kw)
            if surplus_solar > 0.0 and soc < (bms.battery.max_soc - 0.02):
                desired_charge = min(bms.battery.max_charge_kw, surplus_solar)
            elif soc > 0.70 and tariff >= 6.0:
                desired_discharge = min(30.0, demand_kw)

        if desired_charge > 0.0:
            desired_discharge = 0.0

        return desired_charge, desired_discharge

    def poll_device(self, device_id: str) -> DeviceReadingResponse:
        """
        Poll a single device safely, validate its measurements, and isolate exceptions.
        Raises KeyError if device_id is unknown, ConnectionError if device is offline.
        """
        with self._lock:
            device = self.registry.get(device_id)
            if device is None:
                raise KeyError(f"Device '{device_id}' not found.")

            now_iso = datetime.now().astimezone().isoformat()
            if device.connection_status == ConnectionStatus.OFFLINE:
                validation = self.validator.validate_device_reading(
                    device_type=device.device_type,
                    measurements=device.get_latest() or {},
                    connection_status=ConnectionStatus.OFFLINE,
                    operational_status=OperationalStatus.OFFLINE,
                )
                device.set_last_validation(validation)
                raise ConnectionError(f"Device '{device_id}' is offline or unavailable.")

            try:
                measurements = device.read_latest()
                validation = self.validator.validate_device_reading(
                    device_type=device.device_type,
                    measurements=measurements,
                    connection_status=device.connection_status,
                    operational_status=device.operational_status,
                )
                device.set_last_validation(validation)
                if not validation.is_valid and validation.errors:
                    device.report_error(validation.errors[0].message)
                elif device.operational_status != OperationalStatus.FAULT:
                    device.clear_error()

                return DeviceReadingResponse(
                    device_id=device.device_id,
                    device_name=device.device_name,
                    device_type=device.device_type,
                    connection_status=device.connection_status,
                    operational_status=device.operational_status,
                    is_simulated=device.is_simulated,
                    timestamp=measurements.get("timestamp", now_iso),
                    measurements=measurements,
                    validation=validation,
                    error_message=device.last_error,
                )
            except Exception as exc:
                logger.warning("Device poll failure for %s: %s", device_id, exc)
                device.set_connection_status(ConnectionStatus.OFFLINE, str(exc))
                validation = self.validator.validate_device_reading(
                    device_type=device.device_type,
                    measurements=device.get_latest() or {},
                    connection_status=ConnectionStatus.OFFLINE,
                    operational_status=OperationalStatus.OFFLINE,
                )
                device.set_last_validation(validation)
                raise ConnectionError(f"Failed polling device '{device_id}': {exc}") from exc

    def _safe_poll_or_offline_summary(self, device: BaseDevice) -> Tuple[Dict[str, Any], DeviceValidationResult]:
        """Poll a device without raising on offline/fault so system snapshot stays resilient."""
        now_iso = datetime.now().astimezone().isoformat()
        if device.connection_status == ConnectionStatus.OFFLINE:
            fallback = dict(device.get_latest() or {})
            fallback.setdefault("timestamp", device.last_update or now_iso)
            fallback["connection_status"] = ConnectionStatus.OFFLINE.value
            fallback["operational_status"] = OperationalStatus.OFFLINE.value
            fallback["is_simulated"] = device.is_simulated
            validation = self.validator.validate_device_reading(
                device_type=device.device_type,
                measurements=fallback,
                connection_status=ConnectionStatus.OFFLINE,
                operational_status=OperationalStatus.OFFLINE,
            )
            device.set_last_validation(validation)
            return fallback, validation

        try:
            measurements = device.read_latest()
            validation = self.validator.validate_device_reading(
                device_type=device.device_type,
                measurements=measurements,
                connection_status=device.connection_status,
                operational_status=device.operational_status,
            )
            device.set_last_validation(validation)
            if not validation.is_valid and validation.errors:
                device.report_error(validation.errors[0].message)
            elif device.operational_status != OperationalStatus.FAULT:
                device.clear_error()
            return measurements, validation
        except Exception as exc:
            logger.error("Error polling device '%s': %s", device.device_id, exc)
            device.set_connection_status(ConnectionStatus.OFFLINE, str(exc))
            fallback = dict(device.get_latest() or {})
            fallback.setdefault("timestamp", now_iso)
            fallback["connection_status"] = ConnectionStatus.OFFLINE.value
            fallback["is_simulated"] = device.is_simulated
            validation = self.validator.validate_device_reading(
                device_type=device.device_type,
                measurements=fallback,
                connection_status=ConnectionStatus.OFFLINE,
                operational_status=OperationalStatus.OFFLINE,
            )
            device.set_last_validation(validation)
            return fallback, validation

    def get_system_snapshot(self, step_simulation: bool = True) -> SystemSnapshotResponse:
        """
        Poll Energy Meter, Solar Inverter, and Battery BMS, coordinate simulated
        price-aware battery dispatch, validate all devices and bus energy balance,
        and return a unified SystemSnapshotResponse.
        """
        with self._lock:
            if not step_simulation and self._last_snapshot is not None:
                return self._last_snapshot

            now = datetime.now().astimezone()
            now_iso = now.isoformat()
            tariff = float(self.tariff_model.get_price(now.hour))

            meters = self.registry.get_by_type(DeviceType.ENERGY_METER)
            inverters = self.registry.get_by_type(DeviceType.SOLAR_INVERTER)
            bms_list = self.registry.get_by_type(DeviceType.BATTERY_BMS)

            meter_dev = meters[0] if meters else None
            inv_dev = inverters[0] if inverters else None
            bms_dev = bms_list[0] if bms_list else None

            validation_issues: List[DeviceValidationIssue] = []

            # 1. Poll Energy Meter (Building Demand)
            if meter_dev:
                meter_data, meter_val = self._safe_poll_or_offline_summary(meter_dev)
                validation_issues.extend(meter_val.errors + meter_val.warnings)
            else:
                meter_data = {"connection_status": "offline", "active_power_kw": 0.0, "is_simulated": True}
                validation_issues.append(
                    DeviceValidationIssue(
                        severity="error",
                        code="MISSING_DEVICE",
                        field="energy_meter",
                        message="No Energy Meter registered.",
                    )
                )

            # 2. Poll Solar Inverter (PV Generation)
            if inv_dev:
                inv_data, inv_val = self._safe_poll_or_offline_summary(inv_dev)
                validation_issues.extend(inv_val.errors + inv_val.warnings)
            else:
                inv_data = {"connection_status": "offline", "solar_generation_kw": 0.0, "is_simulated": True}
                validation_issues.append(
                    DeviceValidationIssue(
                        severity="error",
                        code="MISSING_DEVICE",
                        field="solar_inverter",
                        message="No Solar Inverter registered.",
                    )
                )

            demand_kw = float(meter_data.get("active_power_kw", 0.0)) if meter_dev and meter_dev.connection_status == ConnectionStatus.ONLINE else 0.0
            solar_kw = float(inv_data.get("solar_generation_kw", 0.0)) if inv_dev and inv_dev.connection_status == ConnectionStatus.ONLINE else 0.0

            # 3. Coordinate Virtual Battery BMS dispatch & poll BMS state
            if isinstance(bms_dev, VirtualBatteryBMS) and bms_dev.connection_status == ConnectionStatus.ONLINE:
                req_ch, req_dis = self._decide_simulated_bms_dispatch(bms_dev, tariff, solar_kw, demand_kw)
                bms_dev.apply_dispatch(charge_kw=req_ch, discharge_kw=req_dis, duration_hours=self.step_duration_hours)

            if bms_dev:
                bms_data, bms_val = self._safe_poll_or_offline_summary(bms_dev)
                validation_issues.extend(bms_val.errors + bms_val.warnings)
            else:
                bms_data = {
                    "connection_status": "offline",
                    "battery_soc_percent": 0.0,
                    "charge_power_kw": 0.0,
                    "discharge_power_kw": 0.0,
                    "is_simulated": True,
                }
                validation_issues.append(
                    DeviceValidationIssue(
                        severity="error",
                        code="MISSING_DEVICE",
                        field="battery_bms",
                        message="No Battery BMS registered.",
                    )
                )

            charge_kw = float(bms_data.get("charge_power_kw", 0.0)) if bms_dev and bms_dev.connection_status == ConnectionStatus.ONLINE else 0.0
            discharge_kw = float(bms_data.get("discharge_power_kw", 0.0)) if bms_dev and bms_dev.connection_status == ConnectionStatus.ONLINE else 0.0
            soc_percent = float(bms_data.get("battery_soc_percent", 0.0))
            stored_energy_kwh = float(bms_data.get("stored_energy_kwh", 0.0))

            # 4. Compute exact AC bus energy balance
            net_load = demand_kw + charge_kw - solar_kw - discharge_kw
            if net_load >= 0.0:
                grid_import_kw = round(net_load, 2)
                solar_curtailment_kw = 0.0
                solar_used_kw = round(solar_kw, 2)
            else:
                grid_import_kw = 0.0
                solar_curtailment_kw = round(abs(net_load), 2)
                solar_used_kw = round(max(0.0, solar_kw - solar_curtailment_kw), 2)

            balance_issues = self.validator.validate_system_energy_balance(
                demand_kw=demand_kw,
                solar_kw=solar_kw,
                battery_charge_kw=charge_kw,
                battery_discharge_kw=discharge_kw,
                grid_import_kw=grid_import_kw,
                solar_curtailment_kw=solar_curtailment_kw,
            )
            validation_issues.extend(balance_issues)

            total_load = demand_kw + charge_kw
            solar_utilization_percent = (
                round(min(100.0, (solar_used_kw / solar_kw) * 100.0), 2)
                if solar_kw > 0.0
                else 0.0
            )
            grid_dependency_percent = (
                round(min(100.0, (grid_import_kw / total_load) * 100.0), 2)
                if total_load > 0.0
                else 0.0
            )
            grid_cost_rate = round(grid_import_kw * tariff, 2)

            all_devices = self.registry.list_all()
            device_counts = {
                "total": len(all_devices),
                "online": sum(1 for d in all_devices if d.connection_status == ConnectionStatus.ONLINE),
                "offline": sum(1 for d in all_devices if d.connection_status == ConnectionStatus.OFFLINE),
                "faulted": sum(1 for d in all_devices if d.operational_status == OperationalStatus.FAULT),
            }

            has_errors = any(issue.severity == "error" for issue in validation_issues)
            all_simulated = all(d.is_simulated for d in all_devices)

            snapshot = SystemSnapshotResponse(
                timestamp=now_iso,
                is_simulated=all_simulated,
                data_source_label="SIMULATED DIGITAL TWIN" if all_simulated else "MIXED / HARDWARE",
                validation_passed=not has_errors,
                validation_issues=validation_issues,
                meter=meter_data,
                solar_inverter=inv_data,
                battery_bms=bms_data,
                energy_balance={
                    "demand_kw": round(demand_kw, 2),
                    "solar_generation_kw": round(solar_kw, 2),
                    "solar_used_kw": solar_used_kw,
                    "solar_curtailment_kw": solar_curtailment_kw,
                    "battery_charge_kw": round(charge_kw, 2),
                    "battery_discharge_kw": round(discharge_kw, 2),
                    "battery_soc_percent": round(soc_percent, 2),
                    "battery_energy_kwh": round(stored_energy_kwh, 2),
                    "grid_import_kw": grid_import_kw,
                    "tariff_inr_per_kwh": tariff,
                    "grid_cost_rate_inr_per_hour": grid_cost_rate,
                    "solar_utilization_percent": solar_utilization_percent,
                    "grid_dependency_percent": grid_dependency_percent,
                },
                device_counts=device_counts,
            )
            self._last_snapshot = snapshot
            self._last_update = now_iso
            return snapshot

    def get_status(self) -> DeviceManagerStatusResponse:
        with self._lock:
            devices = self.registry.list_all()
            online = sum(1 for d in devices if d.connection_status == ConnectionStatus.ONLINE)
            offline = sum(1 for d in devices if d.connection_status == ConnectionStatus.OFFLINE)
            faulted = sum(1 for d in devices if d.operational_status == OperationalStatus.FAULT)
            all_simulated = all(d.is_simulated for d in devices) if devices else True

            if faulted > 0 or offline == len(devices):
                overall = "fault"
            elif offline > 0:
                overall = "degraded"
            else:
                overall = "healthy"

            return DeviceManagerStatusResponse(
                status=overall,
                total_devices=len(devices),
                online_devices=online,
                offline_devices=offline,
                faulted_devices=faulted,
                data_source_status="SIMULATED_DIGITAL_TWIN" if all_simulated else "HARDWARE_INTEGRATED",
                is_simulated=all_simulated,
                last_update=self._last_update,
                devices=[d.get_metadata() for d in devices],
            )

    def get_optimizer_context(self) -> OptimizerContextResponse:
        """
        Read-only bridge returning validated current device states as initial
        operating conditions for APEMA optimizer / Rolling-Horizon MPC.
        Never issues write commands to physical hardware.
        """
        snapshot = self.get_system_snapshot(step_simulation=(self._last_snapshot is None))
        bms = snapshot.battery_bms
        eb = snapshot.energy_balance
        raw_soc = float(bms.get("battery_soc_percent", 50.0)) / 100.0
        bounded_soc = max(0.20, min(0.90, raw_soc))
        errors = [i for i in snapshot.validation_issues if i.severity == "error"]

        return OptimizerContextResponse(
            timestamp=snapshot.timestamp,
            is_simulated=snapshot.is_simulated,
            is_valid_for_optimization=len(errors) == 0,
            initial_soc=round(bounded_soc, 4),
            current_demand_kw=float(eb.get("demand_kw", 0.0)),
            current_solar_kw=float(eb.get("solar_generation_kw", 0.0)),
            read_only_mode=True,
            validation_issues=snapshot.validation_issues,
            note=(
                "Read-only validated operating conditions sourced from APEMA Digital Twin virtual devices. "
                "No hardware control commands are dispatched."
            ),
        )


# Global singleton DeviceManager
_device_manager_instance: Optional[DeviceManager] = None


def get_device_manager() -> DeviceManager:
    """Retrieve or initialize the global DeviceManager singleton."""
    global _device_manager_instance
    if _device_manager_instance is None:
        _device_manager_instance = DeviceManager()
    return _device_manager_instance
