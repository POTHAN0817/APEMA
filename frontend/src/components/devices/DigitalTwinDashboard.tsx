import React from 'react'
import Plot from 'react-plotly.js'
import { API_URL } from '../../config'
import { useDigitalTwin } from '../../hooks/useDigitalTwin'

interface Props {
  apiUrl?: string
}

const num = (val: unknown, fallback = 0): number => {
  const n = Number(val)
  return Number.isFinite(n) ? n : fallback
}

const str = (val: unknown, fallback = 'unknown'): string =>
  typeof val === 'string' && val.length > 0 ? val : fallback

const formatTime = (iso?: string | null) => {
  if (!iso) return '--:--:--'
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })
  } catch {
    return iso
  }
}

export const DigitalTwinDashboard: React.FC<Props> = ({ apiUrl = API_URL }) => {
  const {
    status,
    snapshot,
    trend,
    connected,
    error,
    isPaused,
    isStale,
    togglePause,
    refresh,
  } = useDigitalTwin({ apiUrl, pollIntervalMs: 2500, maxPoints: 40 })

  const meter = snapshot?.meter ?? {}
  const inverter = snapshot?.solar_inverter ?? {}
  const bms = snapshot?.battery_bms ?? {}

  const timestamps = trend.map((t) => formatTime(t.timestamp))

  const soc = num(bms.battery_soc_percent, 0)
  const storedKwh = num(bms.stored_energy_kwh, 0)
  const capKwh = num(bms.battery_capacity_kwh, 200)
  const bmsCharge = num(bms.charge_power_kw, 0)
  const bmsDischarge = num(bms.discharge_power_kw, 0)
  const bmsFault = Boolean(bms.fault_status)

  const solarGen = num(inverter.solar_generation_kw, 0)
  const solarCap = num(inverter.installed_capacity_kw, 100)
  const invStatus = str(inverter.operating_status, 'unknown')

  const meterStatus = str(meter.connection_status, 'offline')

  const badgeClass = (state: string) => {
    const s = state.toLowerCase()
    if (s === 'online' || s === 'running' || s === 'charging' || s === 'healthy') {
      return 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400'
    }
    if (s === 'standby' || s === 'discharging' || s === 'degraded') {
      return 'border-cyan-500/30 bg-cyan-500/10 text-cyan-300'
    }
    return 'border-rose-500/30 bg-rose-500/10 text-rose-400'
  }

  return (
    <section id="digital-twin" className="mb-12 space-y-6">
      {/* Section Header */}
      <div className="flex flex-col justify-between gap-4 border-b border-slate-800 pb-5 md:flex-row md:items-center">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-2xl font-bold text-white">
              Phase 11: Digital Twin / Virtual Devices
            </h2>
            <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-3 py-1 text-xs font-bold tracking-wide text-amber-300">
              SIMULATED DIGITAL TWIN
            </span>
            <span
              className={`rounded-full border px-3 py-1 text-xs font-semibold ${
                connected
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400'
                  : 'border-rose-500/30 bg-rose-500/10 text-rose-400'
              }`}
            >
              ● {connected ? 'Connected' : 'Disconnected'}
            </span>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            Hardware-independent virtual Energy Meter, 100 kW Solar Inverter, and 200 kWh Battery BMS with real-time validation (Read-Only Simulation).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-slate-400">
            Updated: <span className="font-mono text-slate-200">{formatTime(snapshot?.timestamp)}</span>
          </span>
          <button
            onClick={togglePause}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
              isPaused
                ? 'bg-emerald-600 text-white hover:bg-emerald-500'
                : 'border border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700'
            }`}
          >
            {isPaused ? 'Resume Twin' : 'Pause Twin'}
          </button>
          <button
            onClick={refresh}
            className="rounded-lg bg-cyan-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-cyan-500"
          >
            Poll Step
          </button>
        </div>
      </div>

      {/* Mandatory SIMULATED DATA & Protocol Readiness Banner */}
      <div className="rounded-xl border border-amber-500/40 bg-amber-950/30 px-5 py-4 text-xs">
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
          <div>
            <p className="font-bold text-amber-300">
              SIMULATED DATA — VIRTUAL HARDWARE DIGITAL TWIN ACTIVE
            </p>
            <p className="mt-1 text-amber-200/80">
              No physical meter, PV inverter, or BMS hardware is connected. Modbus TCP &amp; MQTT interfaces are prepared as read-only software abstractions.
            </p>
          </div>
          <span className="shrink-0 rounded border border-amber-400/40 bg-amber-500/20 px-2.5 py-1 text-[11px] font-bold text-amber-300">
            READ-ONLY SIMULATION
          </span>
        </div>
      </div>

      {/* Disconnection / Error Banner */}
      {error && (
        <div className="flex flex-col items-start justify-between gap-2 rounded-xl border border-rose-500/40 bg-rose-950/30 px-5 py-3 text-xs sm:flex-row sm:items-center">
          <div>
            <p className="font-semibold text-rose-300">
              DIGITAL TWIN CONNECTION ERROR {isStale ? '(STALE VIEW)' : ''}
            </p>
            <p className="text-rose-200/80">{error}</p>
          </div>
          <button
            onClick={refresh}
            className="rounded-md bg-rose-600 px-3 py-1.5 font-semibold text-white hover:bg-rose-500"
          >
            Retry
          </button>
        </div>
      )}

      {/* D. DEVICE OVERVIEW */}
      <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/90 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-lg font-bold text-white">D. Device Overview &amp; Diagnostics</h3>
            <p className="text-xs text-slate-400">
              Central DeviceManager availability, fault detection, and validation health
            </p>
          </div>
          <span
            className={`rounded-full border px-3 py-1 text-xs font-semibold uppercase ${badgeClass(
              status?.status ?? 'offline'
            )}`}
          >
            Manager: {status?.status ?? 'unavailable'}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-4 sm:grid-cols-5">
          <div className="rounded-lg border border-slate-800 bg-slate-950/50 p-3">
            <p className="text-[11px] text-slate-400 uppercase">Registered Devices</p>
            <p className="mt-1 text-2xl font-bold text-slate-100">{status?.total_devices ?? 0}</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/50 p-3">
            <p className="text-[11px] text-slate-400 uppercase">Online Devices</p>
            <p className="mt-1 text-2xl font-bold text-emerald-400">{status?.online_devices ?? 0}</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/50 p-3">
            <p className="text-[11px] text-slate-400 uppercase">Offline Devices</p>
            <p className="mt-1 text-2xl font-bold text-slate-400">{status?.offline_devices ?? 0}</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/50 p-3">
            <p className="text-[11px] text-slate-400 uppercase">Faulted Devices</p>
            <p className="mt-1 text-2xl font-bold text-rose-400">{status?.faulted_devices ?? 0}</p>
          </div>
          <div className="col-span-2 rounded-lg border border-slate-800 bg-slate-950/50 p-3 sm:col-span-1">
            <p className="text-[11px] text-slate-400 uppercase">Data Source</p>
            <p className="mt-1 text-xs font-mono font-bold text-amber-300">
              {status?.data_source_status ?? 'SIMULATED_DIGITAL_TWIN'}
            </p>
          </div>
        </div>

        {status?.devices && status.devices.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="border-b border-slate-800 bg-slate-800/50 uppercase text-slate-400">
                <tr>
                  <th className="px-3 py-2">Device ID</th>
                  <th className="px-3 py-2">Category</th>
                  <th className="px-3 py-2">Connection</th>
                  <th className="px-3 py-2">Operational</th>
                  <th className="px-3 py-2">Protocol</th>
                  <th className="px-3 py-2">Validation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {status.devices.map((dev) => (
                  <tr key={dev.device_id} className="hover:bg-slate-800/30">
                    <td className="px-3 py-2 font-mono font-semibold text-cyan-300">{dev.device_id}</td>
                    <td className="px-3 py-2 capitalize">{dev.device_type.replace('_', ' ')}</td>
                    <td className="px-3 py-2">
                      <span className={`rounded border px-2 py-0.5 font-semibold uppercase ${badgeClass(dev.connection_status)}`}>
                        {dev.connection_status}
                      </span>
                    </td>
                    <td className="px-3 py-2">
                      <span className={`rounded border px-2 py-0.5 font-semibold uppercase ${badgeClass(dev.operational_status)}`}>
                        {dev.operational_status}
                      </span>
                    </td>
                    <td className="px-3 py-2 font-mono text-slate-400">{dev.protocol}</td>
                    <td className="px-3 py-2">
                      {dev.validation ? (
                        dev.validation.is_valid ? (
                          <span className="text-emerald-400 font-semibold">Valid</span>
                        ) : (
                          <span className="text-rose-400 font-semibold">
                            {dev.validation.errors.length} error(s)
                          </span>
                        )
                      ) : (
                        <span className="text-slate-500">Pending</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Main 3 Virtual Device Cards: A. Energy Meter, B. Solar Inverter, C. Battery BMS */}
      {snapshot ? (
        <div className={`grid grid-cols-1 gap-6 lg:grid-cols-3 ${isStale ? 'opacity-80' : ''}`}>
          {/* A. ENERGY METER */}
          <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/90 p-5 shadow-lg">
            <div>
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold text-white">A. Virtual Energy Meter</h3>
                  <p className="text-xs text-slate-400">3-Phase Building Load Telemetry</p>
                </div>
                <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase ${badgeClass(meterStatus)}`}>
                  {meterStatus}
                </span>
              </div>

              <div className="mt-4 grid grid-cols-2 gap-3">
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Building Power</p>
                  <p className="mt-1 text-xl font-bold text-sky-300">
                    {num(meter.active_power_kw).toFixed(2)} <span className="text-xs text-slate-400">kW</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Cumulative Energy</p>
                  <p className="mt-1 text-xl font-bold text-cyan-300">
                    {num(meter.energy_consumption_kwh).toFixed(1)} <span className="text-xs text-slate-400">kWh</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Avg Voltage (L-N)</p>
                  <p className="mt-1 text-lg font-bold text-slate-100">
                    {num(meter.voltage_v).toFixed(1)} <span className="text-xs text-slate-400">V</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Avg Phase Current</p>
                  <p className="mt-1 text-lg font-bold text-slate-100">
                    {num(meter.current_a).toFixed(1)} <span className="text-xs text-slate-400">A</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Power Factor</p>
                  <p className="mt-1 text-lg font-bold text-emerald-300">
                    {num(meter.power_factor).toFixed(3)}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Frequency</p>
                  <p className="mt-1 text-lg font-bold text-indigo-300">
                    {num(meter.frequency_hz).toFixed(2)} <span className="text-xs text-slate-400">Hz</span>
                  </p>
                </div>
              </div>
            </div>

            <div className="mt-4 border-t border-slate-800 pt-3 text-[11px] font-mono text-slate-400">
              L1: {num(meter.voltage_l1_v).toFixed(1)}V / {num(meter.current_l1_a).toFixed(0)}A · L2: {num(meter.voltage_l2_v).toFixed(1)}V / {num(meter.current_l2_a).toFixed(0)}A · L3: {num(meter.voltage_l3_v).toFixed(1)}V / {num(meter.current_l3_a).toFixed(0)}A
            </div>
          </div>

          {/* B. SOLAR INVERTER */}
          <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/90 p-5 shadow-lg">
            <div>
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold text-white">B. Virtual Solar Inverter</h3>
                  <p className="text-xs text-slate-400">{solarCap.toFixed(0)} kW Rooftop PV Array</p>
                </div>
                <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase ${badgeClass(invStatus)}`}>
                  {invStatus}
                </span>
              </div>

              <div className="mt-4 grid grid-cols-2 gap-3">
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Solar Generation</p>
                  <p className="mt-1 text-xl font-bold text-amber-300">
                    {solarGen.toFixed(2)} <span className="text-xs text-slate-400">kW</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Daily Generation</p>
                  <p className="mt-1 text-xl font-bold text-yellow-300">
                    {num(inverter.daily_generation_kwh).toFixed(2)} <span className="text-xs text-slate-400">kWh</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Inverter Temp</p>
                  <p className="mt-1 text-lg font-bold text-slate-100">
                    {num(inverter.inverter_temp_c).toFixed(1)} <span className="text-xs text-slate-400">°C</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Efficiency</p>
                  <p className="mt-1 text-lg font-bold text-emerald-300">
                    {num(inverter.efficiency_percent).toFixed(1)} <span className="text-xs text-slate-400">%</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">DC Bus Voltage</p>
                  <p className="mt-1 text-lg font-bold text-slate-200">
                    {num(inverter.dc_voltage_v).toFixed(1)} <span className="text-xs text-slate-400">V</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">AC Output (L-L)</p>
                  <p className="mt-1 text-lg font-bold text-slate-200">
                    {num(inverter.ac_voltage_v).toFixed(1)} <span className="text-xs text-slate-400">V</span>
                  </p>
                </div>
              </div>
            </div>

            <div className="mt-4 border-t border-slate-800 pt-3 text-[11px] text-slate-400">
              Irradiance: <span className="font-mono text-amber-300">{num(inverter.irradiance_w_per_m2).toFixed(1)} W/m²</span> · Capacity cap: {solarCap.toFixed(0)} kW
            </div>
          </div>

          {/* C. BATTERY BMS */}
          <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/90 p-5 shadow-lg">
            <div>
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold text-white">C. Virtual Battery BMS</h3>
                  <p className="text-xs text-slate-400">200 kWh / 50 kW BESS</p>
                </div>
                <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase ${badgeClass(str(bms.operating_status))}`}>
                  {str(bms.operating_status)}
                </span>
              </div>

              {/* SOC Gauge */}
              <div className="mt-4">
                <div className="flex items-baseline justify-between">
                  <span className="text-2xl font-black text-purple-300">{soc.toFixed(1)}% SOC</span>
                  <span className="text-xs text-slate-400">
                    {storedKwh.toFixed(1)} / {capKwh.toFixed(0)} kWh
                  </span>
                </div>
                <div className="relative mt-2 h-3 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-purple-500 transition-all duration-500"
                    style={{ width: `${Math.min(100, Math.max(0, soc))}%` }}
                  />
                </div>
              </div>

              <div className="mt-4 grid grid-cols-2 gap-3">
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Pack Voltage</p>
                  <p className="mt-1 text-lg font-bold text-slate-100">
                    {num(bms.voltage_v).toFixed(1)} <span className="text-xs text-slate-400">V</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Pack Current</p>
                  <p className="mt-1 text-lg font-bold text-slate-100">
                    {num(bms.current_a).toFixed(1)} <span className="text-xs text-slate-400">A</span>
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Charge / Discharge</p>
                  <p className="mt-1 text-lg font-bold text-cyan-300">
                    {bmsCharge > 0.05
                      ? `+${bmsCharge.toFixed(1)} kW`
                      : bmsDischarge > 0.05
                        ? `-${bmsDischarge.toFixed(1)} kW`
                        : '0.0 kW'}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-950/60 p-3">
                  <p className="text-[11px] text-slate-400">Battery Temp</p>
                  <p className="mt-1 text-lg font-bold text-slate-100">
                    {num(bms.battery_temp_c).toFixed(1)} <span className="text-xs text-slate-400">°C</span>
                  </p>
                </div>
              </div>
            </div>

            <div className="mt-4 border-t border-slate-800 pt-3">
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">Estimated SOH (Proxy):</span>
                <span className="font-mono font-bold text-teal-300">
                  {num(bms.estimated_soh_percent, 100).toFixed(4)}%
                </span>
              </div>
              <p className="mt-1 text-[10px] text-slate-500">
                Throughput-based mathematical proxy estimate; not measured battery SOH. Faults: {bmsFault ? 'ACTIVE' : 'None'}.
              </p>
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-8 text-center text-sm text-slate-400">
          Waiting for Digital Twin snapshot... Ensure the APEMA FastAPI backend is running.
        </div>
      )}

      {/* Device-Specific Charts */}
      {trend.length > 0 && (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-5">
            <h4 className="mb-3 text-base font-semibold text-white">
              Virtual Meter Demand vs. Virtual Solar Inverter (kW)
            </h4>
            <Plot
              data={[
                {
                  x: timestamps,
                  y: trend.map((p) => p.demand_kw),
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Meter Demand (kW)',
                  line: { color: '#38bdf8', width: 2.5 },
                },
                {
                  x: timestamps,
                  y: trend.map((p) => p.solar_kw),
                  type: 'scatter',
                  mode: 'lines',
                  name: 'Solar Inverter (kW)',
                  line: { color: '#fbbf24', width: 2.5 },
                },
              ]}
              layout={{
                autosize: true,
                height: 300,
                paper_bgcolor: '#0f172a',
                plot_bgcolor: '#1e293b',
                font: { color: '#94a3b8' },
                margin: { l: 55, r: 20, t: 20, b: 45 },
                xaxis: { gridcolor: '#334155' },
                yaxis: { title: { text: 'Power (kW)' }, gridcolor: '#334155' },
                legend: { orientation: 'h', y: 1.15 },
              }}
              config={{ responsive: true, displayModeBar: false }}
              style={{ width: '100%' }}
            />
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-5">
            <h4 className="mb-3 text-base font-semibold text-white">
              Virtual BMS SOC (%) &amp; Battery Net Power (kW)
            </h4>
            <Plot
              data={[
                {
                  x: timestamps,
                  y: trend.map((p) => p.battery_soc_percent),
                  type: 'scatter',
                  mode: 'lines+markers',
                  name: 'BMS SOC (%)',
                  line: { color: '#a78bfa', width: 2.5 },
                },
                {
                  x: timestamps,
                  y: trend.map((p) => p.battery_net_kw),
                  type: 'bar',
                  name: 'Battery Power (+Ch/-Dis kW)',
                  marker: { color: '#10b981' },
                  yaxis: 'y2',
                },
              ]}
              layout={{
                autosize: true,
                height: 300,
                paper_bgcolor: '#0f172a',
                plot_bgcolor: '#1e293b',
                font: { color: '#94a3b8' },
                margin: { l: 55, r: 55, t: 20, b: 45 },
                xaxis: { gridcolor: '#334155' },
                yaxis: { title: { text: 'SOC (%)' }, range: [0, 100], gridcolor: '#334155' },
                yaxis2: {
                  title: { text: 'Power (kW)' },
                  overlaying: 'y',
                  side: 'right',
                  range: [-60, 60],
                  showgrid: false,
                },
                legend: { orientation: 'h', y: 1.15 },
              }}
              config={{ responsive: true, displayModeBar: false }}
              style={{ width: '100%' }}
            />
          </div>
        </div>
      )}
    </section>
  )
}

export default DigitalTwinDashboard
