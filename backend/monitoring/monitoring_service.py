"""
Monitoring Service for APEMA.
Coordinates live data ingestion from data sources, manages in-memory
historical ring buffer, and handles WebSocket streaming to dashboard clients.
"""

import asyncio
import logging
from collections import deque
from typing import List, Optional, Set
from fastapi import WebSocket

from backend.monitoring.schemas import (
    EnergyReading,
    MonitoringStatus,
    MonitoringHistoryResponse,
)
from backend.monitoring.data_source import BaseDataSource
from backend.monitoring.simulated_data_source import SimulatedDataSource

logger = logging.getLogger("apema.monitoring")


class MonitoringService:
    """
    Central monitoring service coordinating data acquisition and live push notifications.
    """

    def __init__(
        self,
        data_source: Optional[BaseDataSource] = None,
        max_history: int = 500,
        update_interval_seconds: float = 2.0,
    ):
        self.data_source: BaseDataSource = data_source or SimulatedDataSource(
            step_duration_seconds=update_interval_seconds
        )
        self.update_interval_seconds: float = update_interval_seconds
        self.history: deque[EnergyReading] = deque(maxlen=max_history)
        self.active_connections: Set[WebSocket] = set()
        self._background_task: Optional[asyncio.Task] = None
        self._is_running: bool = False
        self._total_readings_count: int = 0
        self._last_reading: Optional[EnergyReading] = None

    @property
    def is_running(self) -> bool:
        return self._is_running

    async def start(self) -> None:
        """Start the background streaming worker."""
        if self._is_running:
            return

        self._is_running = True
        # Generate initial reading immediately
        self._produce_reading()

        # Start asynchronous telemetry loop
        self._background_task = asyncio.create_task(self._telemetry_loop())
        logger.info(
            "MonitoringService started with %s at interval %.1fs",
            self.data_source.data_source_name,
            self.update_interval_seconds
        )

    async def stop(self) -> None:
        """Stop the background worker and close open connections."""
        self._is_running = False
        if self._background_task and not self._background_task.done():
            self._background_task.cancel()
            try:
                await self._background_task
            except asyncio.CancelledError:
                pass

        # Disconnect all active client sockets
        for ws in list(self.active_connections):
            try:
                await ws.close()
            except Exception:
                pass
        self.active_connections.clear()
        logger.info("MonitoringService stopped")

    def _produce_reading(self) -> EnergyReading:
        """Poll the data source, store in history, and return reading."""
        reading = self.data_source.get_latest_reading()
        self.history.append(reading)
        self._last_reading = reading
        self._total_readings_count += 1
        return reading

    async def _telemetry_loop(self) -> None:
        """Asynchronous periodic broadcast loop."""
        while self._is_running:
            try:
                reading = self._produce_reading()
                await self.broadcast(reading)
                await asyncio.sleep(self.update_interval_seconds)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Error in monitoring telemetry loop: %s", exc)
                await asyncio.sleep(self.update_interval_seconds)

    async def connect(self, websocket: WebSocket) -> None:
        """Register a new WebSocket client and immediately dispatch latest state."""
        await websocket.accept()
        self.active_connections.add(websocket)

        # Immediately send latest reading so client doesn't see blank UI
        if self._last_reading is None:
            self._produce_reading()

        if self._last_reading is not None:
            try:
                await websocket.send_text(self._last_reading.model_dump_json())
            except Exception:
                self.disconnect(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        """Unregister a disconnected WebSocket client."""
        self.active_connections.discard(websocket)

    async def broadcast(self, reading: EnergyReading) -> None:
        """Push a serialized reading to all currently connected dashboard clients."""
        if not self.active_connections:
            return

        payload = reading.model_dump_json()
        dead_connections: List[WebSocket] = []

        for ws in list(self.active_connections):
            try:
                await ws.send_text(payload)
            except Exception:
                dead_connections.append(ws)

        for ws in dead_connections:
            self.disconnect(ws)

    def get_status(self) -> MonitoringStatus:
        """Return operational status of the monitoring engine."""
        return MonitoringStatus(
            status="active" if self._is_running else "idle",
            data_source_type=self.data_source.data_source_name.lower().replace(" ", "_"),
            last_update=self._last_reading.timestamp if self._last_reading else None,
            is_simulated=self.data_source.is_simulated,
            total_readings=self._total_readings_count,
            active_subscribers=len(self.active_connections),
            update_interval_seconds=self.update_interval_seconds,
        )

    def get_latest(self) -> EnergyReading:
        """Return the most recent reading, generating one if history is empty."""
        if self._last_reading is None:
            return self._produce_reading()
        return self._last_reading

    def get_history(self, limit: int = 100) -> MonitoringHistoryResponse:
        """Return up to `limit` historical readings in chronological order."""
        if not self.history:
            self._produce_reading()

        items = list(self.history)
        if limit and limit > 0:
            items = items[-limit:]

        return MonitoringHistoryResponse(
            count=len(items),
            is_simulated=self.data_source.is_simulated,
            readings=items,
        )


# Global singleton instance
_monitoring_service_instance: Optional[MonitoringService] = None


def get_monitoring_service() -> MonitoringService:
    """Retrieve or initialize the global MonitoringService singleton backed by the Digital Twin."""
    global _monitoring_service_instance
    if _monitoring_service_instance is None:
        from backend.devices.digital_twin_data_source import DigitalTwinDataSource

        _monitoring_service_instance = MonitoringService(
            data_source=DigitalTwinDataSource()
        )
    return _monitoring_service_instance
