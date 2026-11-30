declare module 'frappe-gantt' {
  interface GanttTask {
    id: string
    name: string
    start: string
    end: string
    progress: number
    dependencies?: string
    custom_class?: string
  }
  interface GanttOptions {
    view_mode?: 'Day' | 'Week' | 'Month'
    readonly?: boolean
    scroll_to?: string
  }
  export default class Gantt {
    constructor(element: HTMLElement, tasks: GanttTask[], options?: GanttOptions)
  }
}
