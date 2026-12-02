"""
Pydantic schemas for the APEMA Real-Time Energy Monitoring module.
"""

from pydantic import BaseModel, Field
from typing import List, Optional


class EnergyReading(BaseModel):
    """
    Single snapshot reading of building and energy system metrics.
    All simulated data must have is_simulated=True.
    """
    timestamp: str = Field(..., description="ISO 8601 formatted timestamp")
    demand_kw: float = Field(..., ge=0.0, description="Building electricity demand in kW")
    solar_generation_kw: float = Field(..., ge=0.0, description="Solar PV generation in kW")
    battery_charge_kw: float = Field(..., ge=0.0, description="Battery charging power in kW")
    battery_discharge_kw: float = Field(..., ge=0.0, description="Battery discharging power in kW")
    battery_soc_percent: float = Field(..., ge=0.0, le=100.0, description="Battery State of Charge percentage (20% to 90% nominal)")
    battery_energy_kwh: float = Field(..., ge=0.0, description="Battery stored energy in kWh")
    grid_import_kw: float = Field(..., ge=0.0, description="Grid electricity import in kW (non-negative)")
    solar_used_kw: float = Field(default=0.0, ge=0.0, description="Solar PV power utilized locally or stored (kW)")
    solar_curtailment_kw: float = Field(default=0.0, ge=0.0, description="Curtailed surplus solar PV power (kW)")
    tariff_inr_per_kwh: float = Field(..., ge=0.0, description="Current electricity tariff in INR per kWh")
    grid_cost_rate_inr_per_hour: float = Field(..., ge=0.0, description="Instantaneous grid cost run rate in INR/hour")
    solar_utilization_percent: float = Field(..., ge=0.0, le=100.0, description="Solar generation consumed directly or stored (%)")
    grid_dependency_percent: float = Field(..., ge=0.0, le=100.0, description="Fraction of building load supplied by the grid (%)")
    is_simulated: bool = Field(default=True, description="Flag explicitly designating reading as simulated")


class MonitoringStatus(BaseModel):
    """
    Current health and operational status of the monitoring service.
    """
    status: str = Field(default="active", description="Monitoring service status ('active', 'idle', 'error')")
    data_source_type: str = Field(default="simulated", description="Data source kind ('simulated', 'smart_meter', 'inverter_bms')")
    last_update: Optional[str] = Field(default=None, description="ISO timestamp of most recent reading")
    is_simulated: bool = Field(default=True, description="True if using simulated generator")
    total_readings: int = Field(default=0, ge=0, description="Total readings generated/recorded since service start")
    active_subscribers: int = Field(default=0, ge=0, description="Number of currently connected WebSocket clients")
    update_interval_seconds: float = Field(default=2.0, description="Cadence of real-time telemetry updates")


class MonitoringHistoryResponse(BaseModel):
    """
    Historical series of energy readings.
    """
    count: int = Field(..., ge=0, description="Number of readings returned")
    is_simulated: bool = Field(default=True, description="True if data is simulated")
    readings: List[EnergyReading] = Field(default_factory=list, description="Ordered chronological energy readings")
