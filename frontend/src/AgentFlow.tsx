import { Bot, Check, CircleAlert, LoaderCircle, ShieldCheck, Wrench, CalendarRange, ArrowDown, Filter } from 'lucide-react'
import { agentFlow } from './services/agentFlow'
import type { MonitorSnapshot } from './services/monitor'

const icons = [Filter, Bot, Wrench, ShieldCheck, CalendarRange]
const labels: Record<string, string> = { Detector: 'Log window', Analyzer: 'Root cause (RCA)', Remediation: 'Remediation', Policy: 'Policy + digital twin', Planner: 'Planner' }
const descriptions = ['Take the last logs and keep only the relevant ones', 'Find why the fault happened from those logs', 'Break the solution into mini-tasks', 'Check safety policies and simulate the plan on the twin', 'Assign technicians and build Gantt']

export function AgentFlow({ snapshot, connected }: { snapshot: MonitorSnapshot | null; connected: boolean }) {
  const flow = agentFlow(snapshot?.agent_steps ?? [], snapshot?.detections ?? [])
  return <div className="agent-flow">
    <div className="agent-flow-context"><span className={`status-dot ${connected ? 'green' : 'gray'}`}/>{!connected ? 'Offline — animation paused' : flow.incident ? `${flow.incident.asset_id} · ${flow.incident.priority} · ${flow.incident.status.replace(/_/g, ' ')}` : 'Waiting for a maintenance incident'}</div>
    <ol aria-label="Live maintenance agent progress">{flow.stages.map((stage, index) => {
      const Icon = icons[index]
      const working = connected && stage.status === 'RUNNING'
      const done = ['COMPLETED', 'PASSED'].includes(stage.status)
      const failed = ['FAILED', 'INTERRUPTED'].includes(stage.status)
      return <li key={stage.role} className={`agent-node ${working ? 'working' : done ? 'done' : failed ? 'failed' : ''}`}>
        <div className="agent-node-card"><div className="agent-avatar"><Icon size={20}/>{working && <span className="agent-orbit"/>}</div><div className="agent-node-copy"><strong>{labels[stage.role] ?? stage.role}</strong><p>{descriptions[index]}</p></div><span className="agent-node-status">{working ? <LoaderCircle size={14} className="agent-spinner"/> : done ? <Check size={14}/> : failed ? <CircleAlert size={14}/> : null}{!connected && stage.status === 'RUNNING' ? 'Unconfirmed' : working ? 'Working' : stage.status.toLowerCase()}</span></div>
        {index < flow.stages.length - 1 && <div className={`agent-connector ${connected && done ? 'transferred' : ''}`}><ArrowDown size={15}/></div>}
      </li>
    })}</ol>
    <p className="agent-flow-note">Live backend progress. Safety failures return to Remediation. Proposed plans need supervisor approval.</p>
  </div>
}
