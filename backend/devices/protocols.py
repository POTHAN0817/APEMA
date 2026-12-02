"""
Communication Interface Preparation for Future Physical Hardware Integration.

Defines clean protocol abstractions for:
- Modbus TCP (Smart electricity meters, PV inverters, industrial BESS controllers)
- MQTT (IoT telemetry gateways, BMS topics, building sub-meters)

IMPORTANT:
No physical hardware or external MQTT broker is connected in Phase 11.
These classes establish typed adapter contracts so future field drivers can be
plugged into DeviceManager without modifying optimization, monitoring, or UI layers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ModbusTCPConfig:
    """Configuration template for a future Modbus TCP device connection."""
    host: str = "192.168.1.100"
    port: int = 502
    unit_id: int = 1
    timeout_seconds: float = 3.0
    register_map: Dict[str, int] = field(default_factory=dict)


@dataclass
class MQTTConfig:
    """Configuration template for a future MQTT telemetry subscription."""
    broker_host: str = "127.0.0.1"
    broker_port: int = 1883
    client_id: str = "apema-ems-gateway"
    topics: List[str] = field(default_factory=list)
    qos: int = 1
    use_tls: bool = False


class BaseCommunicationAdapter(ABC):
    """
    Abstract protocol adapter contract for physical equipment drivers.
    """

    @property
    @abstractmethod
    def protocol_name(self) -> str:
        pass

    @property
    @abstractmethod
    def is_hardware_connected(self) -> bool:
        pass

    @abstractmethod
    def connect(self) -> bool:
        pass

    @abstractmethod
    def disconnect(self) -> None:
        pass

    @abstractmethod
    def fetch_telemetry(self) -> Dict[str, Any]:
        pass


class ModbusTCPAdapterStub(BaseCommunicationAdapter):
    """
    Preparation interface for future Modbus TCP integration (e.g. pymodbus).
    Does NOT claim active hardware connectivity.
    """

    def __init__(self, config: Optional[ModbusTCPConfig] = None):
        self.config = config or ModbusTCPConfig()
        self._connected = False

    @property
    def protocol_name(self) -> str:
        return "modbus_tcp_interface"

    @property
    def is_hardware_connected(self) -> bool:
        return self._connected

    def connect(self) -> bool:
        raise NotImplementedError(
            "Modbus TCP physical adapter is an unimplemented interface stub in Phase 11. "
            "No physical Modbus equipment is connected."
        )

    def disconnect(self) -> None:
        self._connected = False

    def read_holding_registers(self, address: int, count: int) -> List[int]:
        raise NotImplementedError(
            f"Cannot read Modbus holding registers ({address}, count={count}): physical hardware not connected."
        )

    def fetch_telemetry(self) -> Dict[str, Any]:
        raise NotImplementedError("Modbus TCP telemetry requires a physical field device connection.")


class MQTTAdapterStub(BaseCommunicationAdapter):
    """
    Preparation interface for future MQTT broker integration (e.g. paho-mqtt).
    Does NOT connect to or require an external MQTT broker in Phase 11.
    """

    def __init__(self, config: Optional[MQTTConfig] = None):
        self.config = config or MQTTConfig()
        self._connected = False

    @property
    def protocol_name(self) -> str:
        return "mqtt_interface"

    @property
    def is_hardware_connected(self) -> bool:
        return self._connected

    def connect(self) -> bool:
        raise NotImplementedError(
            "MQTT broker adapter is an unimplemented interface stub in Phase 11. "
            "No external MQTT broker is connected."
        )

    def disconnect(self) -> None:
        self._connected = False

    def subscribe_topic(self, topic: str) -> None:
        raise NotImplementedError(f"Cannot subscribe to MQTT topic '{topic}': no broker connected.")

    def parse_payload(self, topic: str, payload: bytes) -> Dict[str, Any]:
        raise NotImplementedError("MQTT payload parser requires active broker integration.")

    def fetch_telemetry(self) -> Dict[str, Any]:
        raise NotImplementedError("MQTT telemetry requires an active broker connection.")
