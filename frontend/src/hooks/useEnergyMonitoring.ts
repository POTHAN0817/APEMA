import { useState, useEffect, useRef, useCallback } from 'react'
import { API_URL } from '../config'

export interface EnergyReading {
  timestamp: string
  demand_kw: number
  solar_generation_kw: number
  battery_charge_kw: number
  battery_discharge_kw: number
  battery_soc_percent: number
  battery_energy_kwh: number
  grid_import_kw: number
  solar_used_kw?: number
  solar_curtailment_kw?: number
  tariff_inr_per_kwh: number
  grid_cost_rate_inr_per_hour: number
  solar_utilization_percent: number
  grid_dependency_percent: number
  is_simulated: boolean
}

export interface MonitoringStatus {
  status: string
  data_source_type: string
  last_update: string | null
  is_simulated: boolean
  total_readings: number
  active_subscribers: number
  update_interval_seconds: number
}

interface UseEnergyMonitoringOptions {
  apiUrl?: string
  maxHistory?: number
  autoConnect?: boolean
}

export function useEnergyMonitoring({
  apiUrl = API_URL,
  maxHistory = 60,
  autoConnect = true,
}: UseEnergyMonitoringOptions = {}) {
  const [latestReading, setLatestReading] = useState<EnergyReading | null>(null)
  const [history, setHistory] = useState<EnergyReading[]>([])
  const [connectionStatus, setConnectionStatus] = useState<
    'connected' | 'connecting' | 'disconnected' | 'error'
  >('disconnected')
  const [error, setError] = useState<string | null>(null)
  const [isPaused, setIsPaused] = useState<boolean>(false)
  const [statusInfo, setStatusInfo] = useState<MonitoringStatus | null>(null)
  const [samplesReceived, setSamplesReceived] = useState<number>(0)

  const socketRef = useRef<WebSocket | null>(null)
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const heartbeatIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const isUnmountedRef = useRef<boolean>(false)
  const isPausedRef = useRef<boolean>(isPaused)
  const connectRef = useRef<(() => void) | null>(null)

  useEffect(() => {
    isPausedRef.current = isPaused
  }, [isPaused])

  // Derive WebSocket URL from apiUrl
  const getWebSocketUrl = useCallback(() => {
    try {
      const url = new URL(apiUrl)
      const protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
      return `${protocol}//${url.host}/ws/monitoring`
    } catch {
      return 'ws://127.0.0.1:8000/ws/monitoring'
    }
  }, [apiUrl])

  // Initial fetch of recent history and status via HTTP
  const fetchInitialData = useCallback(async () => {
    try {
      const [historyRes, statusRes] = await Promise.all([
        fetch(`${apiUrl}/monitoring/history?limit=${maxHistory}`),
        fetch(`${apiUrl}/monitoring/status`),
      ])

      if (historyRes.ok) {
        const historyData = await historyRes.json()
        if (historyData.readings && Array.isArray(historyData.readings)) {
          const restReadings: EnergyReading[] = historyData.readings
          setHistory((prev) => {
            if (prev.length === 0) return restReadings
            // Merge deduplicating by timestamp while preserving chronological order
            const seen = new Set(restReadings.map((r) => r.timestamp))
            const merged = [...restReadings, ...prev.filter((r) => !seen.has(r.timestamp))]
            return merged.length > maxHistory
              ? merged.slice(merged.length - maxHistory)
              : merged
          })
          if (restReadings.length > 0) {
            setLatestReading((prev) => prev ?? restReadings[restReadings.length - 1])
          }
        }
      } else {
        setError(`Failed to fetch telemetry history (HTTP ${historyRes.status})`)
      }

      if (statusRes.ok) {
        const statusData: MonitoringStatus = await statusRes.json()
        setStatusInfo(statusData)
        setSamplesReceived((prev) => Math.max(prev, statusData.total_readings || 0))
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? `Backend monitoring unreachable: ${err.message}`
          : 'Backend monitoring service unreachable'
      )
    }
  }, [apiUrl, maxHistory])

  const clearTimers = useCallback(() => {
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current)
      reconnectTimeoutRef.current = null
    }
    if (heartbeatIntervalRef.current) {
      clearInterval(heartbeatIntervalRef.current)
      heartbeatIntervalRef.current = null
    }
  }, [])

  // Connect WebSocket
  const connect = useCallback(() => {
    if (isUnmountedRef.current) return

    clearTimers()

    if (socketRef.current) {
      const oldSocket = socketRef.current
      socketRef.current = null
      oldSocket.onclose = null
      oldSocket.onerror = null
      oldSocket.close()
    }

    setConnectionStatus('connecting')
    setError(null)

    const wsUrl = getWebSocketUrl()
    try {
      const socket = new WebSocket(wsUrl)
      socketRef.current = socket

      socket.onopen = () => {
        if (isUnmountedRef.current) {
          socket.close()
          return
        }
        setConnectionStatus('connected')
        setError(null)

        // Periodically send heartbeat ping to detect silent socket drops
        heartbeatIntervalRef.current = setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) {
            try {
              socket.send('ping')
            } catch {
              // Ignored; onclose/onerror handles teardown
            }
          }
        }, 15000)
      }

      socket.onmessage = (event) => {
        if (isUnmountedRef.current) return
        try {
          const payload = JSON.parse(event.data)
          // Ignore heartbeat control responses
          if (payload && payload.type === 'pong') {
            return
          }
          const reading = payload as EnergyReading
          if (typeof reading.demand_kw !== 'number') {
            return
          }

          if (!isPausedRef.current) {
            setLatestReading(reading)
            setSamplesReceived((prev) => prev + 1)
            setHistory((prev) => {
              if (prev.length > 0 && prev[prev.length - 1].timestamp === reading.timestamp) {
                return prev
              }
              const updated = [...prev, reading]
              return updated.length > maxHistory
                ? updated.slice(updated.length - maxHistory)
                : updated
            })
          }
        } catch (parseErr) {
          console.error('Failed to parse monitoring telemetry message:', parseErr)
        }
      }

      socket.onerror = () => {
        if (isUnmountedRef.current) return
        setConnectionStatus('error')
        setError('WebSocket connection error — verify FastAPI backend is running')
      }

      socket.onclose = () => {
        if (heartbeatIntervalRef.current) {
          clearInterval(heartbeatIntervalRef.current)
          heartbeatIntervalRef.current = null
        }
        if (socketRef.current === socket) {
          socketRef.current = null
        }
        if (isUnmountedRef.current) return

        setConnectionStatus('disconnected')

        // Auto reconnect after 3 seconds only while mounted
        if (autoConnect) {
          reconnectTimeoutRef.current = setTimeout(() => {
            if (!isUnmountedRef.current) {
              connectRef.current?.()
            }
          }, 3000)
        }
      }
    } catch (wsErr) {
      setConnectionStatus('error')
      setError(wsErr instanceof Error ? wsErr.message : String(wsErr))
    }
  }, [getWebSocketUrl, autoConnect, maxHistory, clearTimers])

  useEffect(() => {
    connectRef.current = connect
  }, [connect])

  // Manual reconnect
  const reconnect = useCallback(() => {
    clearTimers()
    void fetchInitialData()
    connect()
  }, [clearTimers, fetchInitialData, connect])

  // Toggle pause
  const togglePause = useCallback(() => {
    setIsPaused((prev) => !prev)
  }, [])

  // Clear history
  const clearHistory = useCallback(() => {
    setHistory([])
  }, [])

  useEffect(() => {
    isUnmountedRef.current = false
    const startTimer = setTimeout(() => {
      if (isUnmountedRef.current) return
      void fetchInitialData()
      if (autoConnect) {
        connect()
      }
    }, 0)

    return () => {
      isUnmountedRef.current = true
      clearTimeout(startTimer)
      clearTimers()
      if (socketRef.current) {
        const s = socketRef.current
        socketRef.current = null
        s.onclose = null
        s.onerror = null
        s.close()
      }
    }
  }, [fetchInitialData, connect, autoConnect, clearTimers])

  // Stale indicator prevents old cached telemetry from appearing as live
  const isStale = connectionStatus !== 'connected' || isPaused

  return {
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
    clearHistory,
  }
}
