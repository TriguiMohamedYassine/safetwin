export type TwinMachine = { state: string; downtime_min: number; production_loss_units: number; energy_kwh: number; energy_wh?: number; stops?: [number, number][] }
export type TwinRun = { machines: Record<string, TwinMachine>; downtime_min: number; production_loss_units: number; energy_kwh: number; energy_wh?: number }
export type TwinCheck = { id: string; passed: boolean; message: string }
export type TrajectoryPoint = [number, number, number, boolean]
export type TwinTimelineTask = { task_id: string; title: string; action: string; required_skill: string; work_area: string
  start_min: number; end_min: number; temp_at_start_c: number; energized_at_start: boolean }
export type TwinResult = {
  passed: boolean; reasons?: string[]; details?: string[]; model?: string; checks?: TwinCheck[]
  calibration?: { source: string; samples_used: number; ambient_c: number; baseline_temp_c: number; baseline_current_a: number
    thermal_gain_c_per_a2: number; tau_running_min: number; tau_stopped_min: number; now: { temp_c: number; current_a: number; vibration_mm_s: number } }
  diagnosis?: { faults: Record<string, number>; fixed_by: Record<string, string | null>; required_skill: string }
  timeline?: TwinTimelineTask[]; restart_min?: number; makespan_min?: number
  after_restart?: { steady_temp_c: number; current_a: number; peak_temp_c: number }
  wait_outcome?: { minutes_to_danger: number | null; minutes_to_trip: number | null; peak_temp_c: number }
  trajectory?: { apply: TrajectoryPoint[]; wait: TrajectoryPoint[] }
  limits?: { danger_temp_c: number; trip_temp_c: number; touch_safe_temp_c: number; danger_current_a: number }
  apply_plan?: TwinRun; wait?: TwinRun; assumptions?: string
}

export const HORIZON_MIN = 480
export const UNITS_PER_MIN = 2

export const faultLabels: Record<string, string> = {
  OVER_CURRENT: 'Over-current', EXCESS_VIBRATION: 'Excess vibration', UNEXPLAINED_HEAT: 'Heat not explained by current', SENSOR_SIGNAL: 'Sensor signal loss',
}
export const checkLabels: Record<string, string> = {
  SIM_ISOLATION_FIRST: 'Isolation before any work', SIM_HOT_SURFACE: 'Surface cool enough to touch', SIM_ROOT_CAUSE_REMOVED: 'Root cause removed',
  SIM_SAFE_AFTER_RESTART: 'Safe after restart', SIM_FITS_DEADLINE: 'Fits deadline and shift',
}

export function tempColor(t: number | undefined): string {
  if (t == null) return '#b8c2bc'
  if (t >= 80) return '#d92d20'
  if (t >= 65) return '#ef6c1a'
  if (t >= 52) return '#d9a400'
  return '#2e9b5f'
}

/** Rotor revolution time in seconds: faster when the motor draws more current; 0 = stopped. */
export function rotorSeconds(current: number | undefined, stopped: boolean): number {
  if (stopped || current == null || current <= 0.05) return 0
  return Math.min(3, Math.max(0.3, 1.6 / (current / 1.4)))
}

/** Minutes a machine has been stopped during [0, minutes] of the simulation. */
export function stoppedMinutes(machine: TwinMachine | undefined, minutes: number): number {
  if (!machine) return 0
  if (!machine.stops) return Math.min(minutes, machine.downtime_min)
  return machine.stops.reduce((sum, [start, end]) => sum + Math.max(0, Math.min(end, minutes) - start), 0)
}

/** Production lost and energy used by one simulated run after `minutes` of the 8-hour horizon. */
export function runProgress(run: TwinRun | undefined, minutes: number) {
  if (!run) return { loss: 0, energyWh: 0 }
  const loss = Object.values(run.machines).reduce((sum, m) => sum + stoppedMinutes(m, minutes) * UNITS_PER_MIN, 0)
  const total = run.energy_wh ?? run.energy_kwh * 1000
  return { loss: Math.round(loss), energyWh: Math.round(total * Math.min(1, minutes / HORIZON_MIN)) }
}

/** Minutes shown on the temperature chart: long enough to see the plan, the restart and the trip. */
export function chartEnd(twin: TwinResult): number {
  const restart = twin.restart_min ?? 0
  const trip = twin.wait_outcome?.minutes_to_trip ?? 0
  const end = Math.max(120, restart + 90, trip + 40)
  return Math.min(HORIZON_MIN, Math.ceil(end / 30) * 30)
}

export function zoneIndex(zone: string | undefined): number {
  const n = Number(/(\d+)/.exec(zone ?? '')?.[1])
  return Number.isFinite(n) && n >= 1 ? (n - 1) % 3 : 0
}
