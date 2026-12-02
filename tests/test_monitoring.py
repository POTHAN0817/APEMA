"""
Unit and integration tests for APEMA Phase 9 Real-Time Monitoring.
Tests simulated data source physical consistency, monitoring service,
WebSocket connection handling, and FastAPI route handlers.
"""

import asyncio
import pytest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.monitoring.schemas import (
    EnergyReading,
    MonitoringStatus,
    MonitoringHistoryResponse,
)
from backend.monitoring.simulated_data_source import SimulatedDataSource
from backend.monitoring.monitoring_service import MonitoringService, get_monitoring_service
from backend.main import (
    get_monitoring_status,
    get_monitoring_latest,
    get_monitoring_history,
)


class DummyWebSocket:
    """Mock WebSocket for testing broadcast and connection management without network."""
    def __init__(self):
        self.accepted = False
        self.closed = False
        self.sent_messages = []

    async def accept(self):
        self.accepted = True

    async def send_text(self, text: str):
        if self.closed:
            raise ConnectionResetError("Connection closed")
        self.sent_messages.append(text)

    async def close(self):
        self.closed = True


def test_simulated_data_source_structure():
    """Verify that simulated readings contain all 10 required fields and is_simulated=True."""
    source = SimulatedDataSource(seed=42)
    reading = source.get_latest_reading()

    assert isinstance(reading, EnergyReading)
    assert reading.is_simulated is True
    assert reading.demand_kw >= 0.0
    assert 0.0 <= reading.solar_generation_kw <= 100.0
    assert 0.0 <= reading.battery_charge_kw <= 50.0
    assert 0.0 <= reading.battery_discharge_kw <= 50.0
    assert 20.0 <= reading.battery_soc_percent <= 90.0
    assert reading.battery_energy_kwh >= 0.0
    assert reading.grid_import_kw >= 0.0
    assert reading.tariff_inr_per_kwh in [4.0, 5.0, 6.0, 7.0, 8.0]
    assert reading.grid_cost_rate_inr_per_hour >= 0.0
    assert 0.0 <= reading.solar_utilization_percent <= 100.0
    assert 0.0 <= reading.grid_dependency_percent <= 100.0


def test_simulated_data_source_physical_consistency():
    """Verify physical consistency over 50 consecutive readings."""
    source = SimulatedDataSource(seed=123)

    for step in range(50):
        r = source.get_latest_reading()

        # 1. Non-negative grid import
        assert r.grid_import_kw >= 0.0

        # 2. Solar generation does not exceed capacity
        assert r.solar_generation_kw <= 100.0

        # 3. Converter limits
        assert r.battery_charge_kw <= 50.0
        assert r.battery_discharge_kw <= 50.0

        # 4. Simultaneous charge and discharge strictly forbidden
        assert not (r.battery_charge_kw > 0.05 and r.battery_discharge_kw > 0.05), (
            f"Simultaneous charge ({r.battery_charge_kw} kW) and discharge ({r.battery_discharge_kw} kW) detected!"
        )

        # 5. SOC stays within safe battery bounds [20%, 90%]
        assert 19.99 <= r.battery_soc_percent <= 90.01, (
            f"SOC out of bounds: {r.battery_soc_percent}%"
        )

        # 6. Energy balance check:
        # Generation + Grid + Discharge = Demand + Charge + Curtailment
        supply = r.grid_import_kw + r.solar_generation_kw + r.battery_discharge_kw
        demand = r.demand_kw + r.battery_charge_kw

        # supply should equal demand (or supply > demand if solar is curtailed)
        assert supply >= demand - 0.1, (
            f"Energy balance violation: supply={supply:.2f} kW < demand={demand:.2f} kW"
        )


def test_monitoring_service_history_and_latest():
    """Test MonitoringService in-memory buffering and history limits."""
    service = MonitoringService(max_history=10, update_interval_seconds=0.1)

    # Initially empty or generates on first get
    latest = service.get_latest()
    assert latest.is_simulated is True
    assert len(service.history) == 1

    # Fill buffer beyond capacity
    for _ in range(15):
        service._produce_reading()

    assert len(service.history) == 10  # Max capacity respected

    # History endpoint
    history_resp = service.get_history(limit=5)
    assert history_resp.count == 5
    assert len(history_resp.readings) == 5
    assert history_resp.is_simulated is True


def test_monitoring_service_websocket_broadcast():
    """Test WebSocket connection registration, initial dispatch, and broadcast."""
    async def _test():
        service = MonitoringService(max_history=5, update_interval_seconds=0.1)
        ws1 = DummyWebSocket()
        ws2 = DummyWebSocket()

        await service.connect(ws1)
        await service.connect(ws2)

        assert ws1.accepted is True
        assert ws2.accepted is True
        assert len(service.active_connections) == 2
        # Each received the latest reading upon connecting
        assert len(ws1.sent_messages) == 1
        assert len(ws2.sent_messages) == 1

        # Broadcast new reading
        new_reading = service._produce_reading()
        await service.broadcast(new_reading)

        assert len(ws1.sent_messages) == 2
        assert len(ws2.sent_messages) == 2
        assert "demand_kw" in ws1.sent_messages[-1]

        # Clean disconnect
        service.disconnect(ws1)
        assert len(service.active_connections) == 1
        assert ws1 not in service.active_connections

    asyncio.run(_test())


def test_monitoring_endpoints():
    """Test FastAPI GET route functions directly."""
    # 1. GET /monitoring/status
    status = get_monitoring_status()
    assert isinstance(status, MonitoringStatus)
    assert status.is_simulated is True
    assert status.data_source_type != ""

    # 2. GET /monitoring/latest
    latest = get_monitoring_latest()
    assert isinstance(latest, EnergyReading)
    assert latest.is_simulated is True
    assert latest.demand_kw > 0
    assert latest.tariff_inr_per_kwh > 0

    # 3. GET /monitoring/history
    history = get_monitoring_history(limit=10)
    assert isinstance(history, MonitoringHistoryResponse)
    assert history.count > 0
    assert history.is_simulated is True
    assert len(history.readings) <= 10
