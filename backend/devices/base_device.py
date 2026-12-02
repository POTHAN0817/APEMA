"""
Base abstract device class for the APEMA Hardware-Independent Device Abstraction Layer.
Defines the common contract implemented by all virtual and future physical devices.
"""

from abc import ABC, abstractmethod
from collections import deque
from datetime import datetime
from typing import Any, Dict, List, Optional

from backend.devices.schemas import (
    ConnectionStatus,
    DeviceSummary,
    DeviceType,
    DeviceValidationResult,
    OperationalStatus,
)


class BaseDevice(ABC):
    """
    Common interface for APEMA energy devices (meters, solar inverters, BMS).
    """

    def __init__(
        self,
        device_id: str,
        device_name: str,
        device_type: DeviceType,
        is_simulated: bool = True,
        protocol: str = "virtual_digital_twin",
        max_history: int = 500,
    ):
        self._device_id = device_id
        self._device_name = device_name
        self._device_type = device_type
        self._is_simulated = is_simulated
        self._protocol = protocol

        self._connection_status: ConnectionStatus = ConnectionStatus.ONLINE
        self._operational_status: OperationalStatus = OperationalStatus.RUNNING
        self._last_error: Optional[str] = None
        self._last_update: Optional[str] = None
        self._last_measurements: Optional[Dict[str, Any]] = None
        self._last_validation: Optional[DeviceValidationResult] = None
        self._history: deque[Dict[str, Any]] = deque(maxlen=max_history)

    @property
    def device_id(self) -> str:
        return self._device_id

    @property
    def device_name(self) -> str:
        return self._device_name

    @property
    def device_type(self) -> DeviceType:
        return self._device_type

    @property
    def is_simulated(self) -> bool:
        return self._is_simulated

    @property
    def protocol(self) -> str:
        return self._protocol

    @property
    def connection_status(self) -> ConnectionStatus:
        return self._connection_status

    @property
    def operational_status(self) -> OperationalStatus:
        return self._operational_status

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    @property
    def last_update(self) -> Optional[str]:
        return self._last_update

    @property
    def last_validation(self) -> Optional[DeviceValidationResult]:
        return self._last_validation

    def set_connection_status(self, status: ConnectionStatus, error_message: Optional[str] = None) -> None:
        self._connection_status = status
        if status == ConnectionStatus.OFFLINE:
            self._operational_status = OperationalStatus.OFFLINE
            self._last_error = error_message or f"Device '{self._device_id}' is offline."
        elif error_message:
            self._last_error = error_message
        elif status == ConnectionStatus.ONLINE and self._operational_status == OperationalStatus.OFFLINE:
            self._operational_status = OperationalStatus.RUNNING
            self._last_error = None

    def set_operational_status(self, status: OperationalStatus, error_message: Optional[str] = None) -> None:
        self._operational_status = status
        if status == OperationalStatus.FAULT:
            self._last_error = error_message or f"Device '{self._device_id}' reported a fault."
        elif status == OperationalStatus.OFFLINE:
            self._connection_status = ConnectionStatus.OFFLINE
            self._last_error = error_message or f"Device '{self._device_id}' is offline."
        elif error_message:
            self._last_error = error_message

    def report_error(self, message: str) -> None:
        self._last_error = message

    def clear_error(self) -> None:
        self._last_error = None

    def set_last_validation(self, validation: DeviceValidationResult) -> None:
        self._last_validation = validation

    def _record_reading(self, measurements: Dict[str, Any]) -> Dict[str, Any]:
        """Store measurement snapshot in device ring buffer without mutating payload."""
        ts = measurements.get("timestamp") or datetime.now().astimezone().isoformat()
        self._last_update = ts
        self._last_measurements = measurements
        self._history.append(measurements)
        return measurements

    @abstractmethod
    def read_latest(self) -> Dict[str, Any]:
        """
        Poll or compute the latest measurement dictionary from the device.
        Must raise RuntimeError/ConnectionError or return explicit offline/fault
        metadata when the device is unreachable.
        """
        pass

    def get_latest(self) -> Optional[Dict[str, Any]]:
        """Return most recently sampled measurement without forcing a new step."""
        return self._last_measurements

    def get_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Return up to `limit` historical readings in chronological order."""
        items = list(self._history)
        if limit and limit > 0:
            return items[-limit:]
        return items

    def get_metadata(self) -> DeviceSummary:
        return DeviceSummary(
            device_id=self._device_id,
            device_name=self._device_name,
            device_type=self._device_type,
            connection_status=self._connection_status,
            operational_status=self._operational_status,
            is_simulated=self._is_simulated,
            protocol=self._protocol,
            last_update=self._last_update,
            error_message=self._last_error,
            validation=self._last_validation,
        )
