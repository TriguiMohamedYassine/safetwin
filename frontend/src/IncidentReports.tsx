import { useState } from 'react'
import { AlertTriangle, BellRing, Download, FileText } from 'lucide-react'
import type { MonitorSnapshot } from './services/monitor'
import { countBySeverity, filterReports, pipelineStages, reportMarkdown, SEVERITIES, severityMeta, sortReports, stageState, type IncidentReport, type Severity } from './services/reports'

const clock = (value: string | null | undefined) => value ? new Date(value).toLocaleTimeString('en-GB', { hour12: false }) : '—'

function download(report: IncidentReport) {
  const blob = new Blob([reportMarkdown(report)], { type: 'text/markdown' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `incident-${report.asset_id}-${report.detected_at.slice(0, 19).replace(/[:T]/g, '-')}.md`
  link.click()
  URL.revokeObjectURL(url)
}

export function IncidentReports({ snapshot, asset }: { snapshot: MonitorSnapshot | null; asset: string }) {
  const [severity, setSeverity] = useState<Severity | 'all'>('all')
  const all = sortReports(filterReports(snapshot?.reports ?? [], 'all', asset))
  const counts = countBySeverity(all)
  const visible = filterReports(all, severity)
  return <section className="panel reports-panel" aria-labelledby="reports-title">
    <div className="panel-heading">
      <div className="panel-title"><FileText size={18}/><h2 id="reports-title">Incident reports</h2><span className="count">{all.length}</span></div>
      <span className="tag neutral">SORTED BY CRITICALITY</span>
    </div>
    <div className="severity-filters" role="group" aria-label="Filter reports by severity">
      <button className={severity === 'all' ? 'active' : ''} onClick={() => setSeverity('all')}>All <b>{all.length}</b></button>
      {SEVERITIES.map(level => <button key={level} className={`sev-chip sev-${level.toLowerCase()} ${severity === level ? 'active' : ''}`}
        title={severityMeta[level].note} onClick={() => setSeverity(level)}><span className="sev-dot"/>{severityMeta[level].label} <b>{counts[level]}</b></button>)}
    </div>
    <div className="reports-list">{visible.length ? visible.map(report => <ReportCard key={report.id} report={report}/>) :
      <div className="empty-state"><div className="empty-icon"><FileText size={24}/></div><h3>{all.length ? 'No reports at this level' : 'No incident reports yet'}</h3>
        <p>A report is created for every incident: the filtered log window, root cause, remediation plan, policy and digital-twin check, and schedule.</p></div>}</div>
  </section>
}

function ReportCard({ report }: { report: IncidentReport }) {
  const level = report.severity.toLowerCase()
  const w = report.log_window
  return <details className={`report-card sev-${level}`}>
    <summary>
      <div className="report-head">
        <span className={`sev-badge sev-${level}`}>{severityMeta[report.severity].label.toUpperCase()}</span>
        <strong>{report.asset_id}</strong><span className="report-status">{report.status.replace(/_/g, ' ')}</span>
        <time>{clock(report.detected_at)}</time>
      </div>
      <h3>{report.title}</h3>
      {report.proactive && <p className="report-predicted"><BellRing size={12}/>Early warning raised {report.proactive.lead_seconds} s before this incident</p>}
      <ol className="report-stages" aria-label="Pipeline progress">{pipelineStages.map(stage =>
        <li key={stage.role} className={stageState(report.stages[stage.role])}><span/>{stage.label}</li>)}</ol>
    </summary>
    <div className="report-body">
      <section>
        <h4>1 · Trigger & log window</h4>
        {report.trigger && <p><b>Trigger:</b> {report.trigger.level} — {report.trigger.message}</p>}
        {w ? <>
          <p>Last {w.window_seconds} s on {report.asset_id}: kept <b>{w.selected_count}</b> of {w.total_in_window} logs ({w.filtered_out_count} filtered out).</p>
          <table className="report-logs"><tbody>{w.logs.map(log => <tr key={log.id} className={log.role}>
            <td>{clock(log.timestamp)}</td><td><span className={`severity ${log.level.toLowerCase()}`}>{log.level}</span></td>
            <td>{log.category.replace(/_/g, ' ')}</td><td>{log.message}{log.repeat > 1 && <em> ×{log.repeat}</em>}{log.role === 'trigger' && <em> · trigger</em>}</td></tr>)}</tbody></table>
          <ul className="report-criteria">{w.criteria.map(c => <li key={c}>{c}</li>)}</ul>
        </> : <p>Opened by model or rule detection{report.rules.length ? `: ${report.rules.join(', ')}` : ''}.</p>}
      </section>
      <section>
        <h4>2 · Root cause analysis</h4>
        {report.rca ? <p>{report.rca.probable_cause} <span className="muted">· confidence {Math.round(report.rca.confidence * 100)}%</span></p> : <p className="muted">Analyzer pending</p>}
        {report.proactive && <p className="muted">Early warning signals: {report.proactive.top_features.join(', ').replace(/_/g, ' ') || report.proactive.message}</p>}
      </section>
      <section>
        <h4>3 · Remediation plan</h4>
        {report.remediation.length ? <ol className="report-tasks">{report.remediation.map(task => <li key={task.title}>
          <b>{task.title}</b><span>{task.required_skill} · {task.duration_min} min · {task.work_area.replace(/_/g, ' ')}{task.depends_on.length ? ` · after ${task.depends_on.join(', ')}` : ''}</span></li>)}</ol>
          : <p className="muted">Remediation pending</p>}
      </section>
      <section>
        <h4>4 · Policy & digital twin</h4>
        <div className="report-checks">
          <span className={report.policy ? report.policy.passed ? 'pass' : 'fail' : ''}>Policy: {report.policy ? report.policy.passed ? 'PASS' : `FAIL ${report.policy.violated_rule_ids.join(', ')}` : 'Pending'}</span>
          <span className={report.twin ? report.twin.passed ? 'pass' : 'fail' : ''}>Digital twin: {report.twin ? report.twin.passed ? 'PASS' : `FAIL ${report.twin.reasons.join(', ')}` : 'Pending'}</span>
        </div>
        {report.twin?.checks?.length ? <ul className="report-twin-checks">{report.twin.checks.map(check => <li key={check.id} className={check.passed ? 'pass' : 'fail'}>
          <b>{check.passed ? '✓' : '✗'}</b> {check.message}</li>)}</ul> : null}
        {report.twin?.wait_outcome?.minutes_to_trip != null && <p className="muted">If nobody acts, the twin predicts the motor trips after {report.twin.wait_outcome.minutes_to_trip} min (peak {report.twin.wait_outcome.peak_temp_c} °C).</p>}
        {report.twin?.apply_loss_units != null && <p className="muted">Production loss if the plan is applied: {report.twin.apply_loss_units} units ({report.twin.apply_downtime_min} min downtime) vs waiting: {report.twin.wait_loss_units} units ({report.twin.wait_downtime_min} min).</p>}
      </section>
      <section>
        <h4>5 · Planner schedule</h4>
        {report.schedule.length ? <table className="report-logs"><tbody>{report.schedule.map(s => <tr key={s.title}><td>{s.title}</td><td>{s.technician_id ?? 'Unassigned'}</td>
          <td>{clock(s.start)} → {clock(s.end)}</td><td>{s.status.replace(/_/g, ' ')}</td></tr>)}</tbody></table> : <p className="muted">Planner pending</p>}
        {report.deadline_minutes ? <p className="muted">Mission deadline: {report.deadline_minutes} min</p> : null}
      </section>
      {report.failure_reasons.length > 0 && <p className="action-error"><AlertTriangle size={13}/> Escalated: {report.failure_reasons.join(', ')}</p>}
      <button className="report-download" onClick={() => download(report)}><Download size={13}/>Download report (.md)</button>
    </div>
  </details>
}
