import React from 'react'
import Plot from 'react-plotly.js'
import type { EnergyReading } from '../../hooks/useEnergyMonitoring'

interface Props {
  history: EnergyReading[]
}

export const LiveEnergyChart: React.FC<Props> = ({ history }) => {
  if (history.length === 0) {
    return (
      <div className="flex h-80 items-center justify-center rounded-xl border border-slate-800 bg-slate-900/90 p-6 text-sm text-slate-500">
        Awaiting live telemetry stream data...
      </div>
    )
  }

  // Format timestamps to local time string
  const timestamps = history.map((item) => {
    try {
      const d = new Date(item.timestamp)
      return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
    } catch {
      return item.timestamp
    }
  })

  const demandValues = history.map((i) => i.demand_kw)
  const solarValues = history.map((i) => i.solar_generation_kw)
  const gridValues = history.map((i) => i.grid_import_kw)
  // Net battery power: positive for charge, negative for discharge
  const batteryNetValues = history.map((i) => i.battery_charge_kw - i.battery_discharge_kw)

  const traces = [
    {
      x: timestamps,
      y: demandValues,
      type: 'scatter' as const,
      mode: 'lines' as const,
      name: 'Demand (kW)',
      line: { color: '#38bdf8', width: 2.5 },
    },
    {
      x: timestamps,
      y: solarValues,
      type: 'scatter' as const,
      mode: 'lines' as const,
      name: 'Solar PV (kW)',
      fill: 'tozeroy' as const,
      fillcolor: 'rgba(251, 191, 36, 0.15)',
      line: { color: '#fbbf24', width: 2 },
    },
    {
      x: timestamps,
      y: gridValues,
      type: 'scatter' as const,
      mode: 'lines' as const,
      name: 'Grid Import (kW)',
      line: { color: '#f43f5e', width: 2, dash: 'dot' as const },
    },
    {
      x: timestamps,
      y: batteryNetValues,
      type: 'scatter' as const,
      mode: 'lines' as const,
      name: 'Battery (+Ch/-Dis kW)',
      line: { color: '#10b981', width: 2 },
    },
  ]

  const layout = {
    title: {
      text: 'Live Power Flow Telemetry (Rolling Real-Time Window)',
      font: { color: '#f8fafc', size: 16 },
    },
    paper_bgcolor: '#0f172a',
    plot_bgcolor: '#1e293b',
    font: { color: '#94a3b8' },
    autosize: true,
    height: 380,
    margin: { l: 60, r: 30, t: 50, b: 50 },
    xaxis: {
      title: { text: 'Time (HH:MM:SS)' },
      gridcolor: '#334155',
      zeroline: false,
    },
    yaxis: {
      title: { text: 'Power (kW)' },
      gridcolor: '#334155',
      zerolinecolor: '#475569',
    },
    legend: {
      orientation: 'h' as const,
      x: 0,
      y: 1.15,
      font: { color: '#e2e8f0', size: 12 },
    },
    hovermode: 'x unified' as const,
  }

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-5 shadow-lg">
      <div className="mb-2 flex items-center justify-between">
        <div>
          <h3 className="text-lg font-bold text-slate-100">
            Real-Time Power Flow Monitor
          </h3>
          <p className="text-xs text-slate-400">
            Dynamically streaming instantaneous solar generation, building demand, battery state, and grid interaction
          </p>
        </div>
        <span className="rounded bg-slate-800 px-2 py-1 text-xs font-mono text-cyan-400">
          {history.length} frames
        </span>
      </div>

      <div className="w-full overflow-hidden">
        <Plot
          data={traces}
          layout={layout}
          config={{ responsive: true, displayModeBar: false }}
          style={{ width: '100%', height: '100%' }}
        />
      </div>
    </div>
  )
}
