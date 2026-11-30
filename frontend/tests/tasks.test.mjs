import assert from 'node:assert/strict'
import { test } from 'node:test'
import { activeGanttTasks } from '../src/services/tasks.ts'

test('completion removes a task from Gantt without deleting its history record', () => {
  const tasks = [{id:'a',status:'SCHEDULED'}, {id:'b',status:'COMPLETED'}, {id:'c',status:'IN_PROGRESS'}, {id:'d',status:'REJECTED'}]
  assert.deepEqual(activeGanttTasks(tasks).map(task => task.id), ['a','c'])
  assert.equal(tasks.find(task => task.id === 'b').status, 'COMPLETED')
})
