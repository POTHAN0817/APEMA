# APEMA
### Adaptive Price-Aware Energy Management Algorithm

**Dynamic Price-Aware Solar, Battery & Grid Energy Management with Battery Life Optimization**

APEMA is an end-to-end commercial building energy management system integrating machine-learning demand forecasting, physics-based solar PV modeling, time-of-use (TOU) electricity tariffs, Mixed-Integer Linear Programming (MILP) optimization, closed-loop Model Predictive Control (MPC), live WebSocket telemetry, a hardware-independent Digital Twin, and an interactive React + TypeScript dashboard.

**Project Status:** Complete through **Phase 12** (Phases 1–12 verified with **72 automated Pytest checks passing** and a verified Vite + TypeScript production bundle).

---

## 1. Project Objectives

- Minimize building electricity purchasing costs under time-of-use tariffs.
- Maximize on-site solar PV self-consumption and utilization.
- Account for battery degradation and reduce unnecessary cycling.
- Maintain Battery State of Charge (SOC) and converter power limits strictly within safe operational bounds.
- Coordinate closed-loop hourly dispatch via Rolling-Horizon Model Predictive Control (MPC).
- Benchmark AI demand forecasting models (`Random Forest`, `XGBoost`, `Naive Persistence`) without data leakage and quantify forecast uncertainty.
- Provide hardware-independent Digital Twin monitoring prepared for future field protocol integration.

---

## 2. APEMA Operating Modes

The MILP optimizer supports five configurable operating modes:

| Mode | Identifier | Primary Objective |
|---|---|---|
| Cost Saving | `cost_saving` | Minimize grid electricity cost while honoring SOC and converter limits |
| Battery Life | `battery_life` | Penalize battery throughput heavily to minimize cycling and degradation |
| Solar Priority | `solar_priority` | Prioritize absorbing and utilizing local solar generation |
| Backup Priority | `backup_priority` | Preserve higher minimum battery SOC reserve for outage resilience |
| Balanced | `balanced` | Jointly balance electricity cost, solar utilization, and battery longevity |

---

## 3. System Architecture

The closed-loop APEMA workflow operates across seven stages:

1. **Data Acquisition / Digital Twin:** Historical BDG2 load records, simulated live telemetry (`backend/monitoring/`), or virtual meters/inverters/BMS (`backend/devices/`).
2. **Causal Demand & Solar Forecasting:** Leakage-free `Random Forest` and `XGBoost` recursive demand models with validation-calibrated empirical uncertainty intervals, paired with simulated solar scenarios.
3. **Tariff & Battery Modeling:** Illustrative hourly TOU tariff schedules paired with explicit charging/discharging efficiencies and throughput-based battery degradation proxies.
4. **MILP Optimization (`APEMAOptimizer`):** 24-hour SciPy HiGHS MILP solver enforcing power balance, mutual exclusion of simultaneous charge/discharge, power bounds, and SOC limits.
5. **Rolling-Horizon MPC (`RollingHorizonController`):** Re-solves hourly over a shifting 24-hour window, executing only the first-hour control decision and feeding back realized battery state and past demand.
6. **Analytics & Cost/SOH Projections:** Evaluates strategy trade-offs, 24-hour predicted expenditure bands, and multi-horizon (1-day / 30-day / 365-day) proxy battery degradation metrics.
7. **API & Interactive Dashboard:** FastAPI REST + WebSocket backend consumed by a multi-view React, TypeScript, Tailwind CSS, and Plotly.js web application.

---

## 4. Technology Stack

| Component | Technology |
|---|---|
| Development Environment | Google Antigravity, Windows |
| Programming Language | Python 3.12 |
| Numerical & Data Processing | NumPy, Pandas |
| Machine Learning Forecasting | Scikit-learn (Random Forest), XGBoost |
| Mathematical Optimization | SciPy MILP (`scipy.optimize.milp` / HiGHS solver) |
| Battery & Degradation Modeling | Custom Python physics & mathematical proxy models |
| Backend & Streaming API | FastAPI, Uvicorn, WebSockets, Pydantic |
| Frontend Framework | React, TypeScript, Vite |
| Visualization & Styling | Plotly.js, Tailwind CSS |
| Data Storage & Serialization | CSV, JSON, Joblib/Pickle |
| Testing & Verification | Pytest (`tests/`), ESLint, TypeScript (`tsc`) |

---

## 5. Project Structure

