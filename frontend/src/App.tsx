import { ProactiveAlerts, UnifiedWorkflow } from './ProactiveAlerts'
import { DemoControls } from './DemoControls'
import { WorkerBadges } from './WorkerBadges'
import { PipelinePanels } from './PipelinePanels'
import { IncidentReports } from './IncidentReports'
import { DigitalTwin } from './DigitalTwin'
import './reports.css'
import './twin.css'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Activity, ArrowDownLeft, ArrowUpRight, ChevronDown, ChevronRight, CirclePause, CirclePlay, Clock3, Radio, Search, ShieldCheck, Terminal, Wifi, WifiOff, Zap } from 'lucide-react'
import { fetchMonitor, mergeRecords, type Detection, type MonitorSnapshot, type RawLog } from './services/monitor'

const time = (value: string) => new Date(value).toLocaleTimeString('en-GB', { hour12: false })

function App() {
  const [snapshot, setSnapshot] = useState<MonitorSnapshot | null>(null)
  const [logs, setLogs] = useState<RawLog[]>([])
  const [detections, setDetections] = useState<Detection[]>([])
  const [error, setError] = useState<string | null>(null)
  const [lastSeen, setLastSeen] = useState<string | null>(null)
  const [paused, setPaused] = useState(false)
  const [frozenLogs, setFrozenLogs] = useState<RawLog[]>([])
  const [query, setQuery] = useState('')
  const [asset, setAsset] = useState('all')
  const [level, setLevel] = useState('all')
  const [category, setCategory] = useState('all')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [retry, setRetry] = useState(0)
  const generation = useRef<string | undefined>(undefined)

  useEffect(() => {
    let disposed = false
    let inFlight = false
    let controller: AbortController | undefined
    async function poll() {
      if (inFlight) return
      inFlight = true
      controller = new AbortController()
      const request = controller
      const timeout = setTimeout(() => request.abort(), 4500)
      try {
        const next = await fetchMonitor(import.meta.env.VITE_API_BASE_URL || '', request.signal)
        if (disposed) return
        setSnapshot(next)
        const reset = generation.current !== next.demo?.generation
        generation.current = next.demo?.generation
        setLogs(previous => reset ? next.logs : mergeRecords(previous, next.logs))
        if (reset) { setFrozenLogs([]); setPaused(false); setExpanded(null) }
        setDetections(next.detections)
        setLastSeen(next.timestamp)
        setError(null)
      } catch (reason) {
        if (!disposed) setError(reason instanceof Error ? reason.message : 'Backend unavailable')
      } finally {
        clearTimeout(timeout)
        inFlight = false
      }
    }
    void poll()
    const interval = setInterval(() => { void poll() }, 1000)
    return () => { disposed = true; clearInterval(interval); controller?.abort() }
  }, [retry])

  const visibleLogs = useMemo(() => (paused ? frozenLogs : logs).filter(log =>
    (asset === 'all' || log.asset_id === asset) && (level === 'all' || log.level === level) && (category === 'all' || (log.category ?? 'machine_state') === category)
    && `${log.message} ${log.asset_id} ${JSON.stringify(log.raw)}`.toLowerCase().includes(query.toLowerCase()),
  ), [paused, frozenLogs, logs, asset, level, category, query])
  const visibleDetections = detections.filter(d => asset === 'all' || d.asset_id === asset)
    .sort((a, b) => a.priority.localeCompare(b.priority) || Date.parse(b.timestamp) - Date.parse(a.timestamp))
  const connected = !!snapshot && !error
  const assets = snapshot?.assets ?? ['MOTOR_001', 'MOTOR_002', 'MOTOR_003']
  const active = detections.filter(d => !['RESOLVED', 'REJECTED', 'CLOSED'].includes(d.status.toUpperCase()))
  function togglePause() {
    if (!paused) setFrozenLogs(logs)
    setPaused(!paused)
  }

  return <div className="monitor-app">
    <header className="topbar">
      <a href="#" className="brand" aria-label="SafeTwin home"><span className="brand-icon"><ShieldCheck size={23}/></span><span>SafeTwin<span className="brand-divider">/</span><span className="brand-subtitle">Operations</span></span></a>
      <div className="connection"><span className={`status-dot ${connected ? 'green' : 'gray'}`}/>{connected ? 'Backend connected' : error ? 'Backend offline' : 'Connecting…'}<span className="local-label">LOCAL WORKSPACE</span></div>
    </header>
    <main className="workspace">
      <div className="page-heading"><div><p className="eyebrow">WORKSHOP MONITOR</p><h1>One view. Every event.</h1><p className="intro">Raw logs, detections and system activity in one place.</p></div><div className="refresh-note"><Clock3 size={15}/><div><strong>Refreshes every second</strong><span>{lastSeen ? `Last received ${time(lastSeen)}` : 'Waiting for the backend'}</span></div></div></div>
      {error && <div className="notice error" role="alert"><WifiOff size={18}/><div><strong>Connection lost</strong><p>{error}. {lastSeen ? 'Showing the last received data.' : 'No data has been received.'}</p></div><button onClick={() => setRetry(value => value + 1)}>Reconnect</button></div>}
      {connected && snapshot?.ingestion !== 'connected' && snapshot?.ingestion !== 'simulated' && <div className="notice"><Radio size={18}/><div><strong>Waiting for machine data</strong><p>The API is connected. No current input. Start the simulator or connect the contract-validated MQTT gateway.</p></div><span className="tag neutral">SETUP PENDING</span></div>}
      <div className="notice"><Radio size={18}/><div><strong>{snapshot?.ingestion === 'simulated' ? `Simulated logs streaming · 3 machines + ${snapshot?.badges?.length || 6} worker badges · one raw log every 1 second` : 'Fake log source'}</strong><p>Demo messages are sent over HTTP to the backend. Telemetry runs through the anomaly detector; faults automatically enter the agent queues.</p></div><span className="tag neutral">SIMULATED DATA</span></div><section className="summary-grid" aria-label="Monitoring summary">
        <Summary icon={<Terminal size={18}/>} label="Raw logs" value={String(logs.length)} note="Records received · last 500"/>
        <Summary icon={<Activity size={18}/>} label="Proactive alerts" value={String(snapshot?.proactive_alerts.filter(a => a.status === 'ACTIVE').length ?? 0)} note="Notifications only · no tasks"/>
        <Summary icon={<Zap size={18}/>} label="Maintenance incidents" value={String(detections.filter(d => d.kind === 'INCIDENT').length)} note="One multi-agent workflow"/>
        <Summary icon={<ShieldCheck size={18}/>} label="Active events" value={String(active.length)} note="Across all machines"/>
      </section>
      <DemoControls snapshot={snapshot} connected={connected} onChange={() => setRetry(value => value + 1)}/>
      <DigitalTwin snapshot={snapshot}/>
      <div className="content-grid">
        <section className="panel log-panel" aria-labelledby="logs-title">
          <div className="panel-heading"><div className="panel-title"><Terminal size={18}/><h2 id="logs-title">Raw log stream</h2><span className="count">{visibleLogs.length}</span></div><button className={`control-button ${paused ? 'paused' : ''}`} onClick={togglePause}>{paused ? <CirclePlay size={15}/> : <CirclePause size={15}/>}{paused ? 'Resume display' : 'Pause display'}</button></div>
          <div className="filters"><label className="search-box"><Search size={15}/><input aria-label="Search logs" placeholder="Search logs or raw data…" value={query} onChange={event => setQuery(event.target.value)}/></label><select aria-label="Filter by source" value={asset} onChange={event => setAsset(event.target.value)}><option value="all">All sources</option>{assets.map(id => <option key={id}>{id}</option>)}</select><select aria-label="Filter by severity" value={level} onChange={event => setLevel(event.target.value)}><option value="all">All levels</option>{['INFO', 'WARN', 'ERROR', 'CRITICAL'].map(item => <option key={item}>{item}</option>)}</select><select aria-label="Filter by log type" value={category} onChange={event => setCategory(event.target.value)}><option value="all">All log types</option>{['temperature','vibration','electrical','machine_state','presence','motion','fall','battery'].map(type => <option key={type} value={type}>{type.replace(/_/g, ' ')}</option>)}</select></div>
          {paused && <div className="pause-note">Display paused. New logs continue to arrive in the background.</div>}
          <div className="log-table-wrap"><table className="log-table"><thead><tr><th>TIME</th><th>LEVEL</th><th>SOURCE / MESSAGE</th><th><span className="sr-only">Raw payload</span></th></tr></thead><tbody>{visibleLogs.map(log => <LogRow key={log.id} log={log} expanded={expanded === log.id} onToggle={() => setExpanded(expanded === log.id ? null : log.id)}/>)}</tbody></table>
            {!visibleLogs.length && <div className="empty-state logs-empty"><div className="empty-icon"><Terminal size={26}/></div><h3>{logs.length ? 'No matching logs' : 'Listening for the first log'}</h3><p>{logs.length ? 'Try a different machine, severity or search.' : 'Raw machine messages will appear here as soon as the gateway is connected.'}</p><span className="listening"><span className="status-dot gray"/>{connected ? 'Polling backend every 1 second' : 'Waiting for backend connection'}</span></div>}
          </div>
          <div className="panel-footer"><span>{paused ? 'Display paused' : 'Newest first'}<span className="footer-dot">·</span>Click a row to inspect its raw JSON</span><span>BUFFER 500</span></div>
        </section>
        <aside className="right-column">
          <section className="panel" aria-labelledby="detections-title"><div className="panel-heading"><div className="panel-title"><Activity size={18}/><h2 id="detections-title">Detections</h2><span className="count">{visibleDetections.length}</span></div></div><div className="detections-body">{visibleDetections.length ? visibleDetections.map(event => <article className="detection" key={event.id}><div className="detection-meta"><span className={`tag ${event.kind === 'INCIDENT' ? 'red' : 'green'}`}>{'MAINTENANCE'}</span><span className={`detection-sev ${event.priority.toLowerCase()}`}>{({ P0: 'CRITICAL', P1: 'HIGH', P2: 'NORMAL' } as Record<string, string>)[event.priority] ?? event.priority}</span><span className={`priority ${event.priority.toLowerCase()}`}>{event.priority}</span><time>{time(event.timestamp)}</time></div><h3>{event.summary}</h3><p>{event.asset_id}<span className="footer-dot">·</span>{event.status}</p>{event.evidence_ids.length > 0 && <p className="evidence">Evidence: {event.evidence_ids.join(', ')}</p>}</article>) : <div className="empty-state detection-empty"><div className="empty-icon"><ShieldCheck size={25}/></div><h3>No detections received</h3><p>Maintenance incidents appear here and enter the unified agent workflow.</p></div>}</div></section>
          <ProactiveAlerts snapshot={snapshot} asset={asset}/>
          <UnifiedWorkflow snapshot={snapshot} connected={connected}/>
        </aside>
      </div>
      <IncidentReports snapshot={snapshot} asset={asset}/><WorkerBadges snapshot={snapshot}/><PipelinePanels snapshot={snapshot} onChange={() => setRetry(value => value + 1)}/><section className="machine-strip" aria-label="Machine connections"><span className="eyebrow">LOG SOURCES</span>{assets.map(id => <div key={id}><span className="status-dot gray"/><strong>{id}</strong><span>{snapshot?.predictions?.[id]?.status ?? (connected ? 'Awaiting telemetry' : 'Unknown')}</span></div>)}<span className="machine-note"><Wifi size={13}/>Backend data only</span></section>
      <footer className="page-footer"><span>SafeTwin · Operations monitor</span><span>Simulated logs · Backend received · No manual detection triggers.</span></footer>
    </main>
  </div>
}
function Summary({ icon, label, value, note }: { icon: ReactNode; label: string; value: string; note: string }) {
  return <div className="summary-card"><div className="summary-label">{label}<span>{icon}</span></div><strong>{value}</strong><p>{note}</p></div>
}
function Workflow({ icon, title, description, status }: { icon: ReactNode; title: string; description: string; status?: string }) {
  return <div className="workflow-row"><div className="workflow-icon">{icon}</div><div><h3>{title}</h3><p>{description}</p><span>{status === 'not_implemented' ? 'Worker not implemented' : status?.replace(/_/g, ' ') ?? 'Status unavailable'}</span></div></div>
}
function LogRow({ log, expanded, onToggle }: { log: RawLog; expanded: boolean; onToggle: () => void }) {
  return <><tr className={`log-row log-${log.level.toLowerCase()}`} onClick={onToggle}><td><time title={log.timestamp}>{time(log.timestamp)}</time></td><td><span className={`severity ${log.level.toLowerCase()}`}>{log.level}</span></td><td><strong>{log.asset_id} · {(log.category ?? 'machine_state').replace(/_/g, ' ')}</strong><p>{log.message}</p></td><td><button aria-label={`Inspect raw log ${log.id}`} aria-expanded={expanded} onClick={event => { event.stopPropagation(); onToggle() }}>{expanded ? <ChevronDown size={16}/> : <ChevronRight size={16}/>}</button></td></tr>{expanded && <tr><td colSpan={4} className="raw-cell"><pre>{JSON.stringify(log.raw, null, 2)}</pre></td></tr>}</>
}
export default App
