"""
APEMA Hardware-Independent Device Integration & Digital Twin Package (Phase 11).
"""

from backend.devices.base_device import BaseDevice
from backend.devices.device_manager import DeviceManager, get_device_manager
from backend.devices.device_registry import DeviceRegistry
from backend.devices.digital_twin_data_source import DigitalTwinDataSource
from backend.devices.protocols import (
    BaseCommunicationAdapter,
    ModbusTCPAdapterStub,
    ModbusTCPConfig,
    MQTTAdapterStub,
    MQTTConfig,
)
from backend.devices.schemas import (
    ConnectionStatus,
    DeviceHistoryResponse,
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

__all__ = [
    "BaseDevice",
    "DeviceManager",
    "get_device_manager",
    "DeviceRegistry",
    "DigitalTwinDataSource",
    "BaseCommunicationAdapter",
    "ModbusTCPAdapterStub",
    "ModbusTCPConfig",
    "MQTTAdapterStub",
    "MQTTConfig",
    "ConnectionStatus",
    "DeviceHistoryResponse",
    "DeviceManagerStatusResponse",
    "DeviceReadingResponse",
    "DeviceSummary",
    "DeviceType",
    "DeviceValidationIssue",
    "DeviceValidationResult",
    "OperationalStatus",
    "OptimizerContextResponse",
    "SystemSnapshotResponse",
    "DeviceDataValidator",
    "VirtualBatteryBMS",
    "VirtualEnergyMeter",
    "VirtualSolarInverter",
]
