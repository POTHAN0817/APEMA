import React from 'react'
import { API_URL } from '../../config'
import { useEnergyMonitoring } from '../../hooks/useEnergyMonitoring'
import { MonitoringConnectionStatus } from './MonitoringConnectionStatus'
import { LiveEnergyMetrics } from './LiveEnergyMetrics'
import { LiveEnergyChart } from './LiveEnergyChart'
import { LiveBatteryStatus } from './LiveBatteryStatus'
import { LiveGridStatus } from './LiveGridStatus'

interface Props {
  apiUrl?: string
}

export const LiveMonitoring: React.FC<Props> = ({ apiUrl = API_URL }) => {
  const {
    latestReading,
    history,
    connectionStatus,
    error,
    isPaused,
    isStale,
    samplesReceived,
    statusInfo,
    togglePause,
    reconnect,
  } = useEnergyMonitoring({ apiUrl, maxHistory: 60 })

  return (
    <section id="live-monitoring" className="mb-10 space-y-6">
      <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <span className="flex h-3 w-3">
              {!isStale && (
                <span className="h-full w-full animate-ping rounded-full bg-cyan-400 opacity-75"></span>
              )}
              <span
                className={`h-3 w-3 rounded-full ${
                  isStale ? 'bg-slate-500' : 'bg-cyan-500'
                }`}
              ></span>
            </span>
            <h2 className="text-2xl font-bold tracking-tight text-white">
              Real-Time Energy Monitoring & Telemetry
            </h2>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            Phase 9 live dashboard streaming continuous building demand, solar PV generation, battery SOC, and grid interaction
          </p>
        </div>

        <div className="text-xs text-slate-400">
          Source:{' '}
          <span className="font-mono text-cyan-300 font-semibold">
            {statusInfo?.data_source_type ?? 'simulated'}
          </span>{' '}
          · Cadence:{' '}
          <span className="font-mono text-slate-200">
            {statusInfo?.update_interval_seconds ?? 2.0}s
          </span>
        </div>
      </div>

      {/* Connection, Stale Warning & Simulation Banner */}
      <MonitoringConnectionStatus
        connectionStatus={connectionStatus}
        isPaused={isPaused}
        isStale={isStale}
        error={error}
        lastTimestamp={latestReading?.timestamp}
        totalReadings={samplesReceived > 0 ? samplesReceived : history.length}
        onTogglePause={togglePause}
        onReconnect={reconnect}
      />

      {/* Empty state if backend never delivered a frame yet */}
      {!latestReading && (connectionStatus === 'disconnected' || connectionStatus === 'error') ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-8 text-center text-sm text-slate-400">
          No telemetry snapshots available yet. Start the APEMA FastAPI backend (`uvicorn backend.main:app --reload`) and click <span className="text-cyan-400 font-semibold">Reconnect</span>.
        </div>
      ) : (
        <div className={isStale ? 'space-y-6 opacity-80 transition-opacity' : 'space-y-6 transition-opacity'}>
          {/* 6 High-Level Key Performance Indicators */}
          <LiveEnergyMetrics reading={latestReading} />

          {/* Real-time Time Series Telemetry Chart */}
          <LiveEnergyChart history={history} />

          {/* Two-Column Detail Panels: Battery Status & Grid Economics */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <LiveBatteryStatus reading={latestReading} />
            <LiveGridStatus reading={latestReading} />
          </div>
        </div>
      )}
    </section>
  )
}

export default LiveMonitoring
