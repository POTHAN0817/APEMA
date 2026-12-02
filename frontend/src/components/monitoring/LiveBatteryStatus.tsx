import React from 'react'
import type { EnergyReading } from '../../hooks/useEnergyMonitoring'

interface Props {
  reading: EnergyReading | null
}

export const LiveBatteryStatus: React.FC<Props> = ({ reading }) => {
  if (!reading) return null

  const soc = reading.battery_soc_percent
  const energyKwh = reading.battery_energy_kwh
  const isCharging = reading.battery_charge_kw > 0.05
  const isDischarging = reading.battery_discharge_kw > 0.05

  const getSocColor = () => {
    if (soc < 25) return 'from-rose-500 to-amber-500'
    if (soc > 85) return 'from-indigo-500 to-purple-500'
    return 'from-emerald-500 to-cyan-500'
  }

  return (
    <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/90 p-5 shadow-lg">
      <div>
        <div className="flex items-center justify-between">
          <h3 className="text-base font-bold text-slate-100">
            Battery System Telemetry
          </h3>
          <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-xs font-medium text-slate-300">
            200 kWh / 50 kW
          </span>
        </div>

        <p className="mt-1 text-xs text-slate-400">
          State of Charge & converter operating state
        </p>

        {/* Big SOC percentage display */}
        <div className="mt-4 flex items-baseline justify-between">
          <div>
            <span className="text-3xl font-black tracking-tight text-slate-100">
              {soc.toFixed(1)}%
            </span>
            <span className="ml-2 text-xs font-semibold text-slate-400">
              ({energyKwh.toFixed(1)} kWh stored)
            </span>
          </div>

          <div>
            {isCharging ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-xs font-bold text-emerald-400">
                <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400"></span>
                CHARGING {reading.battery_charge_kw.toFixed(1)} kW
              </span>
            ) : isDischarging ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-purple-500/30 bg-purple-500/10 px-2.5 py-1 text-xs font-bold text-purple-400">
                <span className="h-2 w-2 animate-pulse rounded-full bg-purple-400"></span>
                DISCHARGING {reading.battery_discharge_kw.toFixed(1)} kW
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs font-bold text-slate-400">
                STANDBY
              </span>
            )}
          </div>
        </div>

        {/* Visual SOC bar */}
        <div className="mt-4">
          <div className="relative h-4 w-full overflow-hidden rounded-full bg-slate-800">
            {/* Safe zone indicators: 20% to 90% */}
            <div
              className="absolute top-0 bottom-0 border-r border-slate-600/60 z-10"
              style={{ left: '20%' }}
              title="Minimum SOC threshold (20%)"
            />
            <div
              className="absolute top-0 bottom-0 border-l border-slate-600/60 z-10"
              style={{ left: '90%' }}
              title="Maximum SOC threshold (90%)"
            />
            <div
              className={`h-full rounded-full bg-gradient-to-r ${getSocColor()} transition-all duration-500 ease-out`}
              style={{ width: `${Math.min(100, Math.max(0, soc))}%` }}
            />
          </div>

          {/* Scale labels */}
          <div className="mt-1.5 flex justify-between text-[11px] font-mono text-slate-500">
            <span>0%</span>
            <span className="text-amber-400/80">Min 20%</span>
            <span className="text-slate-400">50%</span>
            <span className="text-purple-400/80">Max 90%</span>
            <span>100%</span>
          </div>
        </div>
      </div>

      {/* Specifications grid */}
      <div className="mt-6 grid grid-cols-3 gap-2 border-t border-slate-800/80 pt-4 text-center">
        <div className="rounded-lg bg-slate-950/40 p-2">
          <p className="text-[10px] text-slate-400 uppercase tracking-wider">Efficiency</p>
          <p className="mt-0.5 text-xs font-bold text-emerald-400">95% / 95%</p>
        </div>
        <div className="rounded-lg bg-slate-950/40 p-2">
          <p className="text-[10px] text-slate-400 uppercase tracking-wider">Usable Cap</p>
          <p className="mt-0.5 text-xs font-bold text-slate-200">140 kWh</p>
        </div>
        <div className="rounded-lg bg-slate-950/40 p-2">
          <p className="text-[10px] text-slate-400 uppercase tracking-wider">Converter</p>
          <p className="mt-0.5 text-xs font-bold text-cyan-400">50 kW Bi-dir</p>
        </div>
      </div>
    </div>
  )
}
