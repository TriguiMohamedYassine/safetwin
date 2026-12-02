import { useEffect, useMemo, useRef, useState } from 'react'
import { Boxes, Play, RotateCcw } from 'lucide-react'
import type { MonitorSnapshot } from './services/monitor'
import { chartEnd, checkLabels, faultLabels, HORIZON_MIN, rotorSeconds, runProgress, stoppedMinutes, tempColor, zoneIndex, type TrajectoryPoint, type TwinResult, type TwinRun } from './services/twin'

const MACHINES = ['MOTOR_001', 'MOTOR_002', 'MOTOR_003']
const ZONE_X = [20, 315, 610]
const ZONE_W = 270
const machinePos = (i: number) => ({ x: ZONE_X[i] + ZONE_W / 2, y: 105 })
const officePos = (i: number) => ({ x: 70 + i * 74, y: 360 })
const initials = (name: string) => name.slice(0, 2).toUpperCase()

export function DigitalTwin({ snapshot }: { snapshot: MonitorSnapshot | null }) {
  const telemetry = snapshot?.telemetry ?? {}
  const predictions = snapshot?.predictions ?? {}
  const tasks = snapshot?.tasks ?? []
  const technicians = snapshot?.technicians ?? []
  const badges = snapshot?.badges ?? []
  const active = (status: string) => ['PROPOSED', 'SCHEDULED', 'IN_PROGRESS'].includes(status)
  const working = (asset: string) => tasks.some(t => t.asset_id === asset && t.status === 'IN_PROGRESS')

  return <section className="panel twin-panel" aria-labelledby="twin-title">
    <div className="panel-heading">
      <div className="panel-title"><Boxes size={18}/><h2 id="twin-title">Digital twin · live workshop</h2></div>
      <span className="tag neutral">{MACHINES.length} MACHINES · {badges.length} WORKERS · {technicians.length} TECHNICIANS</span>
    </div>
    <svg className="twin-floor" viewBox="0 0 900 400" role="img" aria-label="Animated digital twin of the workshop">
      <defs>
        <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#d92d20" strokeWidth="2" opacity=".35"/></pattern>
      </defs>
      {/* production line */}
      <line x1="20" y1="268" x2="880" y2="268" className="conveyor-base"/>
      {MACHINES.map((asset, i) => {
        const halted = working(asset) || predictions[asset]?.rule_triggered?.some(r => r.endsWith('DANGER'))
        return <line key={asset} x1={ZONE_X[i]} y1="268" x2={ZONE_X[i] + ZONE_W + 25} y2="268" className={`conveyor-flow ${halted ? 'halted' : ''}`}/>
      })}
      <text x="22" y="290" className="twin-caption">Production line</text>

      {MACHINES.map((asset, i) => {
        const t = telemetry[asset]
        const p = predictions[asset]
        const { x, y } = machinePos(i)
        const maintenance = working(asset)
        const status = maintenance ? 'MAINTENANCE' : p?.status ?? (t ? 'NORMAL' : 'OFFLINE')
        const spin = rotorSeconds(t?.current, maintenance || !t)
        const color = tempColor(t?.temperature)
        const shaking = !maintenance && (status === 'ANOMALY' || (t?.vibration_rms ?? 0) > 1.5)
        const ratio = p?.anomaly_score != null && p?.threshold ? Math.min(3, p.anomaly_score / p.threshold) : 0
        return <g key={asset}>
          <rect x={ZONE_X[i]} y="14" width={ZONE_W} height="236" rx="12" className={`twin-zone ${status.toLowerCase()}`}/>
          <text x={ZONE_X[i] + 12} y="34" className="twin-zone-label">Zone {i + 1}</text>
          <text x={ZONE_X[i] + ZONE_W - 12} y="34" textAnchor="end" className={`twin-status ${status.toLowerCase()}`}>{status}</text>
          <g className={shaking ? 'twin-shake' : ''}>
            <circle cx={x} cy={y} r="52" fill={color} className={`heat-glow ${t && t.temperature >= 80 ? 'hot' : ''}`}/>
            <rect x={x - 40} y={y - 34} width="80" height="68" rx="10" className="motor-body"/>
            <circle cx={x} cy={y} r="27" className="rotor-ring" stroke={color}/>
            <g>
              {[0, 60, 120, 180, 240, 300].map(a => <line key={a} x1={x} y1={y} x2={x + 22 * Math.cos(a * Math.PI / 180)} y2={y + 22 * Math.sin(a * Math.PI / 180)} className="rotor-blade"/>)}
              <circle cx={x} cy={y} r="5" className="rotor-hub"/>
              {spin > 0 && <animateTransform key={spin.toFixed(1)} attributeName="transform" type="rotate" from={`0 ${x} ${y}`} to={`360 ${x} ${y}`} dur={`${spin.toFixed(2)}s`} repeatCount="indefinite"/>}
            </g>
            {maintenance && <rect x={x - 40} y={y - 34} width="80" height="68" rx="10" fill="url(#hatch)"/>}
          </g>
          <text x={x} y={y + 58} textAnchor="middle" className="twin-name">{asset}</text>
          <text x={x} y={y + 76} textAnchor="middle" className="twin-reading">{t ? `${t.temperature.toFixed(1)} °C · ${t.current.toFixed(2)} A · ${t.vibration_rms.toFixed(2)} mm/s` : 'No telemetry'}</text>
          <g transform={`translate(${x - 60}, ${y + 86})`}>
            <rect width="120" height="6" rx="3" className="score-track"/>
            <rect width={Math.min(120, ratio * 40)} height="6" rx="3" fill={ratio > 1 ? '#d92d20' : '#2e9b5f'} className="score-fill"/>
            <line x1="40" y1="-3" x2="40" y2="9" className="score-threshold"/>
            <text x="60" y="20" textAnchor="middle" className="twin-caption">LSTM score {p?.anomaly_score != null ? `${p.anomaly_score.toFixed(2)} / ${p.threshold?.toFixed(2)}` : '—'}</text>
          </g>
        </g>
      })}

      {/* workers wander inside their zone */}
      {badges.map((badge, k) => {
        const zone = zoneIndex(badge.zone)
        const slot = badges.filter((b, j) => j < k && zoneIndex(b.zone) === zone).length
        const bx = ZONE_X[zone] + (slot % 2 ? ZONE_W - 38 : 38)
        const by = 70 + Math.floor(slot / 2) * 60
        const stale = !badge.last_seen || Date.now() - Date.parse(badge.last_seen) > 30000
        const fall = badge.motion === 'possible_fall'
        const name = badge.worker_name ?? badge.id
        return <g key={badge.id} transform={`translate(${bx}, ${by})`}>
          <g className={stale ? '' : fall ? 'worker-fall' : `worker-walk w${k % 4}`}>
            <circle r="13" className={`worker-dot ${stale ? 'stale' : fall ? 'fall' : ''}`}/>
            <text y="4" textAnchor="middle" className="worker-initials">{initials(name)}</text>
            <text y="27" textAnchor="middle" className="twin-caption">{name}</text>
          </g>
        </g>
      })}

      {/* technicians: office row; move to the machine while working, dashed link when assigned */}
      <rect x="20" y="322" width="860" height="70" rx="12" className="office"/>
      <text x="32" y="340" className="twin-zone-label">Maintenance office</text>
      {technicians.map((tech, k) => {
        const task = tasks.find(t => t.technician_id === tech.id && t.status === 'IN_PROGRESS') ?? tasks.find(t => t.technician_id === tech.id && active(t.status))
        const home = officePos(k)
        const target = task ? MACHINES.indexOf(task.asset_id) : -1
        const onSite = task?.status === 'IN_PROGRESS' && target >= 0
        const site = target >= 0 ? { x: machinePos(target).x + (k % 2 ? 58 : -58), y: 200 } : home
        const pos = onSite ? site : home
        return <g key={tech.id}>
          {task && !onSite && target >= 0 && <line x1={home.x} y1={home.y - 15} x2={machinePos(target).x + (k % 3 - 1) * 24} y2={250} className="assign-link"/>}
          <g className="tech-marker" style={{ transform: `translate(${pos.x}px, ${pos.y}px)` }}>
            <rect x="-15" y="-15" width="30" height="30" rx="8" className={`tech-dot ${tech.absent ? 'absent' : task ? (onSite ? 'onsite' : 'assigned') : ''}`}/>
            <text y="4" textAnchor="middle" className="worker-initials">{initials(tech.name)}</text>
            <text y="28" textAnchor="middle" className="twin-caption">{tech.name}{tech.absent ? ' (absent)' : ''}</text>
          </g>
        </g>
      })}
    </svg>
    <div className="twin-legend">
      <span><i className="lg heat"/>Heat = temperature</span><span><i className="lg spin"/>Rotor speed = current</span>
      <span><i className="lg shake"/>Shaking = abnormal vibration / anomaly</span><span><i className="lg worker"/>Worker badge</span>
      <span><i className="lg tech"/>Technician (orange = assigned, blue = on site)</span>
    </div>
    <TwinSimulation snapshot={snapshot}/>
  </section>
}

