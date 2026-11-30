import type { AgentStep, Alert, LogEntry, SafeTwinState, SimulationAction, Task } from '../types'

const nowTime = () => new Date().toLocaleTimeString('en-GB', { hour12: false })
const today = new Date().toISOString().slice(0, 10)
const dateOffset = (days: number) => {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return d.toISOString().slice(0, 10)
}
let sequence = 30

const log = (level: LogEntry['level'], source: string, message: string, data = {}): LogEntry => ({
  id: `log-${++sequence}`,
  timestamp: nowTime(),
  source,
  level,
  message,
  data,
})

const initialAgentSteps: AgentStep[] = [
  { id: 'detector', label: 'Detector', group: 'core', status: 'done', output: 'Baseline sensors verified', elapsed: '0.4s' },
  { id: 'orchestrator', label: 'Orchestrator', group: 'core', status: 'done', output: 'System ready', elapsed: '0.2s' },
  { id: 'preventive', label: 'Preventive', group: 'preventive', status: 'idle', output: 'Waiting for prediction', elapsed: '—' },
  { id: 'reactive', label: 'Reactive', group: 'reactive', status: 'idle', output: 'Waiting for incident', elapsed: '—' },
  { id: 'validator', label: 'Safety Validator', group: 'core', status: 'idle', output: 'No plan to validate', elapsed: '—' },
  { id: 'twin', label: 'Digital Twin', group: 'core', status: 'idle', output: 'Workshop synchronized', elapsed: '—' },
  { id: 'scheduler', label: 'Scheduler', group: 'core', status: 'idle', output: 'Schedule stable', elapsed: '—' },
  { id: 'approval', label: 'Human Approval', group: 'core', status: 'idle', output: 'No changes pending', elapsed: '—' },
]

const trends = Array.from({ length: 12 }, (_, index) => ({
  time: `${String(index + 7).padStart(2, '0')}:00`,
  alerts: [1, 0, 2, 1, 3, 1, 2, 4, 2, 3, 2, 3][index],
  info: 15 + (index % 4) * 3,
  warn: 2 + (index % 3),
  error: index % 4 === 0 ? 2 : 1,
  critical: index === 7 ? 1 : 0,
  lathe: 1 + (index % 3),
  mill: index % 2,
  press: index % 4 === 0 ? 1 : 0,
  temperature: 50 + index * 1.35 + (index % 3) * 2,
  vibration: 1.7 + index * 0.09 + (index % 2) * 0.3,
}))

