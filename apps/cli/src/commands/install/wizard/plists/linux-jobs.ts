import { TASK_ID } from './task-scheduler.js'

export type LinuxJob = {
  label: string
  prompt: string
  unattended?: boolean
  daily?: { hour: number; minute: number }
  pollMinutes?: number
  onlyIfIngest?: boolean
}

export type LinuxInput = { claude: string; root: string }

export const LINUX_JOBS: readonly LinuxJob[] = [
  {
    label: TASK_ID.morningBriefing,
    prompt: '/gilberto-process-surface morning-briefing',
    unattended: true,
    daily: { hour: 7, minute: 0 },
  },
  {
    label: TASK_ID.reflectDay,
    prompt: '/gilberto-process-reflect day',
    unattended: true,
    daily: { hour: 22, minute: 0 },
  },
  { label: TASK_ID.ingest, prompt: '/gilberto-process-ingest', pollMinutes: 5, onlyIfIngest: true },
]

// Shell test: _ingest holds something other than .gitkeep.
export const INGEST_PENDING = 'test -n "$(ls -A "$1" 2>/dev/null | grep -vx .gitkeep)"'
