import React, { useState, useEffect, useCallback } from 'react'
import Plot from 'react-plotly.js'
import { API_URL } from '../../config'

interface Props {
  apiUrl?: string
}

interface ModelMetricRow {
  model: string
  display_name: string
  split: string
  mae: number
  rmse: number
  mape_percent: number
  smape_percent: number
  r2: number
  train_seconds: number
}

interface MPCCompRow {
  forecast_model: string
  mode: string
  grid_cost_inr: number
  battery_throughput_kwh: number
  degradation_cost_inr: number
  final_soc_percent: number
  solar_utilization_percent: number
  step1_forecast_mae_kw: number
  runtime_seconds: number
}

interface TestPredRow {
  timestamp: string
  hour: number
  actual_kw: number
  persistence_kw: number
  random_forest_kw: number
  xgboost_kw: number
  selected_point_kw: number
  lower_80_kw: number
  upper_80_kw: number
  lower_95_kw: number
  upper_95_kw: number
  residual_kw: number
}

interface UncertaintyEval {
  nominal_80_coverage_percent: number
  empirical_80_coverage_percent: number
  mean_80_interval_width_kw: number
  nominal_95_coverage_percent: number
  empirical_95_coverage_percent: number
  mean_95_interval_width_kw: number
  test_samples: number
  note: string
}

interface SolarForecastResponse {
  forecaster: string
  scenario: string
  scenario_description: string
  available_scenarios: string[]
  installed_capacity_kw: number
  total_daily_solar_kwh: number
  peak_solar_kw: number
  is_simulated: boolean
  disclaimer: string
  forecast: Array<{
    timestamp: string
    irradiance_w_per_m2: number
    solar_generation_kw: number
    scenario: string
  }>
}

interface CostForecastResponse {
  mode: string
  forecast_model: string
  solar_scenario: string
  start_timestamp: string
  projected_24h_grid_cost_inr: number
  projected_cost_lower_80_inr: number
  projected_cost_upper_80_inr: number
  projected_demand_kwh: number
  projected_peak_demand_kw: number
  expected_grid_import_kwh: number
  solar_contribution_kwh: number
  solar_utilization_percent: number
  battery_contribution_kwh: number
  actual_outcome_comparison: {
    actual_grid_cost_inr: number
    actual_demand_kwh: number
    actual_peak_demand_kw: number
    actual_grid_import_kwh: number
    cost_forecast_error_inr: number
    cost_forecast_error_percent: number
  } | null
  disclosures: { tariff: string; solar: string }
}

interface BatteryPredictiveResponse {
  mode: string
  source_schedule: string
  battery_capacity_kwh: number
  assumed_cycle_life: number
  illustrative_replacement_cost_inr: number
  degradation_cost_per_kwh_inr: number
  daily_charge_kwh: number
  daily_discharge_kwh: number
  daily_throughput_kwh: number
  daily_efc: number
  daily_degradation_percent: number
  battery_utilization_percent: number
  daily_replacement_cost_share_inr: number
  projections: Array<{
    horizon: string
    days: number
    projected_throughput_kwh: number
    projected_efc: number
    projected_degradation_percent: number
    projected_estimated_soh_percent: number
    estimated_replacement_cost_inr: number
  }>
  mode_comparison: Array<{
    mode: string
    daily_throughput_kwh: number
    daily_efc: number
    annual_degradation_percent: number
    annual_replacement_cost_inr: number
  }>
  is_proxy_estimate: boolean
  disclaimer: string
}

