import type { AgentStep, Detection } from './monitor'

export const agentRoles = ['Detector', 'Analyzer', 'Remediation', 'Policy', 'Planner'] as const

export function agentFlow(steps: AgentStep[], incidents: Detection[]) {
  const ordered = steps.filter(s => s.system === 'RESPONSE').slice().reverse().sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp))
  const latestByIncident = new Map<string, AgentStep>()
  for (const step of ordered) latestByIncident.set(step.incident_id, step)
  const running = [...latestByIncident.values()].reverse().find(s => s.status === 'RUNNING'
    && !['ESCALATED', 'RESOLVED', 'REJECTED', 'CLOSED'].includes(incidents.find(i => i.id === s.incident_id)?.status ?? ''))
  const latest = running ?? ordered[ordered.length - 1]
  const incident = incidents.find(i => i.id === latest?.incident_id)
  const history = ordered.filter(s => s.incident_id === latest?.incident_id)
  const stopped = ['ESCALATED', 'RESOLVED', 'REJECTED', 'CLOSED'].includes(incident?.status ?? '')
  return { incident, incidentId: latest?.incident_id, stages: agentRoles.map(role => {
    const step = history.filter(s => s.role === role).pop()
    const status = step?.status === 'RUNNING' && (latest !== step || stopped) ? 'INTERRUPTED' : step?.status ?? 'WAITING'
    return { role, status, step }
  }) }
}
