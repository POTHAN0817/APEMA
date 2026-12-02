"""
Virtual Commercial Building Energy Meter (Digital Twin).
Models a three-phase smart electricity meter for the Hog_office_Byron commercial load.
Generates internally consistent power, voltage, current, power factor, frequency,
and cumulative kWh energy consumption. All values are explicitly marked as SIMULATED.
"""

from datetime import datetime
import math
import random
from typing import Any, Dict, Optional

from backend.devices.base_device import BaseDevice
from backend.devices.schemas import ConnectionStatus, DeviceType, OperationalStatus


class VirtualEnergyMeter(BaseDevice):
    """
    Virtual three-phase commercial building electricity meter.
    Electrical consistency:
      active_power_kw = sum(V_phase * I_phase * PF) / 1000
    """

    def __init__(
        self,
        device_id: str = "meter-main-01",
        device_name: str = "Main Commercial Building Energy Meter (Simulated)",
        nominal_phase_voltage_v: float = 230.0,
        nominal_frequency_hz: float = 50.0,
        step_duration_seconds: float = 2.0,
        initial_cumulative_kwh: float = 12450.0,
        seed: Optional[int] = None,
    ):
        super().__init__(
            device_id=device_id,
            device_name=device_name,
            device_type=DeviceType.ENERGY_METER,
            is_simulated=True,
            protocol="virtual_digital_twin",
        )
        self.nominal_phase_voltage_v = nominal_phase_voltage_v
        self.nominal_frequency_hz = nominal_frequency_hz
        self.step_duration_seconds = step_duration_seconds
        self.step_duration_hours = step_duration_seconds / 3600.0
        self.cumulative_energy_kwh = initial_cumulative_kwh
        self._rng = random.Random(seed)
        self._demand_drift = 0.0

    def _compute_building_demand_kw(self, hour: float) -> float:
        """Diurnal commercial office load curve based on Hog_office_Byron profile."""
        if 0.0 <= hour < 6.0:
            base = 400.0 + 30.0 * math.sin(math.pi * hour / 6.0)
        elif 6.0 <= hour < 9.0:
            progress = (hour - 6.0) / 3.0
            base = 420.0 + (920.0 - 420.0) * (0.5 - 0.5 * math.cos(math.pi * progress))
        elif 9.0 <= hour < 17.0:
            base = 920.0 + 60.0 * math.sin(math.pi * (hour - 9.0) / 8.0)
        elif 17.0 <= hour < 21.0:
            progress = (hour - 17.0) / 4.0
            base = 900.0 - (900.0 - 480.0) * (0.5 - 0.5 * math.cos(math.pi * progress))
        else:
            base = 480.0 - (480.0 - 400.0) * ((hour - 21.0) / 3.0)

        self._demand_drift = 0.92 * self._demand_drift + self._rng.gauss(0.0, 7.5)
        self._demand_drift = max(-45.0, min(45.0, self._demand_drift))
        return max(150.0, base + self._demand_drift)

    def read_latest(self, override_now: Optional[datetime] = None) -> Dict[str, Any]:
        """Generate a physically consistent three-phase energy meter reading."""
        if self._connection_status == ConnectionStatus.OFFLINE:
            raise ConnectionError(f"Virtual Energy Meter '{self._device_id}' is offline.")

        now = override_now or datetime.now().astimezone()
        hour_float = now.hour + now.minute / 60.0 + now.second / 3600.0

        active_power_kw = round(self._compute_building_demand_kw(hour_float), 2)

        # Realistic three-phase L-N voltage around 230V (+/- 2.5V micro-variation)
        v1 = round(self.nominal_phase_voltage_v + self._rng.uniform(-2.0, 2.0), 2)
        v2 = round(self.nominal_phase_voltage_v + self._rng.uniform(-2.0, 2.0), 2)
        v3 = round(self.nominal_phase_voltage_v + self._rng.uniform(-2.0, 2.0), 2)
        v_avg = round((v1 + v2 + v3) / 3.0, 2)

        # Commercial office power factor (0.92 - 0.96) & grid frequency (~50.00 Hz)
        power_factor = round(0.94 + self._rng.uniform(-0.015, 0.015), 3)
        frequency_hz = round(self.nominal_frequency_hz + self._rng.uniform(-0.04, 0.04), 3)

        # Split active power across three phases with tiny phase imbalance (~ +/- 2%)
        s1 = 1.0 + self._rng.uniform(-0.02, 0.02)
        s2 = 1.0 + self._rng.uniform(-0.02, 0.02)
        s3 = max(0.5, 3.0 - s1 - s2)
        norm = s1 + s2 + s3
        p1_kw = active_power_kw * (s1 / norm)
        p2_kw = active_power_kw * (s2 / norm)
        p3_kw = active_power_kw * (s3 / norm)

        # Compute line currents so sum(V_ph * I_ph * PF) / 1000 == active_power_kw
        i1 = round((p1_kw * 1000.0) / (v1 * power_factor), 2)
        i2 = round((p2_kw * 1000.0) / (v2 * power_factor), 2)
        i3 = round((p3_kw * 1000.0) / (v3 * power_factor), 2)
        i_avg = round((i1 + i2 + i3) / 3.0, 2)

        # Integrate cumulative energy
        self.cumulative_energy_kwh = round(
            self.cumulative_energy_kwh + active_power_kw * self.step_duration_hours,
            4,
        )

        self._operational_status = OperationalStatus.RUNNING
        reading: Dict[str, Any] = {
            "device_id": self._device_id,
            "device_type": self._device_type.value,
            "timestamp": now.isoformat(),
            "active_power_kw": active_power_kw,
            "energy_consumption_kwh": self.cumulative_energy_kwh,
            "voltage_v": v_avg,
            "voltage_l1_v": v1,
            "voltage_l2_v": v2,
            "voltage_l3_v": v3,
            "current_a": i_avg,
            "current_l1_a": i1,
            "current_l2_a": i2,
            "current_l3_a": i3,
            "power_factor": power_factor,
            "frequency_hz": frequency_hz,
            "connection_status": self._connection_status.value,
            "operational_status": self._operational_status.value,
            "is_simulated": True,
        }
        return self._record_reading(reading)