```text
APEMA project/
│
├── backend/
│   ├── __init__.py
│   ├── main.py                         # FastAPI application, REST & WebSocket endpoints
│   ├── forecasting_service.py          # Cached Phase 12 demand, uncertainty, solar, cost & SOH service
│   ├── monitoring/                     # Phase 9 live telemetry acquisition & WebSocket service
│   │   ├── data_source.py
│   │   ├── monitoring_service.py
│   │   ├── schemas.py
│   │   └── simulated_data_source.py
│   └── devices/                        # Phase 11 Digital Twin device abstraction & validation
│       ├── base_device.py
│       ├── device_manager.py
│       ├── device_registry.py
│       ├── digital_twin_data_source.py
│       ├── protocols.py
│       ├── schemas.py
│       ├── validation.py
│       ├── virtual_battery_bms.py
│       ├── virtual_energy_meter.py
│       └── virtual_solar_inverter.py
│
├── battery/                            # Battery physics & mathematical throughput degradation proxy
│   ├── battery_model.py
│   ├── battery_system.py
│   └── degradation_model.py
│
├── data/
│   ├── analysis/                       # Data quality, sizing, and exploratory visualizations
│   ├── preprocessing/                  # Commercial demand preparation scripts
│   └── processed/                      # Processed demand, solar, tariff & optimizer CSVs
│
├── evaluation/
│   ├── performance_analysis.py
│   └── predictive_analytics.py         # 24h cost predictions & multi-horizon battery projections
│
├── forecasting/
│   ├── models/                         # Saved RF (legacy & causal), XGBoost & metadata JSON
│   ├── demand_forecast.py              # Legacy Phase 3 Random Forest forecaster
│   ├── predict_demand.py
│   ├── feature_engineering.py          # Strictly causal lags, rolling stats & chronological split
│   ├── uncertainty.py                  # Validation-residual empirical prediction intervals
│   ├── model_evaluation.py             # MAE, RMSE, safe MAPE, sMAPE, R² & plots
│   └── advanced_demand_forecasting.py  # Phase 12 training, selection & evaluation pipeline
│
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── config.ts                   # Centralized VITE_API_URL configuration
│   │   ├── EnergyScheduling.tsx        # Static 24h optimization view
│   │   ├── RollingHorizonMPC.tsx       # Phase 8 MPC view with RF/XGBoost model selector
│   │   ├── EnergyCharts.tsx, BatterySOC.tsx, SolarIndicator.tsx, GridMonitoring.tsx
│   │   ├── BatteryAnalysis.tsx, SolarAnalysis.tsx, GridDependencyAnalysis.tsx, ElectricityCostAnalysis.tsx
│   │   ├── hooks/                      # useEnergyMonitoring.ts, useDigitalTwin.ts
│   │   └── components/
│   │       ├── monitoring/             # Phase 9 live telemetry components
│   │       ├── devices/                # Phase 11 Digital Twin dashboard
│   │       └── analytics/              # Phase 12 PredictiveAnalytics.tsx
│   ├── .env.example
│   ├── package.json
│   └── vite.config.ts
│
├── optimization/                       # HiGHS MILP optimizer, modes, baselines & validators
│   ├── apema_optimizer.py
│   ├── apema_modes.py
│   ├── baseline_strategies.py
│   └── ...
│
├── results/                            # CSV outputs & PNG evaluation figures (results/plots/)
│
├── simulation/
│   ├── prepare_energy_data.py
│   ├── rolling_horizon_controller.py   # Phase 8/12 closed-loop MPC controller
│   ├── compare_mpc_vs_static.py
│   └── compare_forecast_mpc.py         # RF vs. XGBoost MPC benchmark
│
├── solar/
│   ├── solar_model.py                  # Physics-based 100 kW PV model (PR = 0.80)
│   ├── solar_forecast.py
│   └── solar_forecaster.py             # Base & synthetic sky-scenario forecaster interface
│
├── tariff/
│   ├── tariff_model.py                 # Illustrative TOU tariff schedule
│   └── tariff_analysis.py
│
├── tests/                              # 72 automated pytest checks across Phases 1–12
│   ├── test_advanced_forecasting.py
│   ├── test_api.py
│   ├── test_api_integration.py
│   ├── test_battery_and_degradation.py
│   ├── test_digital_twin.py
│   ├── test_energy_validation.py
│   ├── test_monitoring.py
│   ├── test_optimizer.py
│   └── test_rolling_horizon.py
│
├── .env.example
├── main.py
├── README.md
├── requirements.txt
└── SETUP_COMMANDS.txt
```

---

## 6. Dataset

The project uses the **Building Data Genome Project 2 (BDG2)** commercial building electricity consumption dataset:

- **Building:** `Hog_office_Byron` (Office, `Hog` location group)
- **Floor area:** 80,038.2 m²
- **Granularity & Span:** 17,423 hourly observations (`2016-01-01 00:00:00` to `2017-12-31 23:00:00`) in `data/processed/commercial_demand.csv`
- **Source:** https://github.com/buds-lab/building-data-genome-project-2

