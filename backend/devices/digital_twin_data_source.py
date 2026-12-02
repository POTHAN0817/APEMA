"""
Monitoring DataSource Adapter backed by the Phase 11 Digital Twin DeviceManager.
Integrates VirtualEnergyMeter, VirtualSolarInverter, VirtualBatteryBMS, and
DeviceDataValidator directly into Phase 9 MonitoringService.
"""

from typing import Any, Dict, Optional

from backend.devices.device_manager import DeviceManager, get_device_manager
from backend.monitoring.data_source import BaseDataSource
from backend.monitoring.schemas import EnergyReading


class DigitalTwinDataSource(BaseDataSource):
    """
    Adapter bridging DeviceManager unified snapshots to MonitoringService EnergyReading.
    """

    def __init__(self, device_manager: Optional[DeviceManager] = None):
        self.device_manager = device_manager or get_device_manager()

    @property
    def data_source_name(self) -> str:
        return "Simulated Digital Twin Devices"

    @property
    def is_simulated(self) -> bool:
        return self.device_manager.get_status().is_simulated

    def get_latest_reading(self) -> EnergyReading:
        snapshot = self.device_manager.get_system_snapshot(step_simulation=True)
        eb = snapshot.energy_balance

        return EnergyReading(
            timestamp=snapshot.timestamp,
            demand_kw=float(eb["demand_kw"]),
            solar_generation_kw=float(eb["solar_generation_kw"]),
            battery_charge_kw=float(eb["battery_charge_kw"]),
            battery_discharge_kw=float(eb["battery_discharge_kw"]),
            battery_soc_percent=float(eb["battery_soc_percent"]),
            battery_energy_kwh=float(eb["battery_energy_kwh"]),
            grid_import_kw=float(eb["grid_import_kw"]),
            solar_used_kw=float(eb["solar_used_kw"]),
            solar_curtailment_kw=float(eb["solar_curtailment_kw"]),
            tariff_inr_per_kwh=float(eb["tariff_inr_per_kwh"]),
            grid_cost_rate_inr_per_hour=float(eb["grid_cost_rate_inr_per_hour"]),
            solar_utilization_percent=float(eb["solar_utilization_percent"]),
            grid_dependency_percent=float(eb["grid_dependency_percent"]),
            is_simulated=snapshot.is_simulated,
        )

    def get_status(self) -> Dict[str, Any]:
        status = self.device_manager.get_status()
        return {
            "source_name": self.data_source_name,
            "is_simulated": status.is_simulated,
            "total_devices": status.total_devices,
            "online_devices": status.online_devices,
            "offline_devices": status.offline_devices,
            "faulted_devices": status.faulted_devices,
            "data_source_status": status.data_source_status,
        }