function TwinSimulation({ snapshot }: { snapshot: MonitorSnapshot | null }) {
  const incidents = (snapshot?.detections ?? []).filter(d => (d.twin as TwinResult | null | undefined)?.apply_plan)
    .sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp))
  const [chosen, setChosen] = useState<string | null>(null)
  const incident = incidents.find(i => i.id === chosen) ?? incidents[0]
  const twin = incident?.twin as TwinResult | undefined
  const simulating = useMemo(() => {
    const steps = snapshot?.agent_steps ?? []
    const latest = steps.find(s => s.role === 'Policy')
    return latest?.status === 'RUNNING' ? latest.incident_id : null
  }, [snapshot?.agent_steps])
  const [progress, setProgress] = useState(1)
  const [run, setRun] = useState(0)
  const key = `${incident?.id}:${twin?.makespan_min}:${twin?.passed}:${twin?.reasons?.join()}`
  const lastKey = useRef('')
  useEffect(() => { if (key !== lastKey.current) { lastKey.current = key; setRun(r => r + 1) } }, [key])
  useEffect(() => {
    if (!run) return
    let frame = 0
    const began = performance.now()
    const tick = (time: number) => {
      const value = Math.min(1, (time - began) / 7000)
      setProgress(value)
      if (value < 1) frame = requestAnimationFrame(tick)
    }
    setProgress(0)
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [run])

  if (!incident || !twin?.apply_plan || !twin.wait) return <div className="twin-sim empty">
    {simulating ? <p className="twin-simulating"><span className="pulse-dot"/>Testing a remediation plan on the digital twin…</p>
      : <p>When the Policy agent checks a remediation plan, the physics twin mirrors the motor from its live readings, runs the plan minute by minute and compares it with <b>waiting</b>. The test appears here.</p>}
  </div>
  const end = twin.trajectory ? chartEnd(twin) : HORIZON_MIN
  const chartMinutes = progress * end
  const minutes = progress * HORIZON_MIN
  const apply = runProgress(twin.apply_plan, minutes)
  const wait = runProgress(twin.wait, minutes)
  const saved = twin.wait.production_loss_units - twin.apply_plan.production_loss_units
  const cal = twin.calibration
  const faults = Object.entries(twin.diagnosis?.faults ?? {})
  return <div className="twin-sim">
    <div className="twin-sim-head">
      <div><strong>Plan test on the digital twin · {incident.asset_id}</strong><span>{incident.summary}</span></div>
      {incidents.length > 1 && <select aria-label="Choose incident" value={incident.id} onChange={e => setChosen(e.target.value)}>{incidents.map(i => <option key={i.id} value={i.id}>{i.asset_id} · {new Date(i.timestamp).toLocaleTimeString('en-GB')}</option>)}</select>}
      <button onClick={() => setRun(r => r + 1)}>{progress < 1 ? <Play size={13}/> : <RotateCcw size={13}/>}{progress < 1 ? 'Playing…' : 'Replay'}</button>
    </div>
    {simulating === incident.id && <p className="twin-simulating"><span className="pulse-dot"/>Testing a revised plan…</p>}
    {cal && <div className="twin-mirror">
      <span><b>Mirror</b> {cal.source}</span>
      <span>Now {cal.now.temp_c} °C · {cal.now.current_a} A</span>
      <span>Baseline {cal.baseline_temp_c} °C · {cal.baseline_current_a} A · ambient {cal.ambient_c} °C</span>
      <span>Thermal gain {cal.thermal_gain_c_per_a2} °C/A²</span>
      {faults.length ? faults.map(([fault, value]) => <span key={fault} className="fault-chip">{faultLabels[fault] ?? fault}{fault === 'OVER_CURRENT' || fault === 'EXCESS_VIBRATION' ? ` ×${value}` : fault === 'UNEXPLAINED_HEAT' ? ` +${value} °C` : ''}</span>)
        : <span className="fault-chip ok">No physical fault in telemetry</span>}
    </div>}
    {twin.trajectory && <TempChart twin={twin} end={end} minutes={chartMinutes}/>}
    {twin.checks && <ul className="twin-checks">{twin.checks.map(check => <li key={check.id} className={check.passed ? 'pass' : 'fail'}>
      <b>{check.passed ? '✓' : '✗'} {checkLabels[check.id] ?? check.id}</b><span>{check.message}</span></li>)}</ul>}
    <div className="twin-clock">Production over 8 h · hour {(minutes / 60).toFixed(1)}<div className="twin-clock-bar"><span style={{ width: `${progress * 100}%` }}/></div></div>
    <div className="twin-lanes">
      <Lane title="Apply remediation plan" run={twin.apply_plan} minutes={minutes} loss={apply.loss} energyWh={apply.energyWh} good/>
      <Lane title="Wait (no action)" run={twin.wait} minutes={minutes} loss={wait.loss} energyWh={wait.energyWh}/>
    </div>
    <p className={`twin-verdict ${twin.passed ? 'pass' : 'fail'}`}>{twin.passed
      ? `Twin PASS · plan is safe, removes the root cause${saved > 0 ? ` and avoids ${saved} lost units over 8 h` : ''}`
      : `Twin FAIL · ${(twin.reasons ?? []).map(r => checkLabels[r] ?? r.replace(/_/g, ' ')).join(', ')} — sent back to Remediation`}</p>
    {twin.assumptions && <p className="twin-assumptions">{twin.assumptions}</p>}
  </div>
}