const initialState: SafeTwinState = {
  machines: [
    { id: 'M-01', name: 'CNC Lathe', type: 'Turning cell', state: 'Healthy', temperature: 54.2, vibration: 1.8, current: 12.4, trend: [45, 50, 47, 53, 52, 57, 54] },
    { id: 'M-02', name: 'Vertical Mill', type: 'Milling cell', state: 'Warning', temperature: 68.7, vibration: 3.4, current: 15.8, trend: [52, 54, 58, 56, 62, 65, 69] },
    { id: 'M-03', name: 'Hydraulic Press', type: 'Forming cell', state: 'Healthy', temperature: 47.9, vibration: 1.2, current: 9.7, trend: [42, 45, 44, 48, 46, 49, 48] },
  ],
  workers: [
    { id: 'B-14', name: 'Maya Chen', role: 'Machinist', status: 'Active', zone: 'Zone A · Lathe', battery: 86 },
    { id: 'B-07', name: 'Leo Martins', role: 'Technician', status: 'Active', zone: 'Zone B · Mill', battery: 72 },
    { id: 'B-22', name: 'Ava Brooks', role: 'Supervisor', status: 'Break', zone: 'Break room', battery: 94 },
  ],
  logs: [
    log('INFO', 'digital-twin', 'Workshop state synchronized', { latency_ms: 42, machines: 3 }),
    log('WARN', 'sensor/M-02', 'Vibration approaching warning threshold', { value: 3.4, threshold: 3.5 }),
    log('INFO', 'badge/B-07', 'Motion heartbeat received', { battery: 72, zone: 'B' }),
    log('INFO', 'scheduler', 'Maintenance plan checked; no conflicts', { tasks: 5 }),
    log('INFO', 'sensor/M-01', 'Temperature within normal range', { value: 54.2 }),
    log('ERROR', 'gateway', 'Transient sensor packet loss recovered', { lost_packets: 2 }),
  ],
  alerts: [
    {
      id: 'ALT-1042', priority: 'P1', type: 'PREDICTION', machine: 'M-02', title: 'Bearing wear likely within 36h',
      status: 'Awaiting approval', created: '10:42', evidence: ['Vibration +22% over 4 hours', 'Bearing band energy at 3.4 mm/s', 'Temperature drift +6.2 °C'],
      hypotheses: ['Spindle bearing lubrication degraded (76%)', 'Tool imbalance (18%)'], plan: ['Inspect spindle housing', 'Apply grade-2 lubricant', 'Run 10-minute verification cycle'],
    },
    {
      id: 'ALT-1038', priority: 'P2', type: 'PREDICTION', machine: 'M-01', title: 'Coolant pressure drift',
      status: 'Investigating', created: '09:18', evidence: ['Pressure variance +8%'], hypotheses: ['Filter approaching service interval'], plan: ['Inspect filter at shift change'],
    },
    {
      id: 'ALT-1031', priority: 'P2', type: 'INCIDENT', machine: 'M-03', title: 'Guard open during idle cycle',
      status: 'Resolved', created: 'Yesterday', evidence: ['Guard interlock open 12s'], hypotheses: ['Operator setup procedure'], plan: ['Operator acknowledged local warning'],
    },
  ],
  agentSteps: initialAgentSteps,
  tasks: [
    { id: 'T-101', name: 'Spindle lubrication', technician: 'Leo Martins', start: today, end: dateOffset(1), progress: 35, priority: 'P1', dependencies: '', skills: ['Mechanical'], parts: ['Grade-2 grease'], locked: true },
    { id: 'T-102', name: 'Coolant filter check', technician: 'Maya Chen', start: dateOffset(1), end: dateOffset(2), progress: 0, priority: 'P2', dependencies: 'T-101', skills: ['Fluid systems'], parts: ['Filter C-14'] },
    { id: 'T-103', name: 'Press guard inspection', technician: 'Sam Reed', start: dateOffset(1), end: dateOffset(3), progress: 0, priority: 'P2', dependencies: '', skills: ['Safety'], parts: [] },
    { id: 'T-104', name: 'Mill alignment test', technician: 'Leo Martins', start: dateOffset(3), end: dateOffset(4), progress: 0, priority: 'P1', dependencies: 'T-101', skills: ['Calibration'], parts: ['Dial indicator'] },
    { id: 'T-105', name: 'Monthly badge test', technician: 'Sam Reed', start: dateOffset(4), end: dateOffset(5), progress: 0, priority: 'P2', dependencies: 'T-103', skills: ['Safety'], parts: [] },
  ],
  trends,
  paused: false,
  agentRunning: false,
  lastEvent: null,
  metrics: { predictions: 7, responseMinutes: 3.8, downtimeHours: 1.2, falseAlarms: 2.1, tokenUsage: 18420 },
}

let state = initialState
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((listener) => listener())
const setState = (next: SafeTwinState) => { state = next; emit() }
const event = (title: string, detail: string, tone: 'green' | 'amber' | 'red') => ({ id: Date.now(), title, detail, tone })

const runWorkflow = (branch: 'preventive' | 'reactive', failed = false) => {
  const order = ['detector', 'orchestrator', branch, 'validator', 'twin', 'scheduler', 'approval']
  state = {
    ...state,
    agentRunning: true,
    agentSteps: state.agentSteps.map((step) => ({
      ...step,
      status: order.includes(step.id) ? (step.id === 'detector' ? 'running' : 'idle') : step.status,
      output: order.includes(step.id) ? 'Queued' : step.output,
      elapsed: order.includes(step.id) ? '—' : step.elapsed,
    })),
  }
  emit()
  order.forEach((id, index) => {
    window.setTimeout(() => {
      const isFailure = failed && id === 'validator'
      state = {
        ...state,
        agentRunning: index < order.length - 1 && !isFailure,
        agentSteps: state.agentSteps.map((step) => {
          if (step.id === id) return { ...step, status: isFailure ? 'failed' : 'done', output: isFailure ? 'Plan blocked: unsafe isolation sequence' : outputs[id], elapsed: `${(0.3 + index * 0.4).toFixed(1)}s` }
          if (step.id === order[index + 1] && !isFailure) return { ...step, status: 'running', output: 'Processing live context…' }
          return step
        }),
      }
      emit()
    }, 650 * (index + 1))
  })
}

const outputs: Record<string, string> = {
  detector: 'Event signature classified with 94% confidence',
  orchestrator: 'Context enriched; workflow dispatched',
  preventive: 'Maintenance window and parts identified',
  reactive: 'Area isolated; response protocol generated',
  validator: 'Plan satisfies lockout and access constraints',
  twin: 'Proposed state simulated successfully',
  scheduler: 'Schedule revision prepared for review',
  approval: 'Human decision requested',
}

