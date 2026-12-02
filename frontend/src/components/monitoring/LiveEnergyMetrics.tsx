import React from 'react'
import type { EnergyReading } from '../../hooks/useEnergyMonitoring'

interface Props {
  reading: EnergyReading | null
}

export const LiveEnergyMetrics: React.FC<Props> = ({ reading }) => {
  if (!reading) {
    return (
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 animate-pulse">
        {[...Array(6)].map((_, i) => (
          <div
            key={i}
            className="h-28 rounded-xl border border-slate-800 bg-slate-900/60 p-4"
          />
        ))}
      </div>
    )
  }

  const isCharging = reading.battery_charge_kw > 0.05
  const isDischarging = reading.battery_discharge_kw > 0.05

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
      {/* 1. Demand */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-4 shadow-sm transition hover:border-slate-700">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-slate-400">Demand</span>
          <span className="rounded bg-sky-500/10 px-1.5 py-0.5 text-[10px] font-bold text-sky-400">
            LOAD
          </span>
        </div>
        <div className="mt-2 text-2xl font-bold text-sky-300">
          {reading.demand_kw.toFixed(1)}{' '}
          <span className="text-xs font-normal text-slate-400">kW</span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500">
          Commercial office building
        </p>
      </div>

      {/* 2. Solar Generation */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-4 shadow-sm transition hover:border-slate-700">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-slate-400">Solar PV</span>
          <span className="rounded bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-bold text-amber-400">
            100 kWp
          </span>
        </div>
        <div className="mt-2 text-2xl font-bold text-amber-300">
          {reading.solar_generation_kw.toFixed(1)}{' '}
          <span className="text-xs font-normal text-slate-400">kW</span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500">
          Utilization: <span className="text-amber-400 font-semibold">{reading.solar_utilization_percent.toFixed(0)}%</span>
        </p>
      </div>

      {/* 3. Battery Power */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-4 shadow-sm transition hover:border-slate-700">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-slate-400">Battery Power</span>
          {isCharging ? (
            <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-bold text-emerald-400">
              CHARGING
            </span>
          ) : isDischarging ? (
            <span className="rounded bg-purple-500/20 px-1.5 py-0.5 text-[10px] font-bold text-purple-400">
              DISCHARGING
            </span>
          ) : (
            <span className="rounded bg-slate-700/50 px-1.5 py-0.5 text-[10px] font-bold text-slate-400">
              STANDBY
            </span>
          )}
        </div>
        <div className="mt-2 text-2xl font-bold text-slate-100">
          {isCharging ? (
            <span className="text-emerald-400">+{reading.battery_charge_kw.toFixed(1)}</span>
          ) : isDischarging ? (
            <span className="text-purple-400">-{reading.battery_discharge_kw.toFixed(1)}</span>
          ) : (
            <span className="text-slate-400">0.0</span>
          )}{' '}
          <span className="text-xs font-normal text-slate-400">kW</span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500">
          Max converter: 50 kW
        </p>
      </div>

      {/* 4. Battery SOC */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-4 shadow-sm transition hover:border-slate-700">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-slate-400">Battery SOC</span>
          <span className="rounded bg-indigo-500/10 px-1.5 py-0.5 text-[10px] font-bold text-indigo-400">
            200 kWh
          </span>
        </div>
        <div className="mt-2 text-2xl font-bold text-indigo-300">
          {reading.battery_soc_percent.toFixed(1)}
          <span className="text-xs font-normal text-slate-400">%</span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500">
          Stored: <span className="text-indigo-200 font-semibold">{reading.battery_energy_kwh.toFixed(1)} kWh</span>
        </p>
      </div>

      {/* 5. Grid Import */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-4 shadow-sm transition hover:border-slate-700">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-slate-400">Grid Import</span>
          <span className="rounded bg-rose-500/10 px-1.5 py-0.5 text-[10px] font-bold text-rose-400">
            IMPORT
          </span>
        </div>
        <div className="mt-2 text-2xl font-bold text-rose-300">
          {reading.grid_import_kw.toFixed(1)}{' '}
          <span className="text-xs font-normal text-slate-400">kW</span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500">
          Dependency: <span className="text-rose-400 font-semibold">{reading.grid_dependency_percent.toFixed(0)}%</span>
        </p>
      </div>

      {/* 6. Tariff & Cost Run Rate */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-4 shadow-sm transition hover:border-slate-700">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-slate-400">TOU Tariff</span>
          <span className="rounded bg-teal-500/10 px-1.5 py-0.5 text-[10px] font-bold text-teal-400">
            RATE
          </span>
        </div>
        <div className="mt-2 text-2xl font-bold text-teal-300">
          ₹{reading.tariff_inr_per_kwh.toFixed(1)}{' '}
          <span className="text-xs font-normal text-slate-400">/kWh</span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500">
          Cost run rate: <span className="text-teal-200 font-semibold">₹{reading.grid_cost_rate_inr_per_hour.toFixed(0)}/h</span>
        </p>
      </div>
    </div>
  )
}
