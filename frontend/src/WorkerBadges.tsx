import { Radio, Users } from 'lucide-react'
import type { MonitorSnapshot } from './services/monitor'

export function WorkerBadges({ snapshot }: { snapshot: MonitorSnapshot | null }) {
  const badges = snapshot?.badges ?? []
  return <section className="panel badge-panel"><div className="panel-heading"><div className="panel-title"><Users size={18}/><h2>Worker badges</h2></div><span className="tag neutral">PRESENCE · MOTION · BATTERY</span></div><div className="badge-grid">{badges.length ? badges.map(badge => {
    const stale = !badge.last_seen || Date.now() - Date.parse(badge.last_seen) > 30000
    const falling = badge.motion === 'possible_fall'
    return <article className={`badge-card ${falling ? 'badge-danger' : ''}`} key={badge.id}><div><Radio size={17}/><strong>{badge.worker_name ?? badge.id}</strong><span className={`tag ${stale ? 'neutral' : falling ? 'red' : 'green'}`}>{stale ? 'STALE' : falling ? 'VERIFY SAFETY' : 'CONNECTED'}</span></div><p>{badge.id} · {badge.zone ?? 'Zone unknown'}</p><dl><div><dt>Presence</dt><dd>{stale ? 'Unknown' : badge.present ? 'Present' : 'Not present'}</dd></div><div><dt>Motion</dt><dd>{stale ? 'Unknown' : badge.motion?.replace(/_/g, ' ') ?? 'Unknown'}</dd></div><div><dt>Battery</dt><dd>{badge.battery_percent ?? '—'}%</dd></div></dl></article>
  }) : <div className="empty-state"><h3>Waiting for worker badge signals</h3><p>Badge messages appear alongside temperature, vibration, electrical and machine-state logs.</p></div>}</div></section>
}