export const simulatedDataService = {
  subscribe(listener: () => void) { listeners.add(listener); return () => listeners.delete(listener) },
  getSnapshot() { return state },
  togglePause() { setState({ ...state, paused: !state.paused }) },
  approveAlert(id: string, approved: boolean) {
    const alert = state.alerts.find((item) => item.id === id)
    if (!alert) return
    setState({
      ...state,
      alerts: state.alerts.map((item) => item.id === id ? { ...item, status: approved ? 'Resolved' : 'Rejected' } : item),
      logs: [log('INFO', 'human-approval', `${alert.id} ${approved ? 'approved' : 'rejected'} by supervisor`, { alert_id: id }), ...state.logs],
      lastEvent: event(approved ? 'Plan approved' : 'Plan rejected', `${alert.id} · ${alert.machine}`, approved ? 'green' : 'amber'),
    })
  },
  simulate(action: SimulationAction) {
    const id = `ALT-${1043 + sequence}`
    if (action === 'fall') {
      const alert: Alert = { id, priority: 'P0', type: 'INCIDENT', machine: 'Badge B-14', title: 'Possible worker fall detected', status: 'Open', created: nowTime(), evidence: ['Rapid downward acceleration', 'No movement for 8 seconds'], hypotheses: ['Possible fall near CNC Lathe'], plan: ['Stop M-01 locally', 'Dispatch floor supervisor', 'Confirm worker condition'] }
      setState({ ...state, workers: state.workers.map((w) => w.id === 'B-14' ? { ...w, status: 'Possible fall' } : w), machines: state.machines.map((m) => m.id === 'M-01' ? { ...m, state: 'Offline' } : m), alerts: [alert, ...state.alerts], logs: [log('CRITICAL', 'badge/B-14', 'Possible fall — local stop issued immediately', { zone: 'A', waiting_for_agents: false }), ...state.logs], lastEvent: event('Immediate worker alert', 'Possible fall · Zone A', 'red'), metrics: { ...state.metrics, responseMinutes: 0.4 } })
      return
    }
    if (action === 'unavailable') {
      const urgent: Task = { id: `T-${200 + sequence}`, name: 'Urgent mill bearing inspection', technician: 'Sam Reed', start: today, end: dateOffset(1), progress: 0, priority: 'P0', dependencies: '', skills: ['Mechanical'], parts: ['Bearing kit'] }
      setState({ ...state, tasks: [...state.tasks.map((t) => t.progress > 0 ? t : { ...t, start: dateOffset(2), end: dateOffset(4) }), urgent], logs: [log('WARN', 'scheduler', 'Leo Martins unavailable; movable work recalculated', { protected_in_progress: true }), ...state.logs], lastEvent: event('Schedule recalculated', 'Technician unavailable · approval needed', 'amber') })
      runWorkflow('preventive')
      return
    }
    const isError = action === 'error'
    const alert: Alert = { id, priority: isError ? 'P0' : 'P1', type: isError ? 'INCIDENT' : 'PREDICTION', machine: 'M-02', title: isError ? 'Spindle overtemperature trip' : 'Abnormal spindle vibration', status: 'Awaiting approval', created: nowTime(), evidence: [isError ? 'Temperature exceeded 85 °C' : 'Vibration exceeded 3.5 mm/s', 'Current draw trending upward'], hypotheses: [isError ? 'Bearing seizure risk (82%)' : 'Bearing lubrication degradation (76%)'], plan: ['Isolate M-02', 'Inspect spindle bearing', 'Run verification cycle'] }
    setState({ ...state, machines: state.machines.map((m) => m.id === 'M-02' ? { ...m, state: isError ? 'Critical' : 'Warning', temperature: isError ? 88.4 : 72.6, vibration: isError ? 5.7 : 4.2, trend: [...m.trend.slice(1), isError ? 88 : 73] } : m), alerts: [alert, ...state.alerts], logs: [log(isError ? 'ERROR' : 'WARN', 'sensor/M-02', alert.title, { machine: 'M-02', confidence: 0.94 }), ...state.logs], lastEvent: event(isError ? 'Critical incident detected' : 'Anomaly detected', `${alert.title} · M-02`, isError ? 'red' : 'amber'), metrics: { ...state.metrics, predictions: state.metrics.predictions + (isError ? 0 : 1), tokenUsage: state.metrics.tokenUsage + 1260 } })
    runWorkflow(isError ? 'reactive' : 'preventive', isError)
  },
  tick() {
    if (state.paused) return
    const machines = state.machines.map((machine, i) => {
      const delta = Math.sin(Date.now() / 2800 + i) * 0.35
      return { ...machine, temperature: Number((machine.temperature + delta).toFixed(1)), trend: [...machine.trend.slice(1), Number((machine.temperature + delta).toFixed(1))] }
    })
    setState({ ...state, machines })
  },
}

window.setInterval(() => simulatedDataService.tick(), 3000)
