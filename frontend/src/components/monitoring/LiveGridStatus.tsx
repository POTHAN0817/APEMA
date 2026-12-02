import React from 'react'
import type { EnergyReading } from '../../hooks/useEnergyMonitoring'

interface Props {
  reading: EnergyReading | null
}

export const LiveGridStatus: React.FC<Props> = ({ reading }) => {
  if (!reading) return null

  const tariff = reading.tariff_inr_per_kwh
  const dependency = reading.grid_dependency_percent
  const costRate = reading.grid_cost_rate_inr_per_hour

  const getTariffBadge = () => {
    if (tariff <= 4.0) {
      return (
        <span className="rounded bg-emerald-500/10 px-2 py-0.5 text-xs font-semibold text-emerald-400">
          OFF-PEAK (₹{tariff.toFixed(1)}/kWh)
        </span>
      )
    }
    if (tariff >= 7.0) {
      return (
        <span className="rounded bg-rose-500/10 px-2 py-0.5 text-xs font-semibold text-rose-400">
          PEAK TARIFF (₹{tariff.toFixed(1)}/kWh)
        </span>
      )
    }
    return (
      <span className="rounded bg-amber-500/10 px-2 py-0.5 text-xs font-semibold text-amber-400">
        NORMAL TARIFF (₹{tariff.toFixed(1)}/kWh)
      </span>
    )
  }

  return (
    <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/90 p-5 shadow-lg">
      <div>
        <div className="flex items-center justify-between">
          <h3 className="text-base font-bold text-slate-100">
            Grid & Economic Status
          </h3>
          {getTariffBadge()}
        </div>

        <p className="mt-1 text-xs text-slate-400">
          Real-time grid draw, dependence and expenditure rate
        </p>

        {/* Current Grid Import & Cost Run Rate */}
        <div className="mt-4 grid grid-cols-2 gap-4">
          <div className="rounded-lg bg-slate-950/50 p-3">
            <span className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">
              Grid Import
            </span>
            <div className="mt-1 text-2xl font-bold text-rose-400">
              {reading.grid_import_kw.toFixed(1)}{' '}
              <span className="text-xs font-normal text-slate-400">kW</span>
            </div>
          </div>

          <div className="rounded-lg bg-slate-950/50 p-3">
            <span className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">
              Cost Run Rate
            </span>
            <div className="mt-1 text-2xl font-bold text-teal-400">
              ₹{costRate.toFixed(0)}{' '}
              <span className="text-xs font-normal text-slate-400">/hr</span>
            </div>
          </div>
        </div>

        {/* Grid Dependency Gauge */}
        <div className="mt-4">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-slate-400">Grid Dependency</span>
            <span className="font-mono font-bold text-rose-300">{dependency.toFixed(1)}%</span>
          </div>

          <div className="mt-1.5 h-3 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className="h-full rounded-full bg-gradient-to-r from-teal-500 via-amber-500 to-rose-500 transition-all duration-500"
              style={{ width: `${Math.min(100, Math.max(0, dependency))}%` }}
            />
          </div>

          <div className="mt-1 flex justify-between text-[10px] text-slate-500">
            <span>0% (Fully Self-Sufficient)</span>
            <span>100% (Fully Dependent)</span>
          </div>
        </div>
      </div>

      {/* Tariff TOU Details */}
      <div className="mt-6 border-t border-slate-800/80 pt-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>Tariff Schedule (TOU):</span>
          <span className="font-mono text-slate-200">
            Night: ₹4.0 | Day: ₹6.0 | Peak: ₹8.0
          </span>
        </div>
      </div>
    </div>
  )
}
