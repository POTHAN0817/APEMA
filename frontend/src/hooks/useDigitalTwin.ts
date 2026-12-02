import { useState, useEffect, useRef, useCallback } from 'react'
import { API_URL } from '../config'

export interface ValidationIssue {
  severity: string
  code: string
  field: string
  message: string
}

export interface ValidationResult {
  is_valid: boolean
  warnings: ValidationIssue[]
  errors: ValidationIssue[]
  checked_at: string
}

export interface DeviceSummary {
  device_id: string
  device_name: string
  device_type: 'energy_meter' | 'solar_inverter' | 'battery_bms'
  connection_status: 'online' | 'offline' | 'degraded'
  operational_status: string
  is_simulated: boolean
  protocol: string
  last_update: string | null
  error_message: string | null
  validation: ValidationResult | null
}

export interface DeviceManagerStatus {
  status: string
  total_devices: number
  online_devices: number
  offline_devices: number
  faulted_devices: number
  data_source_status: string
  is_simulated: boolean
  last_update: string | null
  devices: DeviceSummary[]
}

export interface SystemSnapshot {
  timestamp: string
  is_simulated: boolean
  data_source_label: string
  validation_passed: boolean
  validation_issues: ValidationIssue[]
  meter: Record<string, unknown>
  solar_inverter: Record<string, unknown>
  battery_bms: Record<string, unknown>
  energy_balance: {
    demand_kw: number
    solar_generation_kw: number
    solar_used_kw: number
    solar_curtailment_kw: number
    battery_charge_kw: number
    battery_discharge_kw: number
    battery_soc_percent: number
    battery_energy_kwh: number
    grid_import_kw: number
    tariff_inr_per_kwh: number
    grid_cost_rate_inr_per_hour: number
    solar_utilization_percent: number
    grid_dependency_percent: number
  }
  device_counts: {
    total: number
    online: number
    offline: number
    faulted: number
  }
}

export interface TwinTrendPoint {
  timestamp: string
  demand_kw: number
  solar_kw: number
  battery_soc_percent: number
  battery_net_kw: number
}

export function useDigitalTwin({
  apiUrl = API_URL,
  pollIntervalMs = 2500,
  maxPoints = 40,
}: {
  apiUrl?: string
  pollIntervalMs?: number
  maxPoints?: number
} = {}) {
  const [status, setStatus] = useState<DeviceManagerStatus | null>(null)
  const [snapshot, setSnapshot] = useState<SystemSnapshot | null>(null)
  const [trend, setTrend] = useState<TwinTrendPoint[]>([])
  const [connected, setConnected] = useState<boolean>(false)
  const [error, setError] = useState<string | null>(null)
  const [isPaused, setIsPaused] = useState<boolean>(false)

  const isUnmountedRef = useRef(false)
  const isPausedRef = useRef(isPaused)

  useEffect(() => {
    isPausedRef.current = isPaused
  }, [isPaused])

  const pollNow = useCallback(
    async (stepSimulation: boolean = true) => {
      try {
        const [snapRes, statusRes] = await Promise.all([
          fetch(`${apiUrl}/devices/system-snapshot?step=${stepSimulation ? 'true' : 'false'}`),
          fetch(`${apiUrl}/devices/status`),
        ])

        if (!snapRes.ok) {
          throw new Error(`Snapshot fetch failed (HTTP ${snapRes.status})`)
        }
        if (!statusRes.ok) {
          throw new Error(`Device status fetch failed (HTTP ${statusRes.status})`)
        }

        const snapData: SystemSnapshot = await snapRes.json()
        const statusData: DeviceManagerStatus = await statusRes.json()

        if (isUnmountedRef.current) return

        setSnapshot(snapData)
        setStatus(statusData)
        setConnected(true)
        setError(null)

        const eb = snapData.energy_balance
        const point: TwinTrendPoint = {
          timestamp: snapData.timestamp,
          demand_kw: Number(eb.demand_kw || 0),
          solar_kw: Number(eb.solar_generation_kw || 0),
          battery_soc_percent: Number(eb.battery_soc_percent || 0),
          battery_net_kw: Number(eb.battery_charge_kw || 0) - Number(eb.battery_discharge_kw || 0),
        }

        setTrend((prev) => {
          if (prev.length > 0 && prev[prev.length - 1].timestamp === point.timestamp) {
            return prev
          }
          const next = [...prev, point]
          return next.length > maxPoints ? next.slice(next.length - maxPoints) : next
        })
      } catch (err) {
        if (isUnmountedRef.current) return
        setConnected(false)
        setError(err instanceof Error ? err.message : 'Unable to reach Digital Twin API')
      }
    },
    [apiUrl, maxPoints]
  )

  useEffect(() => {
    isUnmountedRef.current = false
    const initialTimer = setTimeout(() => {
      if (!isUnmountedRef.current) {
        void pollNow(true)
      }
    }, 0)

    const intervalId = setInterval(() => {
      if (!isUnmountedRef.current && !isPausedRef.current) {
        void pollNow(false)
      }
    }, pollIntervalMs)

    return () => {
      isUnmountedRef.current = true
      clearTimeout(initialTimer)
      clearInterval(intervalId)
    }
  }, [pollNow, pollIntervalMs])

  const togglePause = useCallback(() => {
    setIsPaused((prev) => !prev)
  }, [])

  const refresh = useCallback(() => {
    void pollNow(true)
  }, [pollNow])

  return {
    status,
    snapshot,
    trend,
    connected,
    error,
    isPaused,
    isStale: !connected || isPaused,
    togglePause,
    refresh,
  }
}
