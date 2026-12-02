import type { IncidentReport } from './reports'

export type RawLog = {
  id: string; timestamp: string; asset_id: string
  level: 'INFO' | 'WARN' | 'ERROR' | 'CRITICAL'
  message: string; raw: Record<string, unknown>
  source_type?: 'machine' | 'worker_badge'; category?: string
}
export type Detection = {
  id: string; timestamp: string; asset_id: string
  kind: 'PREDICTION' | 'INCIDENT'; priority: 'P0' | 'P1' | 'P2'
  status: string; summary: string; evidence_ids: string[]
  analysis?: { probable_cause: string; confidence: number; evidence_ids: string[] } | null
  failure_reasons?: string[]
  generated_by?: string
  policy?: { passed: boolean; violated_rule_ids: string[] } | null
  twin?: { passed: boolean; apply_plan?: { production_loss_units: number }; wait?: { production_loss_units: number } } | null
}
export type ScheduledTask = {
  id: string; incident_id: string; title: string; asset_id: string; priority: string
  status: string; technician_id: string | null; start: string | null; end: string | null
  duration_min: number; required_skill: string; dependencies: string[]; safety_precautions: string[]
  deadline?: string; work_area?: string; completed_at?: string
}
export type AgentStep = { id: string; incident_id: string; system: string; role: string; status: string; timestamp: string; output: Record<string, unknown>; provider: string }
export type ProactiveAlert = {
  id: string; asset_id: string; timestamp: string; priority: string; status: string
  message: string; creates_tasks: false; top_features?: string[]
  outcome?: 'INCIDENT_CONFIRMED'; incident_id?: string; lead_seconds?: number
}
export type MonitorSnapshot = {
  demo?: { enabled: boolean; status: string; generation: string; elapsed_seconds: number; log_interval_seconds: number }
  lstm?: { engine: string; model_version: string; machines: Record<string, { loaded: boolean; last_prediction?: { anomaly_score?: number | null; threshold?: number | null; status?: string; data_quality?: string; timestamp?: string } | null }> }
  timestamp: string; source: 'backend'; ingestion: string; workflow: string; proactive: string
  proactive_alerts: ProactiveAlert[]
  assets: string[]; logs: RawLog[]; detections: Detection[]
  tasks?: ScheduledTask[]; agent_steps?: AgentStep[]; agent_mode?: string
  reports?: IncidentReport[]
  telemetry?: Record<string, { timestamp: string; temperature: number; vibration_rms: number; vibration_peak: number; current: number; voltage: number; ambient_temperature: number; humidity: number; delta_t: number }>
  badges?: { id: string; worker_name?: string; zone?: string; present?: boolean; motion?: string; battery_percent?: number; last_seen?: string }[]
  predictions?: Record<string, { status: string; anomaly_score: number | null; threshold: number | null; data_quality: string; top_features: string[]; rule_triggered: string[] }>
  technicians?: { id: string; name: string; absent: boolean; skills: string[]; qualifications: string[]; shifts: {start:string;end:string}[]; availability: {start:string;end:string}[]; current_tasks: string[] }[]
}
function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}
function strings(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(v => typeof v === 'string')
}
function timestamp(value: unknown): value is string {
  return typeof value === 'string' && Number.isFinite(Date.parse(value))
}
export function parseMonitor(value: unknown): MonitorSnapshot {
  if (!record(value) || value.source !== 'backend' || !timestamp(value.timestamp)
      || !strings(value.assets) || typeof value.ingestion !== 'string'
      || typeof value.workflow !== 'string' || typeof value.proactive !== 'string' || !Array.isArray(value.proactive_alerts)
      || !Array.isArray(value.logs) || !Array.isArray(value.detections)) throw new Error('Invalid monitoring response')
  for (const log of value.logs) {
    if (!record(log) || typeof log.id !== 'string' || !timestamp(log.timestamp)
        || typeof log.asset_id !== 'string' || typeof log.message !== 'string'
        || !['INFO', 'WARN', 'ERROR', 'CRITICAL'].includes(String(log.level)) || !record(log.raw)) throw new Error('Invalid log response')
  }
  for (const detection of value.detections) {
    if (!record(detection) || typeof detection.id !== 'string' || !timestamp(detection.timestamp)
        || typeof detection.asset_id !== 'string' || typeof detection.summary !== 'string'
        || !['PREDICTION', 'INCIDENT'].includes(String(detection.kind))
        || !['P0', 'P1', 'P2'].includes(String(detection.priority))
        || typeof detection.status !== 'string' || !strings(detection.evidence_ids)) throw new Error('Invalid detection response')
  }
  for (const alert of value.proactive_alerts) {
    if (!record(alert) || typeof alert.id !== 'string' || typeof alert.asset_id !== 'string'
        || !timestamp(alert.timestamp) || typeof alert.priority !== 'string' || typeof alert.status !== 'string'
        || typeof alert.message !== 'string' || alert.creates_tasks !== false) throw new Error('Invalid proactive alert response')
  }
  return value as MonitorSnapshot
}
export async function fetchMonitor(baseUrl = '', signal?: AbortSignal): Promise<MonitorSnapshot> {
  const response = await fetch(`${baseUrl.replace(/\/$/, '')}/api/monitor`, { signal, cache: 'no-store' })
  if (!response.ok) throw new Error(`Monitoring unavailable (${response.status})`)
  return parseMonitor(await response.json())
}
export function mergeRecords<T extends { id: string; timestamp: string }>(old: T[], incoming: T[], limit = 500): T[] {
  const byId = new Map(old.map(item => [item.id, item]))
  for (const item of incoming) byId.set(item.id, item)
  return [...byId.values()].sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp)).slice(0, limit)
}

export async function supervisorAction(path: string, token: string, body: unknown = {}): Promise<void> {
  const response = await fetch(`${(import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')}${path}`, {
    method: path.startsWith('/api/technicians/') ? 'PUT' : 'POST',
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error(typeof data.detail === 'string' ? data.detail : `Action failed (${response.status})`)
  }
}
