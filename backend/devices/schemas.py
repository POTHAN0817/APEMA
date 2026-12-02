"""
Pydantic schemas for the APEMA Phase 11 Hardware-Independent Integration Layer
and Digital Twin devices.
"""

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class DeviceType(str, Enum):
    ENERGY_METER = "energy_meter"
    SOLAR_INVERTER = "solar_inverter"
    BATTERY_BMS = "battery_bms"


class ConnectionStatus(str, Enum):
    ONLINE = "online"
    OFFLINE = "offline"
    DEGRADED = "degraded"


class OperationalStatus(str, Enum):
    RUNNING = "running"
    STANDBY = "standby"
    CHARGING = "charging"
    DISCHARGING = "discharging"
    FAULT = "fault"
    OFFLINE = "offline"


class DeviceValidationIssue(BaseModel):
    severity: str = Field(..., description="'warning' or 'error'")
    code: str = Field(..., description="Machine-readable diagnostic code")
    field: str = Field(..., description="Measurement field that failed check")
    message: str = Field(..., description="Human-readable diagnostic description")


class DeviceValidationResult(BaseModel):
    is_valid: bool = Field(..., description="True when no validation errors occurred")
    warnings: List[DeviceValidationIssue] = Field(default_factory=list)
    errors: List[DeviceValidationIssue] = Field(default_factory=list)
    checked_at: str = Field(..., description="ISO 8601 timestamp when validation ran")


class DeviceSummary(BaseModel):
    device_id: str
    device_name: str
    device_type: DeviceType
    connection_status: ConnectionStatus
    operational_status: OperationalStatus
    is_simulated: bool = Field(default=True, description="Explicitly identifies virtual/simulated device")
    protocol: str = Field(default="virtual_digital_twin")
    last_update: Optional[str] = None
    error_message: Optional[str] = None
    validation: Optional[DeviceValidationResult] = None


class DeviceReadingResponse(BaseModel):
    device_id: str
    device_name: str
    device_type: DeviceType
    connection_status: ConnectionStatus
    operational_status: OperationalStatus
    is_simulated: bool = True
    timestamp: str
    measurements: Dict[str, Any]
    validation: DeviceValidationResult
    error_message: Optional[str] = None


class DeviceHistoryResponse(BaseModel):
    device_id: str
    device_type: DeviceType
    is_simulated: bool = True
    count: int = Field(..., ge=0)
    readings: List[Dict[str, Any]] = Field(default_factory=list)


class DeviceManagerStatusResponse(BaseModel):
    status: str = Field(..., description="'healthy', 'degraded', or 'fault'")
    total_devices: int = Field(..., ge=0)
    online_devices: int = Field(..., ge=0)
    offline_devices: int = Field(..., ge=0)
    faulted_devices: int = Field(..., ge=0)
    data_source_status: str = Field(..., description="e.g. 'SIMULATED_DIGITAL_TWIN'")
    is_simulated: bool = True
    last_update: Optional[str] = None
    devices: List[DeviceSummary] = Field(default_factory=list)


class SystemSnapshotResponse(BaseModel):
    timestamp: str
    is_simulated: bool = True
    data_source_label: str = "SIMULATED DIGITAL TWIN"
    validation_passed: bool
    validation_issues: List[DeviceValidationIssue] = Field(default_factory=list)
    meter: Dict[str, Any]
    solar_inverter: Dict[str, Any]
    battery_bms: Dict[str, Any]
    energy_balance: Dict[str, Any]
    device_counts: Dict[str, int]


class OptimizerContextResponse(BaseModel):
    timestamp: str
    is_simulated: bool = True
    is_valid_for_optimization: bool
    initial_soc: float = Field(..., ge=0.0, le=1.0)
    current_demand_kw: float = Field(..., ge=0.0)
    current_solar_kw: float = Field(..., ge=0.0)
    read_only_mode: bool = True
    validation_issues: List[DeviceValidationIssue] = Field(default_factory=list)
    note: str
