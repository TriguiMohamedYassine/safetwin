export function activeGanttTasks<T extends { status: string }>(tasks: T[]): T[] {
  return tasks.filter(task => !['COMPLETED', 'REJECTED', 'SUPERSEDED'].includes(task.status))
}
