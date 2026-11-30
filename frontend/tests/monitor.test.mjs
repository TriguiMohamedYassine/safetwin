import assert from 'node:assert/strict'
import { test, afterEach } from 'node:test'
import { parseMonitor, mergeRecords, fetchMonitor } from '../src/services/monitor.ts'

const originalFetch = globalThis.fetch
afterEach(() => { globalThis.fetch = originalFetch })
const empty = { timestamp: '2026-11-30T12:00:00Z', source: 'backend', ingestion: 'not_configured', workflow: 'IDLE', proactive: 'MONITORING', proactive_alerts: [], assets: ['MOTOR_001'], logs: [], detections: [] }
test('pending integration has no synthetic events', () => {
  assert.equal(parseMonitor(empty).logs.length, 0)
})
test('keeps maintenance incidents separate from proactive alerts', () => {
  const log = { id: 'log1', timestamp: empty.timestamp, asset_id: 'MOTOR_001', level: 'ERROR', message: 'fault', raw: { original: true } }
  const detection = { id: 'incident1', timestamp: empty.timestamp, asset_id: 'MOTOR_001', kind: 'INCIDENT', priority: 'P0', status: 'OPEN', summary: 'fault', evidence_ids: ['log1'] }
  const proactive = {id:'proactive1', timestamp:empty.timestamp, asset_id:'MOTOR_002', priority:'P2', status:'ACTIVE', message:'Model drift', creates_tasks:false}
  const result = parseMonitor({ ...empty, logs: [log], detections: [detection], proactive_alerts:[proactive] })
  assert.equal(result.logs[0].raw.original, true)
  assert.equal(result.detections.length, 1)
  assert.equal(result.proactive_alerts[0].creates_tasks, false)
})
test('rejects invalid messages', () => {
  assert.throws(() => parseMonitor({ ...empty, logs: [{ id: 'incomplete' }] }), /Invalid log/)
  assert.throws(() => parseMonitor({ ...empty, detections: [{}] }), /Invalid detection/)
})
test('deduplicates repeated snapshots and updates incident status', () => {
  const old = [{ id: 'one', timestamp: empty.timestamp, status: 'OPEN' }]
  assert.deepEqual(mergeRecords(old, [{ ...old[0], status: 'ESCALATED' }]), [{ ...old[0], status: 'ESCALATED' }])
})
test('retains newest records within buffer limit', () => {
  const old = [{ id: 'old', timestamp: '2026-11-30T11:00:00Z' }]
  assert.deepEqual(mergeRecords(old, [{ id: 'new', timestamp: empty.timestamp }], 1).map(x => x.id), ['new'])
})
test('an unavailable endpoint fails visibly', async () => {
  globalThis.fetch = async () => new Response('', { status: 503 })
  await assert.rejects(fetchMonitor(), /503/)
})
