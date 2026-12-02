"""
Data Validation and Fault Detection for APEMA Device Telemetry.
Validates readings from Energy Meter, Solar Inverter, and Battery BMS
without silently altering invalid measurements.
"""

from datetime import datetime
import math
from typing import Any, Dict, List, Optional

from backend.devices.schemas import (
    ConnectionStatus,
    DeviceType,
    DeviceValidationIssue,
    DeviceValidationResult,
    OperationalStatus,
)


class DeviceDataValidator:
    """
    Validates device telemetry against physical operating limits, electrical
    consistency laws, and staleness thresholds.
    """

    def __init__(
        self,
        solar_capacity_kw: float = 100.0,
        battery_capacity_kwh: float = 200.0,
        max_charge_kw: float = 50.0,
        max_discharge_kw: float = 50.0,
        min_soc_percent: float = 20.0,
        max_soc_percent: float = 90.0,
        ac_voltage_min_v: float = 195.0,
        ac_voltage_max_v: float = 265.0,
        frequency_min_hz: float = 48.5,
        frequency_max_hz: float = 51.5,
        inverter_temp_warn_c: float = 70.0,
        inverter_temp_max_c: float = 85.0,
        battery_temp_warn_c: float = 45.0,
        battery_temp_max_c: float = 55.0,
        max_staleness_seconds: float = 30.0,
    ):
        self.solar_capacity_kw = solar_capacity_kw
        self.battery_capacity_kwh = battery_capacity_kwh
        self.max_charge_kw = max_charge_kw
        self.max_discharge_kw = max_discharge_kw
        self.min_soc_percent = min_soc_percent
        self.max_soc_percent = max_soc_percent
        self.ac_voltage_min_v = ac_voltage_min_v
        self.ac_voltage_max_v = ac_voltage_max_v
        self.frequency_min_hz = frequency_min_hz
        self.frequency_max_hz = frequency_max_hz
        self.inverter_temp_warn_c = inverter_temp_warn_c
        self.inverter_temp_max_c = inverter_temp_max_c
        self.battery_temp_warn_c = battery_temp_warn_c
        self.battery_temp_max_c = battery_temp_max_c
        self.max_staleness_seconds = max_staleness_seconds

    @staticmethod
    def _is_finite_number(val: Any) -> bool:
        return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))

    def _check_timestamp_staleness(
        self,
        timestamp_str: Optional[str],
        now: datetime,
        errors: List[DeviceValidationIssue],
        warnings: List[DeviceValidationIssue],
    ) -> None:
        if not timestamp_str:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="MISSING_TIMESTAMP",
                    field="timestamp",
                    message="Measurement timestamp is missing.",
                )
            )
            return

        try:
            parsed = datetime.fromisoformat(str(timestamp_str).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=now.tzinfo)
            age_seconds = (now - parsed).total_seconds()
            if age_seconds > self.max_staleness_seconds:
                errors.append(
                    DeviceValidationIssue(
                        severity="error",
                        code="STALE_TIMESTAMP",
                        field="timestamp",
                        message=f"Measurement is stale ({age_seconds:.1f}s old > {self.max_staleness_seconds:.1f}s limit).",
                    )
                )
            elif age_seconds < -10.0:
                warnings.append(
                    DeviceValidationIssue(
                        severity="warning",
                        code="FUTURE_TIMESTAMP",
                        field="timestamp",
                        message=f"Measurement timestamp is ahead of system clock by {abs(age_seconds):.1f}s.",
                    )
                )
        except ValueError:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="INVALID_TIMESTAMP",
                    field="timestamp",
                    message=f"Invalid ISO timestamp format: {timestamp_str}",
                )
            )

    def _require_finite_fields(
        self,
        measurements: Dict[str, Any],
        required_fields: List[str],
        errors: List[DeviceValidationIssue],
    ) -> bool:
        all_present = True
        for field in required_fields:
            if field not in measurements or measurements[field] is None:
                errors.append(
                    DeviceValidationIssue(
                        severity="error",
                        code="MISSING_MEASUREMENT",
                        field=field,
                        message=f"Required measurement '{field}' is missing.",
                    )
                )
                all_present = False
            elif not self._is_finite_number(measurements[field]):
                errors.append(
                    DeviceValidationIssue(
                        severity="error",
                        code="INVALID_NUMERIC_VALUE",
                        field=field,
                        message=f"Measurement '{field}' is non-finite or non-numeric ({measurements[field]}).",
                    )
                )
                all_present = False
        return all_present

    def validate_device_reading(
        self,
        device_type: DeviceType,
        measurements: Dict[str, Any],
        connection_status: ConnectionStatus = ConnectionStatus.ONLINE,
        operational_status: OperationalStatus = OperationalStatus.RUNNING,
        now: Optional[datetime] = None,
    ) -> DeviceValidationResult:
        """
        Validate a single device telemetry payload without altering its values.
        """
        ref_now = now or datetime.now().astimezone()
        errors: List[DeviceValidationIssue] = []
        warnings: List[DeviceValidationIssue] = []

        # 1. Connection & fault state checks
        if connection_status == ConnectionStatus.OFFLINE or operational_status == OperationalStatus.OFFLINE:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="DEVICE_OFFLINE",
                    field="connection_status",
                    message="Device is offline/disconnected.",
                )
            )

        if operational_status == OperationalStatus.FAULT:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="DEVICE_FAULT",
                    field="operational_status",
                    message="Device reported an operational fault state.",
                )
            )

        # 2. Timestamp presence & staleness
        self._check_timestamp_staleness(measurements.get("timestamp"), ref_now, errors, warnings)

        # 3. Device-specific physical & electrical checks
        if device_type == DeviceType.ENERGY_METER:
            self._validate_meter(measurements, errors, warnings)
        elif device_type == DeviceType.SOLAR_INVERTER:
            self._validate_solar_inverter(measurements, operational_status, errors, warnings)
        elif device_type == DeviceType.BATTERY_BMS:
            self._validate_battery_bms(measurements, errors, warnings)

        return DeviceValidationResult(
            is_valid=len(errors) == 0,
            warnings=warnings,
            errors=errors,
            checked_at=ref_now.isoformat(),
        )

    def _validate_meter(
        self,
        m: Dict[str, Any],
        errors: List[DeviceValidationIssue],
        warnings: List[DeviceValidationIssue],
    ) -> None:
        required = [
            "active_power_kw",
            "energy_consumption_kwh",
            "voltage_l1_v",
            "voltage_l2_v",
            "voltage_l3_v",
            "current_l1_a",
            "current_l2_a",
            "current_l3_a",
            "power_factor",
            "frequency_hz",
        ]
        if not self._require_finite_fields(m, required, errors):
            return

        active_kw = float(m["active_power_kw"])
        energy_kwh = float(m["energy_consumption_kwh"])
        pf = float(m["power_factor"])
        freq = float(m["frequency_hz"])

        if active_kw < 0.0:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="NEGATIVE_DEMAND_POWER",
                    field="active_power_kw",
                    message=f"Negative building demand power ({active_kw} kW) is invalid.",
                )
            )
        if energy_kwh < 0.0:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="NEGATIVE_ENERGY",
                    field="energy_consumption_kwh",
                    message=f"Negative cumulative energy ({energy_kwh} kWh) is invalid.",
                )
            )

        # Three-phase L-N voltage bounds
        v_phases = [float(m["voltage_l1_v"]), float(m["voltage_l2_v"]), float(m["voltage_l3_v"])]
        c_phases = [float(m["current_l1_a"]), float(m["current_l2_a"]), float(m["current_l3_a"])]
        for idx, (v, c) in enumerate(zip(v_phases, c_phases), start=1):
            if v < self.ac_voltage_min_v or v > self.ac_voltage_max_v:
                errors.append(
                    DeviceValidationIssue(
                        severity="error",
                        code="VOLTAGE_OUT_OF_RANGE",
                        field=f"voltage_l{idx}_v",
                        message=f"Phase L{idx} voltage {v}V outside [{self.ac_voltage_min_v}, {self.ac_voltage_max_v}]V.",
                    )
                )
            if c < 0.0:
                errors.append(
                    DeviceValidationIssue(
                        severity="error",
                        code="NEGATIVE_CURRENT",
                        field=f"current_l{idx}_a",
                        message=f"Phase L{idx} current {c}A cannot be negative.",
                    )
                )

        if not (0.0 < pf <= 1.0):
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="INVALID_POWER_FACTOR",
                    field="power_factor",
                    message=f"Power factor {pf} must be within (0, 1.0].",
                )
            )
        elif pf < 0.85:
            warnings.append(
                DeviceValidationIssue(
                    severity="warning",
                    code="LOW_POWER_FACTOR",
                    field="power_factor",
                    message=f"Low building power factor detected ({pf:.3f} < 0.85).",
                )
            )

        if freq < self.frequency_min_hz or freq > self.frequency_max_hz:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="FREQUENCY_OUT_OF_RANGE",
                    field="frequency_hz",
                    message=f"Grid frequency {freq} Hz outside [{self.frequency_min_hz}, {self.frequency_max_hz}] Hz.",
                )
            )

        # Three-phase electrical consistency: P_total_kw ≈ sum(V_ph * I_ph * PF) / 1000
        expected_kw = sum(v * i * pf for v, i in zip(v_phases, c_phases)) / 1000.0
        if active_kw >= 0 and abs(active_kw - expected_kw) > max(5.0, 0.05 * max(active_kw, 1.0)):
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="ELECTRICAL_POWER_MISMATCH",
                    field="active_power_kw",
                    message=(
                        f"Three-phase power inconsistency: active_power_kw={active_kw:.2f} kW "
                        f"differs from V*I*PF={expected_kw:.2f} kW."
                    ),
                )
            )

    def _validate_solar_inverter(
        self,
        m: Dict[str, Any],
        operational_status: OperationalStatus,
        errors: List[DeviceValidationIssue],
        warnings: List[DeviceValidationIssue],
    ) -> None:
        required = [
            "solar_generation_kw",
            "daily_generation_kwh",
            "dc_voltage_v",
            "ac_voltage_v",
            "inverter_temp_c",
            "efficiency_percent",
        ]
        if not self._require_finite_fields(m, required, errors):
            return

        gen_kw = float(m["solar_generation_kw"])
        daily_kwh = float(m["daily_generation_kwh"])
        dc_v = float(m["dc_voltage_v"])
        ac_v = float(m["ac_voltage_v"])
        temp_c = float(m["inverter_temp_c"])
        eff_pct = float(m["efficiency_percent"])

        if gen_kw < 0.0:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="NEGATIVE_SOLAR_POWER",
                    field="solar_generation_kw",
                    message=f"Negative solar generation ({gen_kw} kW) is physically invalid.",
                )
            )
        if gen_kw > self.solar_capacity_kw + 1e-3:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="SOLAR_EXCEEDS_CAPACITY",
                    field="solar_generation_kw",
                    message=f"Solar generation {gen_kw:.2f} kW exceeds installed capacity ({self.solar_capacity_kw:.1f} kW).",
                )
            )
        if daily_kwh < 0.0:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="NEGATIVE_SOLAR_ENERGY",
                    field="daily_generation_kwh",
                    message=f"Daily solar energy ({daily_kwh} kWh) cannot be negative.",
                )
            )

        # Voltage limits (when inverter is actively running and producing)
        if operational_status == OperationalStatus.RUNNING and gen_kw > 0.1:
            if not (250.0 <= dc_v <= 1000.0):
                errors.append(
                    DeviceValidationIssue(
                        severity="error",
                        code="DC_VOLTAGE_OUT_OF_RANGE",
                        field="dc_voltage_v",
                        message=f"Inverter DC bus voltage {dc_v}V outside [250, 1000]V.",
                    )
                )
        if ac_v < 0.0 or (ac_v > 0.0 and not (340.0 <= ac_v <= 460.0)):
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="AC_VOLTAGE_OUT_OF_RANGE",
                    field="ac_voltage_v",
                    message=f"Inverter 3-phase AC voltage {ac_v}V outside nominal [340, 460]V.",
                )
            )

        if temp_c < -15.0 or temp_c > self.inverter_temp_max_c:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="INVERTER_OVERTEMP",
                    field="inverter_temp_c",
                    message=f"Inverter temperature {temp_c:.1f}°C outside safe limit [-15, {self.inverter_temp_max_c}]°C.",
                )
            )
        elif temp_c >= self.inverter_temp_warn_c:
            warnings.append(
                DeviceValidationIssue(
                    severity="warning",
                    code="INVERTER_HIGH_TEMP",
                    field="inverter_temp_c",
                    message=f"Elevated inverter temperature ({temp_c:.1f}°C).",
                )
            )

        if not (0.0 <= eff_pct <= 100.0):
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="INVALID_EFFICIENCY",
                    field="efficiency_percent",
                    message=f"Inverter efficiency {eff_pct}% outside [0, 100]%.",
                )
            )

    def _validate_battery_bms(
        self,
        m: Dict[str, Any],
        errors: List[DeviceValidationIssue],
        warnings: List[DeviceValidationIssue],
    ) -> None:
        required = [
            "battery_soc_percent",
            "stored_energy_kwh",
            "voltage_v",
            "current_a",
            "charge_power_kw",
            "discharge_power_kw",
            "battery_temp_c",
            "estimated_soh_percent",
        ]
        if not self._require_finite_fields(m, required, errors):
            return

        soc = float(m["battery_soc_percent"])
        stored_kwh = float(m["stored_energy_kwh"])
        voltage_v = float(m["voltage_v"])
        charge_kw = float(m["charge_power_kw"])
        discharge_kw = float(m["discharge_power_kw"])
        temp_c = float(m["battery_temp_c"])
        soh = float(m["estimated_soh_percent"])

        if soc < self.min_soc_percent - 0.1 or soc > self.max_soc_percent + 0.1:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="SOC_OUT_OF_LIMITS",
                    field="battery_soc_percent",
                    message=f"Battery SOC {soc:.2f}% outside permitted bounds [{self.min_soc_percent}%, {self.max_soc_percent}%].",
                )
            )

        expected_energy = (soc / 100.0) * self.battery_capacity_kwh
        if abs(stored_kwh - expected_energy) > 0.5:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="SOC_ENERGY_INCONSISTENCY",
                    field="stored_energy_kwh",
                    message=f"Stored energy {stored_kwh:.2f} kWh inconsistent with SOC {soc:.2f}% ({expected_energy:.2f} kWh).",
                )
            )

        if charge_kw < 0.0 or charge_kw > self.max_charge_kw + 1e-3:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="CHARGE_POWER_OUT_OF_LIMITS",
                    field="charge_power_kw",
                    message=f"Charge power {charge_kw:.2f} kW outside [0, {self.max_charge_kw}] kW.",
                )
            )
        if discharge_kw < 0.0 or discharge_kw > self.max_discharge_kw + 1e-3:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="DISCHARGE_POWER_OUT_OF_LIMITS",
                    field="discharge_power_kw",
                    message=f"Discharge power {discharge_kw:.2f} kW outside [0, {self.max_discharge_kw}] kW.",
                )
            )
        if charge_kw > 0.05 and discharge_kw > 0.05:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="SIMULTANEOUS_CHARGE_DISCHARGE",
                    field="charge_power_kw",
                    message=f"Simultaneous charge ({charge_kw:.2f} kW) and discharge ({discharge_kw:.2f} kW) detected.",
                )
            )

        if not (320.0 <= voltage_v <= 480.0):
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="BMS_VOLTAGE_OUT_OF_RANGE",
                    field="voltage_v",
                    message=f"Battery pack voltage {voltage_v:.1f}V outside nominal [320, 480]V.",
                )
            )

        if temp_c < 0.0 or temp_c > self.battery_temp_max_c:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="BATTERY_OVERTEMP",
                    field="battery_temp_c",
                    message=f"Battery temperature {temp_c:.1f}°C outside safe [0, {self.battery_temp_max_c}]°C.",
                )
            )
        elif temp_c >= self.battery_temp_warn_c:
            warnings.append(
                DeviceValidationIssue(
                    severity="warning",
                    code="BATTERY_HIGH_TEMP",
                    field="battery_temp_c",
                    message=f"Elevated battery temperature ({temp_c:.1f}°C).",
                )
            )

        if not (0.0 <= soh <= 100.0):
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="INVALID_SOH_ESTIMATE",
                    field="estimated_soh_percent",
                    message=f"Estimated SOH {soh}% outside [0, 100]%.",
                )
            )

        if m.get("fault_status") is True:
            errors.append(
                DeviceValidationIssue(
                    severity="error",
                    code="BMS_FAULT_ACTIVE",
                    field="fault_status",
                    message=f"BMS fault flag active: {m.get('fault_codes', [])}",
                )
            )

    def validate_system_energy_balance(
        self,
        demand_kw: float,
        solar_kw: float,
        battery_charge_kw: float,
        battery_discharge_kw: float,
        grid_import_kw: float,
        solar_curtailment_kw: float = 0.0,
        tolerance_kw: float = 0.1,
    ) -> List[DeviceValidationIssue]:
        """Verify AC bus power conservation across virtual devices."""
        issues: List[DeviceValidationIssue] = []
        if grid_import_kw < -1e-6:
            issues.append(
                DeviceValidationIssue(
                    severity="error",
                    code="NEGATIVE_GRID_IMPORT",
                    field="grid_import_kw",
                    message=f"Negative grid import ({grid_import_kw:.2f} kW) violates no-export policy.",
                )
            )
        lhs = grid_import_kw + solar_kw + battery_discharge_kw
        rhs = demand_kw + battery_charge_kw + solar_curtailment_kw
        if abs(lhs - rhs) > tolerance_kw:
            issues.append(
                DeviceValidationIssue(
                    severity="error",
                    code="SYSTEM_ENERGY_BALANCE_MISMATCH",
                    field="energy_balance",
                    message=f"AC bus energy balance mismatch: supply={lhs:.2f} kW vs load={rhs:.2f} kW.",
                )
            )
        return issues
