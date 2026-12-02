import assert from 'node:assert/strict'
import { test } from 'node:test'
import { countBySeverity, filterReports, reportMarkdown, sortReports, stageState } from '../src/services/reports.ts'

const r = (severity, second, asset_id = 'MOTOR_001') => ({ severity, asset_id, detected_at: new Date(second * 1000).toISOString() })

test('reports sort most critical first, newest first within a level', () => {
  const sorted = sortReports([r('LOW', 1), r('NORMAL', 2), r('CRITICAL', 3), r('HIGH', 4), r('CRITICAL', 5)])
  assert.deepEqual(sorted.map(x => x.severity), ['CRITICAL', 'CRITICAL', 'HIGH', 'NORMAL', 'LOW'])
  assert.ok(Date.parse(sorted[0].detected_at) > Date.parse(sorted[1].detected_at))
})

test('filter and count by severity and asset', () => {
  const reports = [r('HIGH', 1), r('HIGH', 2, 'MOTOR_002'), r('LOW', 3)]
  assert.equal(filterReports(reports, 'HIGH').length, 2)
  assert.equal(filterReports(reports, 'HIGH', 'MOTOR_002').length, 1)
  assert.deepEqual(countBySeverity(reports), { CRITICAL: 0, HIGH: 2, NORMAL: 0, LOW: 1 })
})

test('stage states and markdown export', () => {
  assert.deepEqual(['COMPLETED', 'PASSED', 'RUNNING', 'FAILED', undefined].map(stageState), ['done', 'done', 'running', 'failed', 'waiting'])
  const md = reportMarkdown({ id: 'x', incident_id: 'x', asset_id: 'MOTOR_002', severity: 'CRITICAL', priority: 'P0', status: 'AWAITING_APPROVAL',
    detected_at: '2026-01-01T00:00:00Z', title: 'Over current', rules: [], trigger: null,
    proactive: { alert_id: 'a', detected_at: '', priority: 'P2', lead_seconds: 20, message: 'Early warning', top_features: [] },
    log_window: { window_seconds: 120, start: '', end: '', trigger_log_id: 'l1', total_in_window: 30, selected_count: 1, filtered_out_count: 29,
      criteria: ['Same asset only'], logs: [{ id: 'l1', timestamp: 't', level: 'CRITICAL', category: 'electrical', message: 'Current 3.4 A', repeat: 1, role: 'trigger' }] },
    rca: { probable_cause: 'Bearing wear raised motor load', confidence: 0.7, evidence_ids: ['l1'] },
    remediation: [], policy: { passed: true, violated_rule_ids: [] }, twin: { passed: true, reasons: [], apply_loss_units: 70, wait_loss_units: 960 },
    schedule: [], stages: {}, failure_reasons: [], generated_at: 'now' })
  for (const text of ['Severity: **Critical** (P0)', 'Kept 1 of 30 logs', 'CRITICAL (trigger)', 'Bearing wear raised motor load', 'apply plan 70 units vs wait 960', '20 s before'])
    assert.ok(md.includes(text), text)
})