Raw upstream BDG2 archive files are excluded from version control; processed project datasets and benchmark results are included.

---

## 7. Simulation Configuration

Default hardware and optimization parameters used across APEMA:

| Parameter | Value |
|---|---:|
| Solar PV capacity | 100 kW (Performance Ratio: 0.80) |
| Battery capacity | 200 kWh |
| Maximum charging power | 50 kW |
| Maximum discharging power | 50 kW |
| Minimum SOC | 20% (40 kWh) |
| Maximum SOC | 90% (180 kWh) |
| Initial SOC | 50% (100 kWh) |
| Charging efficiency | 95% |
| Discharging efficiency | 95% |
| Optimization horizon | 24 hours |
| Time step | 1 hour |

---

## 8. Installation, Execution & Testing

### Prerequisites
- Python 3.12+
- Node.js & npm
- Git

### 1. Environment Setup (Windows PowerShell)

```powershell
git clone https://github.com/POTHAN0817/APEMA.git
cd APEMA
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Optional environment templates are provided in `.env.example` (backend/CORS) and `frontend/.env.example` (`VITE_API_URL`, defaulting to `http://127.0.0.1:8000`).

### 2. Run the FastAPI Backend

```powershell
.\.venv\Scripts\uvicorn.exe backend.main:app --reload --port 8000
```

- API root: `http://127.0.0.1:8000`
- Swagger UI: `http://127.0.0.1:8000/docs`

### 3. Run the React + TypeScript Frontend

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the local Vite URL shown in the terminal (default `http://localhost:5173`).

To verify linting and the production bundle:

```powershell
cd frontend
npm run lint
npm run build
```

### 4. Run Forecasting Benchmarks & Automated Tests

```powershell
# Re-run Phase 12 chronological model training, uncertainty calibration & plots
.\.venv\Scripts\python.exe forecasting\advanced_demand_forecasting.py

# Re-run 24h RF vs. XGBoost Rolling-Horizon MPC benchmark across all 5 modes
.\.venv\Scripts\python.exe simulation\compare_forecast_mpc.py

# Run complete Phases 1–12 automated verification suite
.\.venv\Scripts\pytest.exe tests/ -v
```

Latest verified suite run: **`72 passed in 95.54s (0:01:35)`** (`0` failures, `0` skipped).

---

## 9. Dashboard Views & Capabilities

The React + TypeScript dashboard (`frontend/src/App.tsx`) provides:

- **Static Optimization & Mode Analysis:** Run 24-hour MILP optimizations across all 5 modes, inspect SOC trajectories, solar utilization, grid imports, electricity cost comparisons, and download/view CSV schedules.
- **Rolling-Horizon MPC (`RollingHorizonMPC.tsx`):** Closed-loop 24-hour MPC simulation with mode selection, initial SOC configuration, and selectable **Random Forest** vs. **XGBoost** forecast backend.
- **Live Energy Monitoring (`LiveMonitoring.tsx`):** WebSocket-driven real-time dashboard (`~2s` updates) with 6 KPI cards, live Plotly power-flow charts, SOC gauge, stream pause/resume, and stale-connection guards.
- **Digital Twin / Virtual Devices (`DigitalTwinDashboard.tsx`):** Live inspection of Virtual Energy Meter (3-phase L1/L2/L3 voltages, currents, PF, 50 Hz), Virtual Solar Inverter, Virtual Battery BMS, fault/offline states, and prominent `SIMULATED DATA` disclosures.
- **Advanced Predictive Analytics (`PredictiveAnalytics.tsx`):** Model leaderboard (`Persistence`, `Random Forest`, `XGBoost`), recursive demand forecast with `80%`/`95%` prediction bands, synthetic solar scenario selector, 24h cost prediction + predicted-vs-actual checks, and 1-day / 30-day / 365-day proxy battery SOH projections.

---

## 10. FastAPI Endpoints Overview

| Area | Endpoints |
|---|---|
| Core & Static Optimization | `GET /`, `GET /modes`, `POST /optimize`, `GET /results/comparison`, `GET /results/{mode}` |
| Rolling-Horizon MPC | `POST /rolling-optimize` (supports `forecast_model`), `GET /results/rolling/{mode}` |
| Real-Time Monitoring | `GET /monitoring/status`, `GET /monitoring/latest`, `GET /monitoring/history`, `WS /ws/monitoring` |
| Digital Twin Virtual Devices | `GET /devices`, `GET /devices/status`, `GET /devices/system-snapshot`, `GET /devices/optimizer-context`, `GET /devices/{device_id}`, `GET /devices/{device_id}/latest`, `GET /devices/{device_id}/history` |
| Predictive AI & Analytics | `GET /forecast/models`, `GET /forecast/demand`, `GET /forecast/uncertainty`, `GET /forecast/evaluation`, `GET /forecast/solar`, `GET /forecast/cost`, `GET /analytics/battery-predictive` |

