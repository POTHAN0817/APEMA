/**
 * Central API configuration for the APEMA React dashboard.
 * Uses Vite environment variable VITE_API_URL when defined,
 * falling back to http://127.0.0.1:8000 for local development.
 */
const rawApiUrl = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

export const API_URL = rawApiUrl.replace(/\/+$/, '')
