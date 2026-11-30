import { AgentFlow } from './AgentFlow'
import { Bell, Bot, ShieldCheck } from 'lucide-react'
import type { MonitorSnapshot } from './services/monitor'

export function ProactiveAlerts({ snapshot, asset }: { snapshot: MonitorSnapshot | null; asset: string }) {
  const alerts = (snapshot?.proactive_alerts ?? []).filter(alert => asset === 'all' || alert.asset_id === asset)
  return <section className="panel"><div className="panel-heading"><div className="panel-title"><Bell size={18}/><h2>Proactive alerts</h2><span className="count">{alerts.filter(a => a.status === 'ACTIVE').length}</span></div><span className="tag neutral">ALERTS ONLY</span></div><div className="detections-body">{alerts.length ? alerts.slice(0, 20).map(alert => <article className="detection" key={alert.id}><div className="detection-meta"><span className="tag green">PROACTIVE</span><span className="priority">{alert.priority}</span><time>{new Date(alert.timestamp).toLocaleTimeString('en-GB')}</time></div><h3>{alert.message}</h3><p>{alert.asset_id} Â· {alert.status.replace(/_/g, ' ')}</p>{alert.top_features?.length ? <p>Contributing signals: {alert.top_features.join(', ')}</p> : null}<p>Notification only. No maintenance tasks created.</p></article>) : <div className="empty-state detection-empty"><div className="empty-icon"><Bell size={23}/></div><h3>No proactive alerts</h3><p>The separate monitor watches for model drift and notifies you. It never calls the maintenance agents.</p></div>}</div></section>
}

export function UnifiedWorkflow({ snapshot, connected }: { snapshot: MonitorSnapshot | null; connected: boolean }) {
  return <section className="panel automation-panel"><div className="panel-heading"><div className="panel-title"><Bot size={18}/><h2>Maintenance multi-agent system</h2></div><span className="tag neutral">{connected ? snapshot?.workflow ?? 'IDLE' : 'OFFLINE'}</span></div><AgentFlow snapshot={snapshot} connected={connected}/></section>
}