---

## 11. Completed Development Roadmap (Phases 1–12)

- [x] **Phases 1–3:** BDG2 commercial building preprocessing, causal/baseline demand forecasting, and physics-based solar PV modeling
- [x] **Phases 4–5:** Battery state & efficiency modeling, mathematical throughput degradation proxy, and hourly TOU tariff modeling
- [x] **Phases 6–7:** HiGHS MILP optimizer (`APEMAOptimizer`), five operating modes, baseline strategy comparison, FastAPI API, and React + Plotly dashboard
- [x] **Phase 8:** Rolling-Horizon Model Predictive Control (`RollingHorizonController`) and static-vs-MPC benchmarking
- [x] **Phase 9:** Modular Real-Time Energy Monitoring and WebSocket live dashboard (`backend/monitoring/`)
- [x] **Phase 10:** End-to-end reliability hardening, FastAPI route precedence fix, MPC model caching, and `VITE_API_URL` config
- [x] **Phase 11:** Hardware-independent Digital Twin (`VirtualEnergyMeter`, `VirtualSolarInverter`, `VirtualBatteryBMS`), `DeviceDataValidator`, and Modbus/MQTT protocol stubs
- [x] **Phase 12:** Causal XGBoost vs. Random Forest vs. Persistence benchmarking, empirical uncertainty intervals, simulated solar forecaster, 24h cost prediction, proxy battery projections, MPC integration, and `PredictiveAnalytics` UI

---

## 12. Phase 12 Forecasting & MPC Benchmark Highlights

Chronological evaluation on `data/processed/commercial_demand.csv` (`17,255` post-lag rows: `12,078` Train / `2,588` Validation / `2,589` Held-Out Test, zero random shuffling and zero fabricated weather inputs):

| Model | Split | MAE (kW) | RMSE (kW) | MAPE (%) | sMAPE (%) | $R^2$ |
|---|---|---:|---:|---:|---:|---:|
| Naive Persistence (t-1h) | Validation | 31.7890 | 47.2959 | 3.1236% | 3.1374% | 0.9347 |
| Random Forest (Causal Features) | Validation | 9.8571 | 15.9610 | 0.9879% | 0.9902% | 0.9926 |
| **XGBoost Regressor (Selected)** | **Validation** | **9.5436** | **14.6940** | **0.9463%** | **0.9476%** | **0.9937** |
| Naive Persistence (t-1h) | Test | 30.1276 | 48.6578 | 3.0786% | 3.0879% | 0.9219 |
| Random Forest (Causal Features) | Test | 8.5835 | 18.9727 | 0.9142% | 0.9180% | 0.9881 |
| XGBoost Regressor | Test | 9.4616 | 19.5592 | 1.0262% | 1.0240% | 0.9874 |

- **Empirical Prediction Intervals (Held-Out Test, `n = 2,589`):** `80%` interval achieved **77.56%** coverage (mean width `27.93 kW`); `95%` interval achieved **92.00%** coverage (mean width `51.25 kW`).
- **24h Closed-Loop MPC Comparison (`2017-09-01`, all 5 modes):** Realized grid cost (`₹131,162.54`–`₹131,618.54`), throughput (`210.21`–`267.21 kWh`), and final SOC (`43.75%`–`73.75%`) match identically between `random_forest` and `xgboost`, while **XGBoost reduces MPC runtime by ~2x** (`10.47s–15.02s` vs. `16.19s–32.51s`).

---

## 13. Important Engineering Limitations & Disclosures

- **Simulated Solar Data:** Commercial building records contain no irradiance measurements; solar generation and scenario forecasts (`is_simulated=True`) are synthetic model outputs.
- **Illustrative TOU Tariffs:** INR tariffs (`₹4.0–₹8.0/kWh`) are illustrative schedules, not official utility billing tariffs.
- **Mathematical Proxy Battery SOH:** Battery degradation percentage, Equivalent Full Cycles (EFC), and replacement cost shares are mathematical throughput proxies rather than electrochemical cell SOH telemetry.
- **Empirical Prediction Intervals:** Uncertainty bands reflect historical validation residual quantiles rather than distribution-free coverage guarantees under sudden load regime shifts.
- **Hardware Independence:** Digital Twin virtual devices and Modbus/MQTT stubs simulate equipment behavior without live physical meters, inverters, or BESS controllers attached.

---

**Project:** APEMA – Adaptive Price-Aware Energy Management Algorithm
**Scope:** Commercial Building Energy Management, AI Forecasting, MILP & MPC Dispatch, Live Telemetry, and Digital Twin Simulation
