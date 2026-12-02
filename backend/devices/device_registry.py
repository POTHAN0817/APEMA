"""
Device Registry for APEMA Digital Twin & Hardware Abstraction Layer.
Supports device registration, lookup by ID, and discovery by DeviceType.
"""

from typing import Dict, List, Optional

from backend.devices.base_device import BaseDevice
from backend.devices.schemas import DeviceType


class DeviceRegistry:
    """Thread-safe / structured registry of energy devices."""

    def __init__(self) -> None:
        self._devices: Dict[str, BaseDevice] = {}

    def register(self, device: BaseDevice) -> None:
        if device.device_id in self._devices:
            raise ValueError(f"Device ID '{device.device_id}' is already registered.")
        self._devices[device.device_id] = device

    def unregister(self, device_id: str) -> None:
        if device_id not in self._devices:
            raise KeyError(f"Device ID '{device_id}' is not registered.")
        del self._devices[device_id]

    def get(self, device_id: str) -> Optional[BaseDevice]:
        return self._devices.get(device_id)

    def get_by_type(self, device_type: DeviceType) -> List[BaseDevice]:
        return [d for d in self._devices.values() if d.device_type == device_type]

    def list_all(self) -> List[BaseDevice]:
        return list(self._devices.values())

    def count(self) -> int:
        return len(self._devices)
