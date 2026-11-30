import { activeGanttTasks } from './services/tasks'
import { useState } from 'react'
import { Bot, CalendarRange, Check, ShieldCheck, Users, X } from 'lucide-react'
import { supervisorAction, type MonitorSnapshot, type ScheduledTask } from './services/monitor'

const clock = (value: string) => new Date(value).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })

export function PipelinePanels({ snapshot, onChange }: { snapshot: MonitorSnapshot | null; onChange: () => void }) {
  const [token, setToken] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function action(path: string, body: unknown = {}) {
    setBusy(true)
    setError('')
    try { await supervisorAction(path, token, body); onChange() }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Action failed') }
    finally { setBusy(false) }
  }
  const incidents = [...(snapshot?.detections ?? [])].sort((a, b) => a.priority.localeCompare(b.priority) || b.timestamp.localeCompare(a.timestamp))
  const steps = snapshot?.agent_steps ?? []
  return <div className="pipeline-panels">
    <section className="panel">
      <div className="panel-heading"><div className="panel-title"><Bot size={18}/><h2>Agent activity</h2></div><span className="tag neutral">{snapshot?.agent_mode === 'demo' ? 'OFFLINE DEMO · NO LLM' : 'GROQ · ONE MAINTENANCE SYSTEM'}</span></div>
      <div className="agent-feed">{steps.length ? steps.slice(0, 20).map(step => <details key={step.id} className="agent-step"><summary><span className={`tag ${step.status === 'FAILED' ? 'red' : 'green'}`}>{step.status}</span><strong>{'Maintenance'} / {step.role}</strong><time>{clock(step.timestamp)}</time></summary><pre>{JSON.stringify(step.output, null, 2)}</pre></details>) : <div className="empty-state"><h3>Workers are waiting for a detection</h3><p>Analysis, remediation and validation steps appear here automatically.</p></div>}</div>
    </section>
    <section className="panel">
      <div className="panel-heading"><div className="panel-title"><ShieldCheck size={18}/><h2>Plans & supervisor approval</h2></div><label className="token-field">Supervisor token<input type="password" autoComplete="off" value={token} onChange={event => setToken(event.target.value)} placeholder="If configured"/></label></div>
      {error && <p role="alert" className="action-error">{error}</p>}
      <div className="plans-list">{incidents.length ? incidents.map(incident => <article className="plan-card" key={incident.id}><div className="plan-heading"><strong>{incident.priority} · {incident.asset_id}</strong><span className="tag neutral">{incident.status.replace(/_/g, ' ')}</span></div><p>{incident.summary}</p>{incident.analysis && <p>Cause: {incident.analysis.probable_cause} · Confidence {Math.round(incident.analysis.confidence * 100)}%</p>}<div className="plan-checks"><span>Policy: {incident.policy ? incident.policy.passed ? 'PASS' : `FAIL ${incident.policy.violated_rule_ids.join(', ')}` : 'Pending'}</span><span>Twin: {incident.twin ? incident.twin.passed ? 'PASS' : 'FAIL' : 'Pending'}</span>{incident.generated_by && <span>Provider: {incident.generated_by}</span>}</div>{incident.twin?.apply_plan && incident.twin.wait && <p>Twin production loss: apply {incident.twin.apply_plan.production_loss_units} units / wait {incident.twin.wait.production_loss_units} units.</p>}{incident.failure_reasons?.length ? <p className="action-error">Escalated: {incident.failure_reasons.join(', ')}</p> : null}{incident.status === 'AWAITING_APPROVAL' && <div className="approval-actions"><button disabled={busy} onClick={() => action(`/api/incidents/${incident.id}/approve`, {reason:'Supervisor approved in monitor'})}><Check size={14}/>Approve plan</button><button disabled={busy} onClick={() => action(`/api/incidents/${incident.id}/reject`, {reason:'Supervisor rejected in monitor'})}><X size={14}/>Reject</button></div>}</article>) : <div className="empty-state"><h3>No plans yet</h3><p>Plans are proposed only after policy and twin validation.</p></div>}</div>
    </section>
    <section className="panel schedule-panel"><div className="panel-heading"><div className="panel-title"><CalendarRange size={18}/><h2>Maintenance Gantt</h2></div><span className="tag neutral">PROPOSED ≠ SCHEDULED</span></div><Gantt tasks={snapshot?.tasks ?? []} busy={busy} action={action}/><details className="completed-history"><summary>Completed tasks ({snapshot?.tasks?.filter(task => task.status === 'COMPLETED').length ?? 0})</summary>{snapshot?.tasks?.filter(task => task.status === 'COMPLETED').map(task => <p key={task.id}><Check size={13}/>{task.title} · {task.technician_id} · {task.completed_at ? clock(task.completed_at) : 'Completed'}</p>)}</details></section>
    <section className="panel"><div className="panel-heading"><div className="panel-title"><Users size={18}/><h2>Technicians</h2></div></div><div className="technician-list">{snapshot?.technicians?.map(technician => <div key={technician.id}><div><strong>{technician.name}</strong><p>{technician.skills.join(' · ')} · {technician.current_tasks.length} in progress</p></div><button disabled={busy} onClick={() => action(`/api/technicians/${technician.id}`, {...technician, absent: !technician.absent})}>{technician.absent ? 'Mark available' : 'Mark absent'}</button></div>)}</div></section>
  </div>
}

