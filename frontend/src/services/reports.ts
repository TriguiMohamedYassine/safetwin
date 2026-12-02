export const SEVERITIES = ['CRITICAL', 'HIGH', 'NORMAL', 'LOW'] as const
export type Severity = typeof SEVERITIES[number]

export const severityMeta: Record<Severity, { label: string; note: string }> = {
  CRITICAL: { label: 'Critical', note: 'P0 · safety risk, act now' },
  HIGH: { label: 'High', note: 'P1 · machine fault, plan soon' },
  NORMAL: { label: 'Normal', note: 'P2 · warning, schedule inspection' },
  LOW: { label: 'Low', note: 'Sensor or badge check' },
}

export const pipelineStages = [
  { role: 'Detector', label: 'Log window' },
  { role: 'Analyzer', label: 'Root cause' },
  { role: 'Remediation', label: 'Remediation' },
  { role: 'Policy', label: 'Policy + twin' },
  { role: 'Planner', label: 'Planner' },
] as const

export type ReportLog = { id: string; timestamp: string; level: string; category: string; message: string; repeat: number; role: 'trigger' | 'abnormal' | 'context' }
export type IncidentReport = {
  id: string; incident_id: string; asset_id: string; severity: Severity; priority: string; status: string
  detected_at: string; title: string; rules: string[]; provider?: string | null
  trigger: { log_id: string; level: string; message: string } | null
  proactive: { alert_id: string; detected_at: string; priority: string; lead_seconds: number; message: string; top_features: string[] } | null
  log_window: { window_seconds: number; start: string; end: string; trigger_log_id: string | null; total_in_window: number
    selected_count: number; filtered_out_count: number; criteria: string[]; logs: ReportLog[] } | null
  rca: { probable_cause: string; confidence: number; evidence_ids: string[] } | null
  remediation: { title: string; action: string; required_skill: string; duration_min: number; work_area: string; depends_on: string[]; safety: string[] }[]
  policy: { passed: boolean; violated_rule_ids: string[] } | null
  twin: { passed: boolean; reasons: string[]; apply_loss_units?: number | null; wait_loss_units?: number | null
    apply_downtime_min?: number | null; wait_downtime_min?: number | null; model?: string
    checks?: { id: string; passed: boolean; message: string }[]
    diagnosis?: { faults: Record<string, number>; fixed_by: Record<string, string | null>; required_skill: string } | null
    after_restart?: { steady_temp_c: number; current_a: number; peak_temp_c: number } | null
    wait_outcome?: { minutes_to_danger: number | null; minutes_to_trip: number | null; peak_temp_c: number } | null } | null
  schedule: { title: string; technician_id: string | null; start: string | null; end: string | null; status: string }[]
  deadline_minutes?: number | null
  stages: Record<string, string>
  failure_reasons: string[]
  generated_at: string
}

const rank = (severity: Severity) => SEVERITIES.indexOf(severity)

/** Most critical first; newest first within the same level. */
export function sortReports<T extends { severity: Severity; detected_at: string }>(reports: T[]): T[] {
  return [...reports].sort((a, b) => rank(a.severity) - rank(b.severity) || Date.parse(b.detected_at) - Date.parse(a.detected_at))
}

export function filterReports<T extends { severity: Severity; asset_id: string }>(reports: T[], severity: Severity | 'all', asset = 'all'): T[] {
  return reports.filter(r => (severity === 'all' || r.severity === severity) && (asset === 'all' || r.asset_id === asset))
}

export function countBySeverity(reports: { severity: Severity }[]): Record<Severity, number> {
  const counts = { CRITICAL: 0, HIGH: 0, NORMAL: 0, LOW: 0 }
  for (const report of reports) counts[report.severity] += 1
  return counts
}

export function stageState(status: string | undefined): 'done' | 'running' | 'failed' | 'waiting' {
  if (status === 'COMPLETED' || status === 'PASSED') return 'done'
  if (status === 'RUNNING') return 'running'
  if (status === 'FAILED') return 'failed'
  return 'waiting'
}

export function reportMarkdown(r: IncidentReport): string {
  const lines = [
    `# Incident report — ${r.asset_id}`,
    '',
    `- Severity: **${severityMeta[r.severity].label}** (${r.priority})`,
    `- Status: ${r.status.replace(/_/g, ' ')}`,
    `- Detected: ${r.detected_at}`,
    `- Summary: ${r.title}`,
  ]
  if (r.proactive) lines.push(`- Early warning: raised ${r.proactive.lead_seconds} s before the incident — ${r.proactive.message}`)
  if (r.log_window) {
    lines.push('', `## 1. Log window (${r.log_window.window_seconds} s)`, '',
      `Kept ${r.log_window.selected_count} of ${r.log_window.total_in_window} logs.`, '',
      ...r.log_window.criteria.map(c => `- ${c}`), '', '| Time | Level | Category | Message |', '|---|---|---|---|',
      ...r.log_window.logs.map(l => `| ${l.timestamp} | ${l.level}${l.role === 'trigger' ? ' (trigger)' : ''} | ${l.category} | ${l.message}${l.repeat > 1 ? ` (×${l.repeat})` : ''} |`))
  }
  lines.push('', '## 2. Root cause analysis', '', r.rca ? `${r.rca.probable_cause} (confidence ${Math.round(r.rca.confidence * 100)}%)` : 'Pending')
  lines.push('', '## 3. Remediation plan', '', ...(r.remediation.length ? r.remediation.map((t, i) =>
    `${i + 1}. ${t.title} — ${t.required_skill}, ${t.duration_min} min, ${t.work_area}${t.depends_on.length ? ` (after: ${t.depends_on.join(', ')})` : ''}`) : ['Pending']))
  lines.push('', '## 4. Policy & digital twin', '',
    `- Policy: ${r.policy ? r.policy.passed ? 'PASS' : `FAIL (${r.policy.violated_rule_ids.join(', ')})` : 'Pending'}`,
    `- Digital twin: ${r.twin ? r.twin.passed ? 'PASS' : `FAIL (${r.twin.reasons.join(', ')})` : 'Pending'}`)
  for (const check of r.twin?.checks ?? []) lines.push(`  - ${check.passed ? '✓' : '✗'} ${check.id}: ${check.message}`)
  if (r.twin?.wait_outcome?.minutes_to_trip != null) lines.push(`- If we wait: the motor trips after ${r.twin.wait_outcome.minutes_to_trip} min (peak ${r.twin.wait_outcome.peak_temp_c} °C)`)
  if (r.twin?.apply_loss_units != null) lines.push(`- Production loss: apply plan ${r.twin.apply_loss_units} units vs wait ${r.twin.wait_loss_units} units`)
  lines.push('', '## 5. Planner schedule', '', ...(r.schedule.length ? r.schedule.map(s =>
    `- ${s.title}: ${s.technician_id ?? 'unassigned'}, ${s.start ?? '—'} → ${s.end ?? '—'} (${s.status.replace(/_/g, ' ')})`) : ['Pending']))
  if (r.failure_reasons.length) lines.push('', `Escalated: ${r.failure_reasons.join(', ')}`)
  lines.push('', `_Generated ${r.generated_at}_`)
  return lines.join('\n')
}
