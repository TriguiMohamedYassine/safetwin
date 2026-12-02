import assert from 'node:assert/strict'
import { test } from 'node:test'
import { agentFlow } from '../src/services/agentFlow.ts'

const step = (role, status, n, incident_id = 'a') => ({ id:String(n), role, status, incident_id, system:'RESPONSE', timestamp:new Date(n * 1000).toISOString() })
const flow = steps => agentFlow(steps.slice().reverse(), [])
test('highlight follows actual backend progress from Analyzer to Planner', () => {
  const history = []
  for (const role of ['Detector','Analyzer','Remediation','Policy','Planner']) {
    history.push(step(role,'RUNNING',history.length))
    assert.equal(flow(history).stages.find(s => s.status === 'RUNNING').role, role)
    history.push(step(role,role === 'Policy' ? 'PASSED' : 'COMPLETED',history.length))
  }
  assert.equal(flow(history).stages.some(s => s.status === 'RUNNING'), false)
})
test('policy rejection follows remediation retry and isolates incidents', () => {
  const stages = flow([step('Planner','COMPLETED',0,'other'),step('Remediation','COMPLETED',1),step('Policy','FAILED',2),step('Remediation','RUNNING',3)]).stages
  assert.equal(stages[2].status,'RUNNING')
  assert.equal(stages[3].status,'FAILED')
  assert.equal(stages[4].status,'WAITING')
})
test('system failure stops a stale running animation', () => {
  assert.equal(flow([step('Analyzer','RUNNING',0),step('System','FAILED',1)]).stages[1].status,'INTERRUPTED')
  assert.ok(agentFlow([],[]).stages.every(s => s.status === 'WAITING'))
})
