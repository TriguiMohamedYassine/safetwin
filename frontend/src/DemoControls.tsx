import { useState } from 'react'
import { Play, RotateCcw, BrainCircuit } from 'lucide-react'
import { supervisorAction, type MonitorSnapshot } from './services/monitor'

export function DemoControls({ snapshot, connected, onChange }: { snapshot: MonitorSnapshot | null; connected: boolean; onChange: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [confirmReset, setConfirmReset] = useState(false)
  const [token, setToken] = useState('')
  const running = ['WARMING_UP', 'RUNNING'].includes(snapshot?.demo?.status ?? '')
  async function action(name: 'start' | 'reset') {
    setBusy(true); setError('')
    try { await supervisorAction(`/api/demo/${name}`, token); setConfirmReset(false); onChange() }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Demo action failed') }
    finally { setBusy(false) }
  }
  return <section className="panel demo-controls" aria-label="Demo controls">
    <div className="demo-toolbar"><div><h2>Interactive demo</h2><p>Start → normal logs → proactive drift at 10 s → P0 incident at 30 s → agents and Gantt.</p></div><span className="tag neutral">{snapshot?.demo?.status ?? 'OFFLINE'} · {snapshot?.demo?.elapsed_seconds ?? 0}s</span><button disabled={!connected || !snapshot?.demo?.enabled || busy || running} onClick={() => action('start')}><Play size={15}/>{running ? 'Demo running' : 'Start demo'}</button><button disabled={!connected || !snapshot?.demo?.enabled || busy} onClick={() => setConfirmReset(true)}><RotateCcw size={15}/>Reset demo</button></div>
    {confirmReset && <div className="reset-confirm" role="alert"><p>Clear all demo logs, incidents, alerts, tasks, and agent history? The demo will stop and wait for Start.</p><button disabled={busy} onClick={() => action('reset')}>Clear demo data</button><button disabled={busy} onClick={() => setConfirmReset(false)}>Cancel</button></div>}
    <details className="demo-authorization"><summary>Supervisor authorization (if configured)</summary><input aria-label="Demo supervisor token" type="password" autoComplete="off" value={token} onChange={e => setToken(e.target.value)} placeholder="Supervisor token"/></details>
    {error && <p role="alert" className="action-error">{error}</p>}
    <div className="lstm-status"><strong><BrainCircuit size={16}/>LSTM autoencoder · {snapshot?.lstm?.engine ?? 'Waiting for backend'}</strong><div className="lstm-machines">{Object.entries(snapshot?.lstm?.machines ?? {}).map(([asset, model]) => <div key={asset}><b>{asset}</b><span>{!model.loaded ? 'Model unavailable' : model.last_prediction?.anomaly_score != null ? 'Inference active' : 'Model loaded · waiting for window'}</span>{model.last_prediction?.anomaly_score != null && <small>Score {model.last_prediction.anomaly_score.toFixed(4)} / threshold {model.last_prediction.threshold?.toFixed(4)} · {model.last_prediction.status}</small>}</div>)}</div><p>Trained on synthetic normal data. This verifies demo inference; factory accuracy requires real machine data. One raw log every 1 s; telemetry every 1 s.</p></div>
  </section>
}
