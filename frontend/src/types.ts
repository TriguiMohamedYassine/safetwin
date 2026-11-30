export type PageId = 'dashboard' | 'logs' | 'alerts' | 'statistics' | 'agents' | 'gantt'
export type Severity = 'INFO' | 'WARN' | 'ERROR' | 'CRITICAL'
export type MachineState = 'Healthy' | 'Warning' | 'Critical' | 'Offline'

export interface Machine {
  id: string
  name: string
  type: string
  state: MachineState
  temperature: number
  vibration: number
  current: number
  trend: number[]
}

export interface Worker {
  id: string
  name: string
  role: string
  status: 'Active' | 'Break' | 'Possible fall'
  zone: string
  battery: number
}

export interface LogEntry {
  id: string
  timestamp: string
  source: string
  level: Severity
  message: string
  data: Record<string, string | number | boolean>
}

export interface Alert {
  id: string
  priority: 'P0' | 'P1' | 'P2'
  type: 'PREDICTION' | 'INCIDENT'
  machine: string
  title: string
  status: 'Open' | 'Investigating' | 'Awaiting approval' | 'Resolved' | 'Rejected'
  created: string
  evidence: string[]
  hypotheses: string[]
  plan: string[]
}

export interface AgentStep {
  id: string
  label: string
  group: 'core' | 'preventive' | 'reactive'
  status: 'idle' | 'running' | 'done' | 'failed'
  output: string
  elapsed: string
}

export interface Task {
  id: string
  name: string
  technician: string
  start: string
  end: string
  progress: number
  priority: 'P0' | 'P1' | 'P2'
  dependencies: string
  skills: string[]
  parts: string[]
  locked?: boolean
}

export interface TrendPoint {
  time: string
  alerts: number
  info: number
  warn: number
  error: number
  critical: number
  lathe: number
  mill: number
  press: number
  temperature: number
  vibration: number
}

export interface SafeTwinState {
  machines: Machine[]
  workers: Worker[]
  logs: LogEntry[]
  alerts: Alert[]
  agentSteps: AgentStep[]
  tasks: Task[]
  trends: TrendPoint[]
  paused: boolean
  agentRunning: boolean
  lastEvent: { id: number; title: string; detail: string; tone: 'green' | 'amber' | 'red' } | null
  metrics: {
    predictions: number
    responseMinutes: number
    downtimeHours: number
    falseAlarms: number
    tokenUsage: number
  }
}

export type SimulationAction = 'anomaly' | 'error' | 'fall' | 'unavailable'
