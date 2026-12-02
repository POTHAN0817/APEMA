"""
Configurable Solar Generation Forecasting Interface (Phase 12).

Preserves the distinction between:
- Physical PV simulation baseline (SolarPVModel, 100 kW, 0.80 PR)
- Synthetic weather-scenario evaluation profiles ('clear_sky', 'partly_cloudy', 'overcast')

IMPORTANT:
No measured solar irradiance or weather dataset exists in this repository.
This module does NOT claim to have learned real meteorological solar behavior.
All generated solar forecasts are explicitly flagged with is_simulated=True.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

from solar.solar_model import SolarPVModel

# Base illustrative hourly clear-sky irradiance (W/m^2) matching solar/solar_forecast.py
DEFAULT_CLEAR_SKY_IRRADIANCE = np.array([
    0, 0, 0, 0, 0, 50,
    150, 300, 500, 700, 850, 950,
    1000, 950, 850, 700, 500, 250,
    100, 20, 0, 0, 0, 0
], dtype=float)

SYNTHETIC_SOLAR_SCENARIOS: Dict[str, Dict[str, Any]] = {
    "clear_sky": {
        "description": "Synthetic clear-sky irradiance profile (baseline SolarPVModel)",
        "attenuation_factors": np.ones(24, dtype=float),
    },
    "partly_cloudy": {
        "description": "Synthetic intermittent cloud attenuation scenario (simulated)",
        "attenuation_factors": np.array([
            1.0, 1.0, 1.0, 1.0, 1.0, 0.90,
            0.85, 0.80, 0.72, 0.65, 0.78, 0.88,
            0.60, 0.75, 0.82, 0.68, 0.55, 0.70,
            0.80, 0.90, 1.0, 1.0, 1.0, 1.0
        ], dtype=float),
    },
    "overcast": {
        "description": "Synthetic low-irradiance overcast sky scenario (simulated)",
        "attenuation_factors": np.full(24, 0.35, dtype=float),
    },
}


class BaseSolarForecaster(ABC):
    """Abstract interface allowing future meteorological/ML solar forecasters."""

    @property
    @abstractmethod
    def forecaster_name(self) -> str:
        pass

    @property
    @abstractmethod
    def is_simulated(self) -> bool:
        pass

    @abstractmethod
    def forecast(
        self,
        start_timestamp: pd.Timestamp,
        horizon_hours: int = 24,
        scenario: str = "clear_sky",
    ) -> pd.DataFrame:
        pass


class PhysicalSolarForecaster(BaseSolarForecaster):
    """
    Baseline physical SolarPVModel forecaster supporting synthetic evaluation scenarios.
    """

    def __init__(
        self,
        capacity_kw: float = 100.0,
        performance_ratio: float = 0.80,
    ):
        self.capacity_kw = float(capacity_kw)
        self.performance_ratio = float(performance_ratio)
        self.solar_model = SolarPVModel(
            capacity_kw=self.capacity_kw,
            performance_ratio=self.performance_ratio,
        )

    @property
    def forecaster_name(self) -> str:
        return "Physical SolarPVModel Baseline (Simulated Irradiance)"

    @property
    def is_simulated(self) -> bool:
        return True

    def forecast(
        self,
        start_timestamp: pd.Timestamp,
        horizon_hours: int = 24,
        scenario: str = "clear_sky",
    ) -> pd.DataFrame:
        if horizon_hours < 1:
            raise ValueError("horizon_hours must be >= 1.")
        if scenario not in SYNTHETIC_SOLAR_SCENARIOS:
            raise ValueError(
                f"Unknown solar scenario '{scenario}'. Valid scenarios: {list(SYNTHETIC_SOLAR_SCENARIOS.keys())}"
            )

        attenuation = SYNTHETIC_SOLAR_SCENARIOS[scenario]["attenuation_factors"]
        timestamps = pd.date_range(start=pd.Timestamp(start_timestamp), periods=horizon_hours, freq="h")

        irradiances: List[float] = []
        for ts in timestamps:
            h = int(ts.hour)
            irr = float(DEFAULT_CLEAR_SKY_IRRADIANCE[h] * attenuation[h])
            irradiances.append(max(0.0, irr))

        generation = self.solar_model.calculate_generation(irradiances)
        generation = np.clip(generation, 0.0, self.capacity_kw)

        return pd.DataFrame({
            "timestamp": timestamps,
            "irradiance_w_per_m2": np.round(irradiances, 2),
            "solar_generation_kw": np.round(generation, 4),
            "scenario": scenario,
            "is_simulated": True,
        })
