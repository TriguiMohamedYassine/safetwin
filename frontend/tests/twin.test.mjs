import assert from 'node:assert/strict'
import { test } from 'node:test'
import { chartEnd, rotorSeconds, runProgress, stoppedMinutes, tempColor, zoneIndex } from '../src/services/twin.ts'

test('rotor spins faster with more current and stops in maintenance', () => {
  assert.ok(rotorSeconds(3.4, false) < rotorSeconds(1.4, false))
  assert.equal(rotorSeconds(1.4, true), 0)
  assert.equal(rotorSeconds(undefined, false), 0)
})

test('temperature colors and zone parsing', () => {
  assert.deepEqual([45, 58, 70, 85].map(tempColor), ['#2e9b5f', '#d9a400', '#ef6c1a', '#d92d20'])
  assert.deepEqual(['Workshop zone 1', 'Workshop zone 3', undefined].map(zoneIndex), [0, 2, 0])
})

test('replay counts loss only inside the simulated stop intervals', () => {
  const trip = { state: 'MAINTENANCE', downtime_min: 478, production_loss_units: 956, energy_kwh: 0, stops: [[2, 480]] }
  assert.equal(stoppedMinutes(trip, 1), 0)
  assert.equal(stoppedMinutes(trip, 12), 10)
  const run = { downtime_min: 478, production_loss_units: 956, energy_kwh: 0, energy_wh: 96, machines: { MOTOR_002: trip,
    MOTOR_001: { state: 'RUNNING', downtime_min: 0, production_loss_units: 0, energy_kwh: 0, stops: [] } } }
  assert.equal(runProgress(run, 480).loss, 956)
  assert.equal(runProgress(run, 240).energyWh, 48)
  assert.equal(runProgress(undefined, 100).loss, 0)
})

test('chart window covers the plan, restart and trip', () => {
  assert.equal(chartEnd({ passed: true, restart_min: 55, wait_outcome: { minutes_to_trip: 2, minutes_to_danger: 0, peak_temp_c: 95 } }), 150)
  assert.equal(chartEnd({ passed: true }), 120)
  assert.equal(chartEnd({ passed: true, restart_min: 470 }), 480)
})
