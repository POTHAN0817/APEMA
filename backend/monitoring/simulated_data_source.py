"""
Simulated Data Source for APEMA Real-Time Energy Monitoring.
Generates physically consistent telemetry preserving power balance,
battery constraints, solar capacity, and tariff schedules.
All generated records are marked as SIMULATED.
"""

import math
import random
from datetime import datetime, timezone
from typing import Dict, Any, Optional

from backend.monitoring.data_source import BaseDataSource
from backend.monitoring.schemas import EnergyReading
from battery.battery_model import BatteryModel
from solar.solar_model import SolarPVModel
from tariff.tariff_model import TariffModel


class SimulatedDataSource(BaseDataSource):
    """
    Physically consistent simulated data source.
    Simulates:
    - Commercial office building demand (diurnal curve with stochastic drift)
    - Solar PV generation based on solar altitude and 100 kW plant capacity
    - Battery state updates via BatteryModel (200 kWh, 50 kW, 20%-90% SOC)
    - Tariff rate lookup via TariffModel (₹4.0 to ₹8.0/kWh)
    - Net grid import preserving exact energy balance
    """

    def __init__(
        self,
        battery_capacity_kwh: float = 200.0,
        max_charge_kw: float = 50.0,
        max_discharge_kw: float = 50.0,
        min_soc: float = 0.20,
        max_soc: float = 0.90,
        initial_soc: float = 0.55,
        solar_capacity_kw: float = 100.0,
        step_duration_seconds: float = 2.0,
        seed: Optional[int] = None
    ):
        self._solar_capacity_kw = solar_capacity_kw
        self._step_duration_seconds = step_duration_seconds
        self._step_duration_hours = step_duration_seconds / 3600.0

        # Physical component models
        self.battery = BatteryModel(
            capacity_kwh=battery_capacity_kwh,
            max_charge_kw=max_charge_kw,
            max_discharge_kw=max_discharge_kw,
            min_soc=min_soc,
            max_soc=max_soc,
            initial_soc=initial_soc,
            charge_efficiency=0.95,
            discharge_efficiency=0.95
        )
        self.solar_model = SolarPVModel(
            capacity_kw=solar_capacity_kw,
            performance_ratio=0.80
        )
        self.tariff_model = TariffModel()

        if seed is not None:
            random.seed(seed)

        # Telemetry drift state
        self._demand_drift: float = 0.0
        self._cloud_attenuation: float = 1.0
        self._reading_counter: int = 0
        self._last_reading: Optional[EnergyReading] = None

    @property
    def data_source_name(self) -> str:
        return "Simulated Energy Generator"

    @property
    def is_simulated(self) -> bool:
        return True

    def _get_base_demand(self, hour: float) -> float:
        """
        Diurnal commercial office demand curve based on Hog_office_Byron profile.
        Average ~950 kW during working hours, ~400-500 kW during night hours.
        """
        # Smooth double-sigmoid / diurnal wave
        # Night baseline ~420 kW, midday peak ~960 kW
        if 0.0 <= hour < 6.0:
            base = 400.0 + 30.0 * math.sin(math.pi * hour / 6.0)
        elif 6.0 <= hour < 9.0:
            # Morning ramp-up
            progress = (hour - 6.0) / 3.0
            base = 420.0 + (920.0 - 420.0) * (0.5 - 0.5 * math.cos(math.pi * progress))
        elif 9.0 <= hour < 17.0:
            # Business hours peak with slight midday dip
            base = 920.0 + 60.0 * math.sin(math.pi * (hour - 9.0) / 8.0)
        elif 17.0 <= hour < 21.0:
            # Evening step-down
            progress = (hour - 17.0) / 4.0
            base = 900.0 - (900.0 - 480.0) * (0.5 - 0.5 * math.cos(math.pi * progress))
        else:
            base = 480.0 - (480.0 - 400.0) * ((hour - 21.0) / 3.0)

        # Apply continuous mean-reverting stochastic drift
        self._demand_drift = 0.92 * self._demand_drift + random.gauss(0.0, 8.0)
        # Cap drift within +/- 45 kW
        self._demand_drift = max(-45.0, min(45.0, self._demand_drift))

        return max(200.0, base + self._demand_drift)

    def _get_solar_irradiance(self, hour: float) -> float:
        """
        Estimate solar irradiance in W/m2 based on time of day.
        Sunrise ~06:00, sunset ~18:00, peak ~950 W/m2 at 12:30.
        """
        if hour < 6.0 or hour > 18.2:
            return 0.0

        solar_hour_angle = (hour - 6.0) / (18.2 - 6.0)  # 0 to 1
        clear_sky_irradiance = 1000.0 * math.sin(math.pi * solar_hour_angle)

        # Cloud attenuation drift (smoothly varying between 0.65 and 1.0)
        self._cloud_attenuation += random.gauss(0.0, 0.02)
        self._cloud_attenuation = max(0.65, min(1.0, self._cloud_attenuation))

        return max(0.0, clear_sky_irradiance * self._cloud_attenuation)

    def _decide_battery_action(self, tariff: float, solar_kw: float, demand_kw: float) -> tuple[float, float]:
        """
        Price-aware heuristic battery dispatch:
        - When tariff is high (₹7.0 - ₹8.0/kWh): discharge to shave peak import.
        - When tariff is low (₹4.0/kWh): charge from grid/solar to store cheap energy.
        - When solar exceeds demand: absorb excess solar.
        - Avoid simultaneous charge and discharge.
        Returns: (desired_charge_kw, desired_discharge_kw)
        """
        desired_charge = 0.0
        desired_discharge = 0.0

        soc = self.battery.soc

        # High tariff peak hours (₹7.0 or ₹8.0/kWh)
        if tariff >= 7.0:
            if soc > (self.battery.min_soc + 0.02):
                # Target discharge up to max discharge (50 kW)
                desired_discharge = min(self.battery.max_discharge_kw, demand_kw)
        # Low tariff off-peak hours (₹4.0/kWh)
        elif tariff <= 4.0:
            if soc < (self.battery.max_soc - 0.02):
                # Opportunistic charge from cheap off-peak electricity
                desired_charge = self.battery.max_charge_kw
        # Moderate tariff (₹5.0 - ₹6.0/kWh)
        else:
            # If excess solar is available, charge battery with surplus
            surplus_solar = max(0.0, solar_kw - demand_kw)
            if surplus_solar > 0 and soc < (self.battery.max_soc - 0.02):
                desired_charge = min(self.battery.max_charge_kw, surplus_solar)
            elif soc > 0.70 and tariff >= 6.0:
                # Moderate discharge during standard commercial peak
                desired_discharge = min(30.0, demand_kw)

        # Enforce mutual exclusion
        if desired_charge > 0.0:
            desired_discharge = 0.0

        return desired_charge, desired_discharge

    def get_latest_reading(self) -> EnergyReading:
        """
        Advance one simulation step and return an EnergyReading.
        Ensures strict power balance and physical boundaries.
        """
        now = datetime.now().astimezone()
        hour_float = now.hour + now.minute / 60.0 + now.second / 3600.0
        hour_int = now.hour

        # 1. Tariff lookup
        tariff = self.tariff_model.get_price(hour_int)

        # 2. Demand calculation
        demand_kw = round(self._get_base_demand(hour_float), 2)

        # 3. Solar generation
        irradiance = self._get_solar_irradiance(hour_float)
        solar_generation_kw = round(float(self.solar_model.calculate_generation(irradiance)), 2)

        # 4. Battery heuristic dispatch
        req_charge, req_discharge = self._decide_battery_action(tariff, solar_generation_kw, demand_kw)

        actual_charge_kw = 0.0
        actual_discharge_kw = 0.0

        # Execute battery transition through the official BatteryModel
        if req_charge > 0.0:
            accepted_energy = self.battery.charge(
                power_kw=req_charge,
                duration_hours=self._step_duration_hours
            )
            # Reconstruct effective average power kW = energy / (dt * eff)
            if self._step_duration_hours > 0 and self.battery.charge_efficiency > 0:
                actual_charge_kw = round(
                    accepted_energy / (self._step_duration_hours * self.battery.charge_efficiency),
                    2
                )
            else:
                actual_charge_kw = round(req_charge, 2)
            actual_charge_kw = min(self.battery.max_charge_kw, actual_charge_kw)

        elif req_discharge > 0.0:
            delivered_energy = self.battery.discharge(
                power_kw=req_discharge,
                duration_hours=self._step_duration_hours
            )
            if self._step_duration_hours > 0:
                actual_discharge_kw = round(
                    delivered_energy / self._step_duration_hours,
                    2
                )
            else:
                actual_discharge_kw = round(req_discharge, 2)
            actual_discharge_kw = min(self.battery.max_discharge_kw, actual_discharge_kw)

        # Double check mutual exclusion
        if actual_charge_kw > 0.0:
            actual_discharge_kw = 0.0

        # Current battery state
        soc_percent = round(self.battery.soc * 100.0, 2)
        battery_energy_kwh = round(self.battery.energy_kwh, 2)

        # 5. Energy balance & Grid import
        # Balance equation: P_grid + P_solar - P_curtail + P_discharge = P_demand + P_charge
        # net_load = P_demand + P_charge - P_solar - P_discharge
        net_load = demand_kw + actual_charge_kw - solar_generation_kw - actual_discharge_kw

        if net_load >= 0.0:
            grid_import_kw = round(net_load, 2)
            solar_curtailment_kw = 0.0
            solar_used_kw = solar_generation_kw
        else:
            # Excess generation (solar curtailment/export disabled)
            grid_import_kw = 0.0
            solar_curtailment_kw = round(abs(net_load), 2)
            solar_used_kw = round(max(0.0, solar_generation_kw - solar_curtailment_kw), 2)

        # 6. Performance metrics
        total_load = demand_kw + actual_charge_kw

        # Solar utilization (%)
        if solar_generation_kw > 0.0:
            solar_utilization_percent = round(min(100.0, (solar_used_kw / solar_generation_kw) * 100.0), 2)
        else:
            solar_utilization_percent = 0.0

        # Grid dependency (%)
        if total_load > 0.0:
            grid_dependency_percent = round(min(100.0, (grid_import_kw / total_load) * 100.0), 2)
        else:
            grid_dependency_percent = 0.0

        # Grid cost run rate (INR / hour)
        grid_cost_rate = round(grid_import_kw * tariff, 2)

        self._reading_counter += 1
        reading = EnergyReading(
            timestamp=now.isoformat(),
            demand_kw=demand_kw,
            solar_generation_kw=solar_generation_kw,
            battery_charge_kw=actual_charge_kw,
            battery_discharge_kw=actual_discharge_kw,
            battery_soc_percent=soc_percent,
            battery_energy_kwh=battery_energy_kwh,
            grid_import_kw=grid_import_kw,
            solar_used_kw=solar_used_kw,
            solar_curtailment_kw=solar_curtailment_kw,
            tariff_inr_per_kwh=float(tariff),
            grid_cost_rate_inr_per_hour=grid_cost_rate,
            solar_utilization_percent=solar_utilization_percent,
            grid_dependency_percent=grid_dependency_percent,
            is_simulated=True
        )

        self._last_reading = reading
        return reading

    def get_status(self) -> Dict[str, Any]:
        return {
            "source_name": self.data_source_name,
            "is_simulated": self.is_simulated,
            "readings_generated": self._reading_counter,
            "battery_capacity_kwh": self.battery.capacity_kwh,
            "solar_capacity_kw": self._solar_capacity_kw,
            "current_soc_percent": round(self.battery.soc * 100.0, 2),
            "step_duration_seconds": self._step_duration_seconds,
        }