function TempChart({ twin, end, minutes }: { twin: TwinResult; end: number; minutes: number }) {
  const W = 680, top = 12, plotH = 170, left = 40, right = 12
  const tasks = twin.timeline ?? []
  const rowH = 16
  const H = top + plotH + 26 + tasks.length * rowH + 8
  const limits = twin.limits ?? { danger_temp_c: 80, trip_temp_c: 95, touch_safe_temp_c: 60, danger_current_a: 3 }
  const points = [...(twin.trajectory?.apply ?? []), ...(twin.trajectory?.wait ?? [])].filter(p => p[0] <= end)
  const maxT = Math.max(limits.trip_temp_c + 8, ...points.map(p => p[1])) + 2
  const minT = Math.min(20, ...points.map(p => p[1])) - 2
  const x = (m: number) => left + m / end * (W - left - right)
  const y = (t: number) => top + (maxT - t) / (maxT - minT) * plotH
  const path = (rows: TrajectoryPoint[]) =>
    rows.filter(p => p[0] <= Math.min(minutes, end)).map((p, i) => `${i ? 'L' : 'M'}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join(' ')
  const ticks = Array.from({ length: 7 }, (_, i) => Math.round(end * i / 6))
  const trip = twin.wait_outcome?.minutes_to_trip
  const restart = twin.restart_min
  const line = (t: number, cls: string, label: string) => <g>
    <line x1={left} x2={W - right} y1={y(t)} y2={y(t)} className={`limit ${cls}`}/>
    <text x={W - right - 2} y={y(t) - 3} textAnchor="end" className={`limit-label ${cls}`}>{label} {t} °C</text></g>
  return <svg className="twin-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Simulated motor temperature: apply plan versus wait">
    <rect x={left} y={top} width={W - left - right} height={plotH} className="chart-bg"/>
    {[40, 60, 80, 100].filter(t => t > minT && t < maxT).map(t => <g key={t}><line x1={left} x2={W - right} y1={y(t)} y2={y(t)} className="grid"/><text x={left - 5} y={y(t) + 3} textAnchor="end" className="axis">{t}°</text></g>)}
    {line(limits.trip_temp_c, 'trip', 'Thermal trip')}
    {line(limits.danger_temp_c, 'danger', 'Danger')}
    {line(limits.touch_safe_temp_c, 'touch', 'Touch-safe')}
    {restart != null && restart <= end && <g><line x1={x(restart)} x2={x(restart)} y1={top} y2={top + plotH} className="marker restart"/><text x={x(restart) + 3} y={top + 10} className="marker-label">restart</text></g>}
    {trip != null && trip <= end && <g><line x1={x(trip)} x2={x(trip)} y1={top} y2={top + plotH} className="marker trip"/><text x={x(trip) + 3} y={top + plotH - 4} className="marker-label trip">wait: motor trips</text></g>}
    <path d={path(twin.trajectory?.wait ?? [])} className="curve wait"/>
    <path d={path(twin.trajectory?.apply ?? [])} className="curve apply"/>
    <line x1={x(Math.min(minutes, end))} x2={x(Math.min(minutes, end))} y1={top} y2={top + plotH} className="playhead"/>
    {ticks.map(t => <text key={t} x={x(t)} y={top + plotH + 13} textAnchor="middle" className="axis">{t} min</text>)}
    <g className="chart-legend" transform={`translate(${left + 8}, ${top + 14})`}>
      <line x1="0" x2="18" y1="0" y2="0" className="curve apply"/><text x="22" y="3" className="axis">Apply plan</text>
      <line x1="90" x2="108" y1="0" y2="0" className="curve wait"/><text x="112" y="3" className="axis">Wait</text>
    </g>
    {tasks.map((task, i) => {
      const yy = top + plotH + 24 + i * rowH
      const active = minutes >= task.start_min && minutes < task.end_min
      const done = minutes >= task.end_min
      return <g key={task.task_id}>
        <text x={left - 5} y={yy + 10} textAnchor="end" className="axis">{task.action}</text>
        <rect x={x(Math.min(task.start_min, end))} y={yy} width={Math.max(3, x(Math.min(task.end_min, end)) - x(Math.min(task.start_min, end)))} height={rowH - 4} rx="3"
          className={`task-bar ${task.action} ${active ? 'active' : done ? 'done' : ''} ${task.energized_at_start ? 'energized' : ''}`}/>
        <text x={x(Math.min(task.end_min, end)) + 4} y={yy + 10} className="task-label">{task.title} · starts at {task.temp_at_start_c} °C{task.energized_at_start ? ' · ENERGIZED' : ''}</text>
      </g>
    })}
  </svg>
}

function Lane({ title, run, minutes, loss, energyWh, good }: { title: string; run: TwinRun; minutes: number; loss: number; energyWh: number; good?: boolean }) {
  return <div className={`twin-lane ${good ? 'good' : ''}`}>
    <div className="twin-lane-head"><strong>{title}</strong><span>Lost <b>{loss}</b> units · {energyWh} Wh</span></div>
    {MACHINES.map(asset => {
      const m = run.machines[asset]
      const stops = m?.stops ?? (m?.downtime_min ? [[0, m.downtime_min] as [number, number]] : [])
      return <div className="twin-row" key={asset}><span>{asset}</span><div className="twin-track">
        <i className="seg up" style={{ left: 0, width: `${Math.min(minutes, HORIZON_MIN) / HORIZON_MIN * 100}%` }}/>
        {stops.map(([start, stop]) => start < minutes && <i key={start} className="seg down" style={{ left: `${start / HORIZON_MIN * 100}%`, width: `${(Math.min(stop, minutes) - start) / HORIZON_MIN * 100}%` }}/>)}
      </div><em>{stoppedMinutes(m, HORIZON_MIN) ? `${stoppedMinutes(m, HORIZON_MIN)} min stopped` : 'running'}</em></div>
    })}
  </div>
}