export const PredictiveAnalytics: React.FC<Props> = ({ apiUrl = API_URL }) => {
  const [selectedMode, setSelectedMode] = useState('balanced')
  const [selectedModel, setSelectedModel] = useState('xgboost')
  const [solarScenario, setSolarScenario] = useState('clear_sky')

  const [selectedWinner, setSelectedWinner] = useState('xgboost')
  const [metrics, setMetrics] = useState<ModelMetricRow[]>([])
  const [mpcComparison, setMpcComparison] = useState<MPCCompRow[]>([])
  const [testPreds, setTestPreds] = useState<TestPredRow[]>([])
  const [uncertaintyEval, setUncertaintyEval] = useState<UncertaintyEval | null>(null)
  const [solarData, setSolarData] = useState<SolarForecastResponse | null>(null)
  const [costData, setCostData] = useState<CostForecastResponse | null>(null)
  const [batteryData, setBatteryData] = useState<BatteryPredictiveResponse | null>(null)

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const fetchAnalyticsBundle = useCallback(
    async (mode: string, model: string, scenario: string) => {
      try {
        const [modelsRes, evalRes, uncRes, solarRes, costRes, battRes] = await Promise.all([
          fetch(`${apiUrl}/forecast/models`),
          fetch(`${apiUrl}/forecast/evaluation?sample_limit=120`),
          fetch(`${apiUrl}/forecast/uncertainty?sample_limit=120`),
          fetch(`${apiUrl}/forecast/solar?scenario=${scenario}&horizon=24`),
          fetch(`${apiUrl}/forecast/cost?mode=${mode}&model=${model}&solar_scenario=${scenario}`),
          fetch(`${apiUrl}/analytics/battery-predictive?mode=${mode}`),
        ])

        if (modelsRes.ok) {
          const mJson = await modelsRes.json()
          setSelectedWinner(mJson.selected_model || 'xgboost')
          setMetrics(mJson.metrics || [])
          setMpcComparison(mJson.mpc_comparison || [])
        }
        if (evalRes.ok) {
          const eJson = await evalRes.json()
          setTestPreds(eJson.test_predictions_sample || [])
        }
        if (uncRes.ok) {
          const uJson = await uncRes.json()
          setUncertaintyEval(uJson.evaluation || null)
        }
        if (solarRes.ok) {
          setSolarData(await solarRes.json())
        }
        if (costRes.ok) {
          setCostData(await costRes.json())
        }
        if (battRes.ok) {
          setBatteryData(await battRes.json())
        }

        if (!modelsRes.ok && !evalRes.ok) {
          setError('Predictive forecasting endpoints unavailable. Start FastAPI backend.')
        } else {
          setError(null)
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unable to reach forecasting API')
      }
    },
    [apiUrl]
  )

  useEffect(() => {
    let active = true
    const timer = setTimeout(() => {
      if (active) {
        void fetchAnalyticsBundle(selectedMode, selectedModel, solarScenario)
      }
    }, 0)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [fetchAnalyticsBundle, selectedMode, selectedModel, solarScenario])

  const handleRefresh = async () => {
    setLoading(true)
    await fetchAnalyticsBundle(selectedMode, selectedModel, solarScenario)
    setLoading(false)
  }

  const testTimestamps = testPreds.map((r) => r.timestamp.slice(5, 16))
  const solarTimestamps = solarData?.forecast.map((r) => r.timestamp.slice(11, 16)) ?? []

  return (
    <section id="predictive-analytics" className="mb-12 space-y-8">
      {/* Header & Controls */}
      <div className="flex flex-col justify-between gap-4 border-b border-slate-800 pb-5 md:flex-row md:items-center">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-2xl font-bold text-white">
              Phase 12: Advanced Predictive Analytics
            </h2>
            <span className="rounded-full border border-indigo-500/40 bg-indigo-500/15 px-3 py-1 text-xs font-semibold text-indigo-300">
              XGBoost · RF · Uncertainty · Cost
            </span>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            Causal demand forecasting, validation-calibrated prediction intervals, simulated solar scenarios, cost forecasting, and battery degradation projections.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <select
            value={selectedModel}
            onChange={(e) => setSelectedModel(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-100"
          >
            <option value="xgboost">Model: XGBoost Regressor</option>
            <option value="random_forest">Model: Random Forest</option>
          </select>

          <select
            value={selectedMode}
            onChange={(e) => setSelectedMode(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-100"
          >
            <option value="balanced">Mode: Balanced</option>
            <option value="cost_saving">Mode: Cost Saving</option>
            <option value="battery_life">Mode: Battery Life</option>
            <option value="solar_priority">Mode: Solar Priority</option>
            <option value="backup_priority">Mode: Backup Priority</option>
          </select>

          <select
            value={solarScenario}
            onChange={(e) => setSolarScenario(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-100"
          >
            <option value="clear_sky">Solar: Clear Sky (Sim)</option>
            <option value="partly_cloudy">Solar: Partly Cloudy (Sim)</option>
            <option value="overcast">Solar: Overcast (Sim)</option>
          </select>

          <button
            onClick={handleRefresh}
            disabled={loading}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-50"
          >
            {loading ? 'Updating...' : 'Refresh Analytics'}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* A. DEMAND FORECASTING & B. FORECAST UNCERTAINTY */}
      {testPreds.length > 0 && (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
          {/* A. Actual vs Predicted Demand (RF vs XGBoost) */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-5">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-white">
                  A. Demand Forecasting: Actual vs. RF vs. XGBoost
                </h3>
                <p className="text-xs text-slate-400">
                  Held-out BDG2 test split (causal lag &amp; rolling features, zero leakage)
                </p>
              </div>
              <span className="rounded bg-sky-500/15 px-2 py-0.5 text-[11px] font-semibold text-sky-300">
                120h Test Sample
              </span>
            </div>

            <Plot
              data={[
                {
                  x: testTimestamps,
                  y: testPreds.map((r) => r.actual_kw),
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Actual Demand',
                  line: { color: '#f8fafc', width: 2.5 },
                },
                {
                  x: testTimestamps,
                  y: testPreds.map((r) => r.xgboost_kw),
                  type: 'scatter',
                  mode: 'lines',
                  name: 'XGBoost',
                  line: { color: '#38bdf8', width: 2 },
                },
                {
                  x: testTimestamps,
                  y: testPreds.map((r) => r.random_forest_kw),
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Random Forest',
                  line: { color: '#10b981', width: 1.8, dash: 'dot' },
                },
              ]}
              layout={{
                autosize: true,
                height: 330,
                paper_bgcolor: '#0f172a',
                plot_bgcolor: '#1e293b',
                font: { color: '#94a3b8' },
                margin: { l: 55, r: 20, t: 20, b: 50 },
                xaxis: { gridcolor: '#334155' },
                yaxis: { title: { text: 'Demand (kW)' }, gridcolor: '#334155' },
                legend: { orientation: 'h', y: 1.15 },
              }}
              config={{ responsive: true, displayModeBar: false }}
              style={{ width: '100%' }}
            />
          </div>

          {/* B. Forecast Uncertainty (Prediction Intervals) */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-base font-bold text-white">
                  B. Forecast Uncertainty &amp; Prediction Intervals
                </h3>
                <p className="text-xs text-slate-400">
                  Empirical validation-residual intervals (not guaranteed confidence bounds)
                </p>
              </div>
              {uncertaintyEval && (
                <span className="rounded bg-indigo-500/15 px-2 py-0.5 text-[11px] font-semibold text-indigo-300">
                  80% Cov: {uncertaintyEval.empirical_80_coverage_percent}% · 95% Cov: {uncertaintyEval.empirical_95_coverage_percent}%
                </span>
              )}
            </div>

            <Plot
              data={[
                {
                  x: [...testTimestamps, ...[...testTimestamps].reverse()],
                  y: [
                    ...testPreds.map((r) => r.upper_95_kw),
                    ...[...testPreds].reverse().map((r) => r.lower_95_kw),
                  ],
                  fill: 'toself',
                  fillcolor: 'rgba(56, 189, 248, 0.14)',
                  line: { color: 'transparent' },
                  name: '95% Empirical Interval',
                  type: 'scatter',
                },
                {
                  x: [...testTimestamps, ...[...testTimestamps].reverse()],
                  y: [
                    ...testPreds.map((r) => r.upper_80_kw),
                    ...[...testPreds].reverse().map((r) => r.lower_80_kw),
                  ],
                  fill: 'toself',
                  fillcolor: 'rgba(56, 189, 248, 0.28)',
                  line: { color: 'transparent' },
                  name: '80% Empirical Interval',
                  type: 'scatter',
                },
                {
                  x: testTimestamps,
                  y: testPreds.map((r) => r.actual_kw),
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Actual',
                  line: { color: '#f8fafc', width: 2 },
                },
                {
                  x: testTimestamps,
                  y: testPreds.map((r) => r.selected_point_kw),
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Point Forecast',
                  line: { color: '#38bdf8', width: 1.8, dash: 'dash' },
                },
              ]}
              layout={{
                autosize: true,
                height: 330,
                paper_bgcolor: '#0f172a',
                plot_bgcolor: '#1e293b',
                font: { color: '#94a3b8' },
                margin: { l: 55, r: 20, t: 20, b: 50 },
                xaxis: { gridcolor: '#334155' },
                yaxis: { title: { text: 'Demand (kW)' }, gridcolor: '#334155' },
                legend: { orientation: 'h', y: 1.15 },
              }}
              config={{ responsive: true, displayModeBar: false }}
              style={{ width: '100%' }}
            />
          </div>
        </div>
      )}

      {/* C. SOLAR FORECASTING & D. ENERGY COST PREDICTION */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {/* C. Solar Forecasting */}
        {solarData && (
          <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-base font-bold text-white">
                  C. Solar Generation Forecast ({solarData.scenario.replace(/_/g, ' ')})
                </h3>
                <p className="text-xs text-slate-400">{solarData.scenario_description}</p>
              </div>
              <span className="rounded border border-amber-400/40 bg-amber-500/20 px-2 py-0.5 text-[11px] font-bold text-amber-300">
                SIMULATED SOLAR DATA
              </span>
            </div>

            <div className="mb-4 grid grid-cols-2 gap-3">
              <div className="rounded-lg bg-slate-950/50 p-3">
                <p className="text-[11px] text-slate-400">Daily Solar Energy (Sim)</p>
                <p className="mt-1 text-xl font-bold text-amber-300">
                  {solarData.total_daily_solar_kwh.toFixed(1)} kWh
                </p>
              </div>
              <div className="rounded-lg bg-slate-950/50 p-3">
                <p className="text-[11px] text-slate-400">Peak Generation (100 kW Cap)</p>
                <p className="mt-1 text-xl font-bold text-yellow-300">
                  {solarData.peak_solar_kw.toFixed(1)} kW
                </p>
              </div>
            </div>

            <Plot
              data={[
                {
                  x: solarTimestamps,
                  y: solarData.forecast.map((r) => r.solar_generation_kw),
                  type: 'scatter',
                  mode: 'lines+markers',
                  fill: 'tozeroy',
                  fillcolor: 'rgba(251, 191, 36, 0.18)',
                  line: { color: '#fbbf24', width: 2.5 },
                  name: 'Simulated Solar (kW)',
                },
              ]}
              layout={{
                autosize: true,
                height: 240,
                paper_bgcolor: '#0f172a',
                plot_bgcolor: '#1e293b',
                font: { color: '#94a3b8' },
                margin: { l: 55, r: 20, t: 15, b: 40 },
                xaxis: { gridcolor: '#334155' },
                yaxis: { title: { text: 'Power (kW)' }, range: [0, 105], gridcolor: '#334155' },
              }}
              config={{ responsive: true, displayModeBar: false }}
              style={{ width: '100%' }}
            />
            <p className="mt-2 text-[11px] text-amber-200/70">{solarData.disclaimer}</p>
          </div>
        )}

        {/* D. Energy Cost Prediction */}
        {costData && (
          <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/90 p-5">
            <div>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-base font-bold text-white">
                    D. 24-Hour Energy Cost Prediction
                  </h3>
                  <p className="text-xs text-slate-400">
                    Forecasted expenditure ({costData.forecast_model.toUpperCase()}, {costData.mode})
                  </p>
                </div>
                <span className="rounded bg-teal-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-teal-300">
                  ILLUSTRATIVE TOU TARIFF
                </span>
              </div>

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                <div className="rounded-lg bg-slate-950/50 p-3">
                  <p className="text-[11px] text-slate-400">Projected Grid Cost</p>
                  <p className="mt-1 text-xl font-bold text-green-400">
                    ₹{costData.projected_24h_grid_cost_inr.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                  </p>
                  <p className="text-[10px] text-slate-500">
                    80% Range: ₹{costData.projected_cost_lower_80_inr.toFixed(0)}–₹{costData.projected_cost_upper_80_inr.toFixed(0)}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/50 p-3">
                  <p className="text-[11px] text-slate-400">Expected Grid Import</p>
                  <p className="mt-1 text-xl font-bold text-cyan-300">
                    {costData.expected_grid_import_kwh.toFixed(0)} kWh
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/50 p-3">
                  <p className="text-[11px] text-slate-400">Projected Peak Demand</p>
                  <p className="mt-1 text-xl font-bold text-rose-300">
                    {costData.projected_peak_demand_kw.toFixed(1)} kW
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/50 p-3">
                  <p className="text-[11px] text-slate-400">Solar Contribution</p>
                  <p className="mt-1 text-lg font-bold text-amber-300">
                    {costData.solar_contribution_kwh.toFixed(1)} kWh
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/50 p-3">
                  <p className="text-[11px] text-slate-400">Battery Contribution</p>
                  <p className="mt-1 text-lg font-bold text-purple-300">
                    {costData.battery_contribution_kwh.toFixed(1)} kWh
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/50 p-3">
                  <p className="text-[11px] text-slate-400">Solar Utilization</p>
                  <p className="mt-1 text-lg font-bold text-emerald-300">
                    {costData.solar_utilization_percent.toFixed(1)}%
                  </p>
                </div>
              </div>

              {costData.actual_outcome_comparison && (
                <div className="mt-4 rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-xs">
                  <p className="font-semibold text-slate-200">
                    Predicted vs. Historical Evaluation Outcome ({costData.start_timestamp.slice(0, 10)})
                  </p>
                  <div className="mt-2 grid grid-cols-3 gap-2">
                    <div>
                      <span className="text-slate-400">Actual Cost:</span>{' '}
                      <span className="font-mono font-bold text-slate-100">
                        ₹{costData.actual_outcome_comparison.actual_grid_cost_inr.toFixed(2)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400">Error:</span>{' '}
                      <span className="font-mono font-bold text-cyan-300">
                        {costData.actual_outcome_comparison.cost_forecast_error_percent.toFixed(2)}%
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400">Actual Peak:</span>{' '}
                      <span className="font-mono font-bold text-slate-100">
                        {costData.actual_outcome_comparison.actual_peak_demand_kw.toFixed(1)} kW
                      </span>
                    </div>
                  </div>
                </div>
              )}
            </div>

            <p className="mt-3 text-[11px] text-slate-500">
              {costData.disclosures.tariff} {costData.disclosures.solar}
            </p>
          </div>
        )}
      </div>

      {/* E. PREDICTIVE BATTERY ANALYTICS */}
      {batteryData && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-lg font-bold text-white">
                E. Predictive Battery Degradation &amp; Replacement Analytics
              </h3>
              <p className="text-xs text-slate-400">
                Mode: <span className="text-cyan-300 font-semibold">{batteryData.mode}</span> · Schedule: {batteryData.source_schedule}
              </p>
            </div>
            <span className="rounded border border-purple-500/30 bg-purple-500/10 px-2.5 py-1 text-[11px] font-bold text-purple-300">
              MATHEMATICAL PROXY (NOT MEASURED SOH)
            </span>
          </div>

          <div className="grid grid-cols-2 gap-4 sm:grid-cols-5">
            <div className="rounded-lg bg-slate-950/50 p-3">
              <p className="text-[11px] text-slate-400">Daily Throughput</p>
              <p className="mt-1 text-xl font-bold text-cyan-300">{batteryData.daily_throughput_kwh.toFixed(2)} kWh</p>
            </div>
            <div className="rounded-lg bg-slate-950/50 p-3">
              <p className="text-[11px] text-slate-400">Daily EFC</p>
              <p className="mt-1 text-xl font-bold text-indigo-300">{batteryData.daily_efc.toFixed(4)}</p>
            </div>
            <div className="rounded-lg bg-slate-950/50 p-3">
              <p className="text-[11px] text-slate-400">Battery Utilization</p>
              <p className="mt-1 text-xl font-bold text-emerald-300">{batteryData.battery_utilization_percent.toFixed(1)}%</p>
            </div>
            <div className="rounded-lg bg-slate-950/50 p-3">
              <p className="text-[11px] text-slate-400">Daily Proxy Deg.</p>
              <p className="mt-1 text-xl font-bold text-purple-300">{batteryData.daily_degradation_percent.toFixed(5)}%</p>
            </div>
            <div className="rounded-lg bg-slate-950/50 p-3">
              <p className="text-[11px] text-slate-400">Daily Repl. Share</p>
              <p className="mt-1 text-xl font-bold text-yellow-300">₹{batteryData.daily_replacement_cost_share_inr.toFixed(2)}</p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="border-b border-slate-800 bg-slate-800/50 uppercase text-slate-400">
                <tr>
                  <th className="px-3 py-2">Horizon</th>
                  <th className="px-3 py-2">Projected Throughput (kWh)</th>
                  <th className="px-3 py-2">Projected EFC</th>
                  <th className="px-3 py-2">Projected Deg. Proxy (%)</th>
                  <th className="px-3 py-2">Est. Remaining SOH (%)</th>
                  <th className="px-3 py-2">Est. Replacement Cost Share (₹)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {batteryData.projections.map((p) => (
                  <tr key={p.horizon}>
                    <td className="px-3 py-2 font-semibold capitalize">{p.horizon.replace('_', ' ')}</td>
                    <td className="px-3 py-2">{p.projected_throughput_kwh.toLocaleString('en-IN')}</td>
                    <td className="px-3 py-2">{p.projected_efc.toFixed(2)}</td>
                    <td className="px-3 py-2 text-purple-300">{p.projected_degradation_percent.toFixed(4)}%</td>
                    <td className="px-3 py-2 text-emerald-300">{p.projected_estimated_soh_percent.toFixed(4)}%</td>
                    <td className="px-3 py-2 text-yellow-300">₹{p.estimated_replacement_cost_inr.toLocaleString('en-IN')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-[11px] text-slate-500">{batteryData.disclaimer}</p>
        </div>
      )}

      {/* F. MODEL COMPARISON & MPC INTEGRATION */}
      {metrics.length > 0 && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-lg font-bold text-white">
                F. Demand Forecasting Model Comparison &amp; MPC Integration
              </h3>
              <p className="text-xs text-slate-400">
                Chronological Train (70%) / Validation (15%) / Test (15%) splits — zero random shuffling or leakage
              </p>
            </div>
            <span className="rounded-full border border-emerald-500/30 bg-emerald-500/15 px-3 py-1 text-xs font-bold text-emerald-300">
              Validation Winner: {selectedWinner.toUpperCase()}
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="border-b border-slate-800 bg-slate-800/50 uppercase text-slate-400">
                <tr>
                  <th className="px-3 py-2">Model</th>
                  <th className="px-3 py-2">Split</th>
                  <th className="px-3 py-2">MAE (kW)</th>
                  <th className="px-3 py-2">RMSE (kW)</th>
                  <th className="px-3 py-2">MAPE (%)</th>
                  <th className="px-3 py-2">sMAPE (%)</th>
                  <th className="px-3 py-2">R²</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {metrics.map((row, idx) => (
                  <tr
                    key={`${row.model}-${row.split}-${idx}`}
                    className={
                      row.model === selectedWinner
                        ? 'bg-cyan-500/10 font-medium text-cyan-200'
                        : 'hover:bg-slate-800/30'
                    }
                  >
                    <td className="px-3 py-2 font-semibold">{row.display_name}</td>
                    <td className="px-3 py-2 capitalize">{row.split}</td>
                    <td className="px-3 py-2">{row.mae.toFixed(2)}</td>
                    <td className="px-3 py-2">{row.rmse.toFixed(2)}</td>
                    <td className="px-3 py-2">{row.mape_percent.toFixed(2)}%</td>
                    <td className="px-3 py-2">{row.smape_percent.toFixed(2)}%</td>
                    <td className="px-3 py-2">{row.r2.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {mpcComparison.length > 0 && (
            <div className="pt-2">
              <h4 className="mb-2 text-sm font-semibold text-slate-200">
                Controlled Rolling-Horizon MPC Comparison (Random Forest vs. XGBoost across 5 Modes)
              </h4>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs text-slate-300">
                  <thead className="border-b border-slate-800 bg-slate-800/50 uppercase text-slate-400">
                    <tr>
                      <th className="px-3 py-2">Forecaster</th>
                      <th className="px-3 py-2">Mode</th>
                      <th className="px-3 py-2">Grid Cost (₹)</th>
                      <th className="px-3 py-2">Throughput (kWh)</th>
                      <th className="px-3 py-2">Final SOC (%)</th>
                      <th className="px-3 py-2">1-Step MAE (kW)</th>
                      <th className="px-3 py-2">Runtime (s)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {mpcComparison.map((r, i) => (
                      <tr key={`${r.forecast_model}-${r.mode}-${i}`} className="hover:bg-slate-800/30">
                        <td className="px-3 py-2 font-semibold uppercase">{r.forecast_model.replace('_', ' ')}</td>
                        <td className="px-3 py-2 capitalize">{r.mode.replace('_', ' ')}</td>
                        <td className="px-3 py-2 text-green-300 font-semibold">₹{r.grid_cost_inr.toFixed(2)}</td>
                        <td className="px-3 py-2">{r.battery_throughput_kwh.toFixed(2)}</td>
                        <td className="px-3 py-2">{r.final_soc_percent.toFixed(1)}%</td>
                        <td className="px-3 py-2 text-cyan-300">{r.step1_forecast_mae_kw.toFixed(2)}</td>
                        <td className="px-3 py-2 text-slate-400">{r.runtime_seconds.toFixed(2)}s</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

export default PredictiveAnalytics
