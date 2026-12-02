"""
Virtual Solar PV Inverter (Digital Twin).
Reuses APEMA's SolarPVModel (100 kW default capacity, 0.80 PR) to produce
physically consistent solar generation, DC/AC bus telemetry, inverter temperature,
conversion efficiency, and daily energy yield. All values are SIMULATED.
"""

from datetime import date, datetime
import math
import random
from typing import Any, Dict, Optional

from backend.devices.base_device import BaseDevice
from backend.devices.schemas import ConnectionStatus, DeviceType, OperationalStatus
from solar.solar_model import SolarPVModel


class VirtualSolarInverter(BaseDevice):
    """
    Virtual grid-tied three-phase solar PV inverter wrapping SolarPVModel.
    """

    def __init__(
        self,
        device_id: str = "inverter-pv-01",
        device_name: str = "Rooftop Solar PV Inverter 100kW (Simulated)",
        capacity_kw: float = 100.0,
        performance_ratio: float = 0.80,
        step_duration_seconds: float = 2.0,
        ambient_temp_c: float = 29.0,
        seed: Optional[int] = None,
    ):
        super().__init__(
            device_id=device_id,
            device_name=device_name,
            device_type=DeviceType.SOLAR_INVERTER,
            is_simulated=True,
            protocol="virtual_digital_twin",
        )
        self.solar_model = SolarPVModel(
            capacity_kw=capacity_kw,
            performance_ratio=performance_ratio,
        )
        self.capacity_kw = float(capacity_kw)
        self.step_duration_seconds = step_duration_seconds
        self.step_duration_hours = step_duration_seconds / 3600.0
        self.ambient_temp_c = ambient_temp_c
        self._rng = random.Random(seed)
        self._cloud_attenuation = 0.94
        self._daily_generation_kwh = 0.0
        self._last_yield_date: Optional[date] = None
        self._injected_fault = False

    def inject_fault(self, fault_message: str = "Simulated inverter grid-sync fault") -> None:
        self._injected_fault = True
        self.set_operational_status(OperationalStatus.FAULT, fault_message)

    def clear_fault(self) -> None:
        self._injected_fault = False
        self.clear_error()
        if self._connection_status == ConnectionStatus.ONLINE:
            self._operational_status = OperationalStatus.RUNNING

    def _compute_irradiance(self, hour: float) -> float:
        if hour < 6.0 or hour > 18.2:
            return 0.0
        solar_angle = (hour - 6.0) / (18.2 - 6.0)
        clear_sky = 1000.0 * math.sin(math.pi * solar_angle)
        self._cloud_attenuation += self._rng.gauss(0.0, 0.015)
        self._cloud_attenuation = max(0.60, min(1.0, self._cloud_attenuation))
        return max(0.0, clear_sky * self._cloud_attenuation)

    def read_latest(self, override_now: Optional[datetime] = None) -> Dict[str, Any]:
        """Generate a physically consistent solar inverter reading."""
        if self._connection_status == ConnectionStatus.OFFLINE:
            raise ConnectionError(f"Virtual Solar Inverter '{self._device_id}' is offline.")

        now = override_now or datetime.now().astimezone()
        if self._last_yield_date != now.date():
            self._daily_generation_kwh = 0.0
            self._last_yield_date = now.date()

        hour_float = now.hour + now.minute / 60.0 + now.second / 3600.0

        if self._injected_fault or self._operational_status == OperationalStatus.FAULT:
            solar_generation_kw = 0.0
            irradiance = 0.0
            dc_voltage_v = 0.0
            ac_voltage_v = 400.0
            efficiency_percent = 0.0
            inverter_temp_c = round(self.ambient_temp_c + self._rng.uniform(-0.5, 0.5), 1)
            status = OperationalStatus.FAULT
        else:
            irradiance = self._compute_irradiance(hour_float)
            raw_gen = float(self.solar_model.calculate_generation(irradiance))
            solar_generation_kw = round(min(self.capacity_kw, max(0.0, raw_gen)), 2)

            if solar_generation_kw <= 0.05:
                solar_generation_kw = 0.0
                status = OperationalStatus.STANDBY
                dc_voltage_v = round(self._rng.uniform(0.0, 15.0), 1)
                ac_voltage_v = round(400.0 + self._rng.uniform(-2.0, 2.0), 1)
                efficiency_percent = 0.0
                inverter_temp_c = round(self.ambient_temp_c + self._rng.uniform(-1.0, 1.0), 1)
            else:
                status = OperationalStatus.RUNNING
                load_ratio = solar_generation_kw / self.capacity_kw
                # Realistic inverter DC bus (580V - 690V) & 3-phase L-L AC (400V nominal)
                dc_voltage_v = round(580.0 + 95.0 * min(1.0, load_ratio + 0.1) + self._rng.uniform(-3.0, 3.0), 1)
                ac_voltage_v = round(400.0 + self._rng.uniform(-2.5, 2.5), 1)
                # Efficiency curve: ~95% at low load peaking at ~97.8%
                efficiency_percent = round(min(98.2, 94.0 + 3.8 * (1.0 - math.exp(-4.0 * load_ratio))), 2)
                inverter_temp_c = round(
                    self.ambient_temp_c + 22.0 * load_ratio + self._rng.uniform(-0.6, 0.6),
                    1,
                )

            self._daily_generation_kwh = round(
                self._daily_generation_kwh + solar_generation_kw * self.step_duration_hours,
                4,
            )
            self._operational_status = status

        reading: Dict[str, Any] = {
            "device_id": self._device_id,
            "device_type": self._device_type.value,
            "timestamp": now.isoformat(),
            "solar_generation_kw": solar_generation_kw,
            "daily_generation_kwh": self._daily_generation_kwh,
            "irradiance_w_per_m2": round(irradiance, 2),
            "installed_capacity_kw": self.capacity_kw,
            "dc_voltage_v": dc_voltage_v,
            "ac_voltage_v": ac_voltage_v,
            "inverter_temp_c": inverter_temp_c,
            "efficiency_percent": efficiency_percent,
            "operating_status": status.value,
            "connection_status": self._connection_status.value,
            "is_simulated": True,
        }
        return self._record_reading(reading)