function Gantt({ tasks, busy, action }: { tasks: ScheduledTask[]; busy: boolean; action: (path: string) => Promise<void> }) {
  const visible = activeGanttTasks(tasks)
  const placed = visible.filter(t => t.start && t.end)
  const begin = Math.min(...placed.map(t => Date.parse(t.start!)))
  const end = Math.max(...placed.map(t => Date.parse(t.end!)))
  const span = Math.max(end - begin, 60 * 60 * 1000)
  if (!visible.length) return <div className="empty-state"><h3>No scheduled work yet</h3><p>The scheduler assigns qualified technicians and proposes conflict-free task times.</p></div>
  return <div className="gantt-scroll"><div className="gantt-grid gantt-axis"><span>Task / technician</span><div>{Array.from({length:5}, (_, i) => <span key={i}>{clock(new Date((Number.isFinite(begin) ? begin : Date.now()) + span * i / 4).toISOString())}</span>)}</div><span>Status / action</span></div>{visible.map(task => <div className="gantt-grid gantt-row" key={task.id}><div className="gantt-label"><strong>{task.title}</strong><span>{task.asset_id} · {task.technician_id ?? 'Unassigned'} · {task.duration_min} min</span><span>{task.required_skill} · {task.dependencies.length} dependencies · {task.work_area ?? 'asset'}</span>{task.deadline && <span>Mission deadline: {clock(task.deadline)}</span>}</div><div className="gantt-track">{task.start && task.end && <div className={`gantt-bar ${task.priority.toLowerCase()} ${task.status.toLowerCase()}`} title={`${clock(task.start)}–${clock(task.end)} ${task.status}`} style={{left:`${(Date.parse(task.start)-begin)/span*100}%`, width:`${Math.max(2,(Date.parse(task.end)-Date.parse(task.start))/span*100)}%`}}>{task.priority}</div>}</div><div className="task-action"><span>{task.status.replace(/_/g, ' ')}</span>{task.status === 'SCHEDULED' && <button disabled={busy} onClick={() => action(`/api/tasks/${task.id}/start`)}>Start</button>}{['SCHEDULED', 'IN_PROGRESS'].includes(task.status) && <button title="Complete this approved task; prerequisites must be finished" disabled={busy || task.dependencies.some(id => tasks.find(other => other.id === id)?.status !== 'COMPLETED')} onClick={() => action(`/api/tasks/${task.id}/complete`)}>Mark complete</button>}</div></div>)}</div>
}
