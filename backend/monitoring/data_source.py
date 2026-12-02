"""
Base abstract data source for APEMA Energy Monitoring.
Allows seamless swapping between simulated data and real physical sensors
(smart meters, solar inverters, BMS, building management systems).
"""

from abc import ABC, abstractmethod
from typing import Dict, Any
from backend.monitoring.schemas import EnergyReading


class BaseDataSource(ABC):
    """
    Abstract base class for all energy monitoring data sources.
    """

    @property
    @abstractmethod
    def data_source_name(self) -> str:
        """Identifier name of the data source."""
        pass

    @property
    @abstractmethod
    def is_simulated(self) -> bool:
        """Indicates whether this source produces synthetic/simulated readings."""
        pass

    @abstractmethod
    def get_latest_reading(self) -> EnergyReading:
        """
        Generate or fetch the latest energy reading.
        Must preserve physical energy balance and system constraints.
        """
        pass

    @abstractmethod
    def get_status(self) -> Dict[str, Any]:
        """
        Return diagnostic information about the data source.
        """
        pass
