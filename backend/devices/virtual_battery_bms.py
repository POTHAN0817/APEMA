"""
Virtual Battery Management System (Digital Twin BMS).
Wraps APEMA's official BatteryModel and BatteryDegradationModel as the SINGLE
authoritative source of truth for battery SOC, stored energy, efficiency losses,
and proxy degradation estimates.
"""

from datetime import datetime
import random
from typing import Any, Dict, List, Optional

from backend.devices.base_device import BaseDevice
from backend.devices.schemas import ConnectionStatus, DeviceType, OperationalStatus
from battery.battery_model import BatteryModel
from battery.degradation_model import BatteryDegradationModel


class VirtualBatteryBMS(BaseDevice):
    """
    Virtual Battery Management System synchronized with BatteryModel and BatteryDegradationModel.
    """

    def __init__(
        self,
        device_id: str = "bms-bess-01",
        device_name: str = "BESS 200kWh / 50kW Battery BMS (Simulated)",
        capacity_kwh: float = 200.0,
        max_charge_kw: float = 50.0,
        max_discharge_kw: float = 50.0,
        min_soc: float = 0.20,
        max_soc: float = 0.90,
        initial_soc: float = 0.55,
        charge_efficiency: float = 0.95,
        discharge_efficiency: float = 0.95,
        cycle_life: int = 4000,
        step_duration_seconds: float = 2.0,
        ambient_temp_c: float = 26.0,
        seed: Optional[int] = None,
    ):
        super().__init__(
            device_id=device_id,
            device_name=device_name,
            device_type=DeviceType.BATTERY_BMS,
            is_simulated=True,
            protocol="virtual_digital_twin",
        )
        self.battery = BatteryModel(
            capacity_kwh=capacity_kwh,
            max_charge_kw=max_charge_kw,
            max_discharge_kw=max_discharge_kw,
            min_soc=min_soc,
            max_soc=max_soc,
            initial_soc=initial_soc,
            charge_efficiency=charge_efficiency,
            discharge_efficiency=discharge_efficiency,
        )
        self.degradation_model = BatteryDegradationModel(
            battery_capacity_kwh=capacity_kwh,
            cycle_life=cycle_life,
        )
        self.step_duration_seconds = step_duration_seconds
        self.step_duration_hours = step_duration_seconds / 3600.0
        self.ambient_temp_c = ambient_temp_c
        self._battery_temp_c = ambient_temp_c + 1.5
        self._rng = random.Random(seed)

        self._last_charge_kw = 0.0
        self._last_discharge_kw = 0.0
        self._degradation_pct = 0.0
        self._fault_codes: List[str] = []
        self._injected_fault = False
        self._operational_status = OperationalStatus.STANDBY

    def inject_fault(self, fault_code: str = "BMS_CELL_IMBALANCE", message: str = "Simulated BMS fault") -> None:
        self._injected_fault = True
        if fault_code not in self._fault_codes:
            self._fault_codes.append(fault_code)
        self.set_operational_status(OperationalStatus.FAULT, message)

    def clear_fault(self) -> None:
        self._injected_fault = False
        self._fault_codes.clear()
        self.clear_error()
        if self._connection_status == ConnectionStatus.ONLINE:
            self._operational_status = OperationalStatus.STANDBY

    def apply_dispatch(
        self,
        charge_kw: float = 0.0,
        discharge_kw: float = 0.0,
        duration_hours: Optional[float] = None,
    ) -> tuple[float, float]:
        """
        Execute a charge OR discharge step via the underlying BatteryModel.
        Returns actual (charge_kw, discharge_kw) realized without simultaneous operation.
        """
        if self._connection_status == ConnectionStatus.OFFLINE or self._injected_fault:
            self._last_charge_kw = 0.0
            self._last_discharge_kw = 0.0
            return 0.0, 0.0

        dt = duration_hours if duration_hours is not None else self.step_duration_hours
        if charge_kw > 0.0 and discharge_kw > 0.0:
            # Never execute simultaneous charge and discharge
            discharge_kw = 0.0

        actual_charge_kw = 0.0
        actual_discharge_kw = 0.0

        if charge_kw > 0.001 and dt > 0.0:
            accepted_kwh = self.battery.charge(power_kw=charge_kw, duration_hours=dt)
            actual_charge_kw = round(
                min(
                    self.battery.max_charge_kw,
                    accepted_kwh / (dt * self.battery.charge_efficiency),
                ),
                2,
            )
            self._degradation_pct = self.degradation_model.calculate_degradation(
                charge_energy=accepted_kwh,
                discharge_energy=0.0,
            )
        elif discharge_kw > 0.001 and dt > 0.0:
            delivered_kwh = self.battery.discharge(power_kw=discharge_kw, duration_hours=dt)
            actual_discharge_kw = round(
                min(self.battery.max_discharge_kw, delivered_kwh / dt),
                2,
            )
            self._degradation_pct = self.degradation_model.calculate_degradation(
                charge_energy=0.0,
                discharge_energy=delivered_kwh / self.battery.discharge_efficiency,
            )

        self._last_charge_kw = actual_charge_kw
        self._last_discharge_kw = actual_discharge_kw

        if actual_charge_kw > 0.05:
            self._operational_status = OperationalStatus.CHARGING
        elif actual_discharge_kw > 0.05:
            self._operational_status = OperationalStatus.DISCHARGING
        else:
            self._operational_status = OperationalStatus.STANDBY

        return actual_charge_kw, actual_discharge_kw

    def read_latest(self, override_now: Optional[datetime] = None) -> Dict[str, Any]:
        """Return current BMS telemetry derived directly from BatteryModel."""
        if self._connection_status == ConnectionStatus.OFFLINE:
            raise ConnectionError(f"Virtual Battery BMS '{self._device_id}' is offline.")

        now = override_now or datetime.now().astimezone()
        soc = float(self.battery.soc)
        soc_percent = round(soc * 100.0, 2)
        stored_energy_kwh = round(float(self.battery.energy_kwh), 2)

        charge_kw = round(self._last_charge_kw, 2)
        discharge_kw = round(self._last_discharge_kw, 2)

        # Pack open-circuit voltage curve (380V at 20% SOC -> 436V at 90% SOC) + IR drop/rise
        ocv = 380.0 + ((soc - 0.20) / 0.70) * 56.0
        net_power_kw = charge_kw - discharge_kw  # +charging, -discharging
        voltage_v = round(ocv + 0.12 * net_power_kw + self._rng.uniform(-0.3, 0.3), 2)
        current_a = round((net_power_kw * 1000.0) / voltage_v, 2) if voltage_v > 0 else 0.0

        # Simple thermal RC drift proportional to power magnitude
        power_mag = max(charge_kw, discharge_kw)
        target_temp = self.ambient_temp_c + 1.5 + (power_mag / 50.0) * 9.5
        self._battery_temp_c = round(
            0.85 * self._battery_temp_c + 0.15 * target_temp + self._rng.uniform(-0.1, 0.1),
            2,
        )

        # Degradation proxy estimate (explicitly flagged as estimate, NOT measured SOH)
        estimated_soh_percent = round(max(0.0, min(100.0, 100.0 - self._degradation_pct)), 4)

        fault_status = self._injected_fault or (self._operational_status == OperationalStatus.FAULT)
        status = OperationalStatus.FAULT if fault_status else self._operational_status

        reading: Dict[str, Any] = {
            "device_id": self._device_id,
            "device_type": self._device_type.value,
            "timestamp": now.isoformat(),
            "battery_soc_percent": soc_percent,
            "stored_energy_kwh": stored_energy_kwh,
            "battery_capacity_kwh": float(self.battery.capacity_kwh),
            "voltage_v": voltage_v,
            "current_a": current_a,
            "charge_power_kw": charge_kw,
            "discharge_power_kw": discharge_kw,
            "battery_temp_c": self._battery_temp_c,
            "estimated_soh_percent": estimated_soh_percent,
            "soh_is_estimate": True,
            "soh_note": "Throughput-based mathematical proxy estimate; not a measured battery SOH.",
            "operating_status": status.value,
            "fault_status": fault_status,
            "fault_codes": list(self._fault_codes),
            "connection_status": self._connection_status.value,
            "is_simulated": True,
        }
        return self._record_reading(reading)
