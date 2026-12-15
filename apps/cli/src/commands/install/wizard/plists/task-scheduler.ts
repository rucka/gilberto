import { escapeXml, type PlistInput } from './render.js'

export const TASK_ID = {
  morningBriefing: 'com.foomakers.gilberto.morning-briefing',
  reflectDay: 'com.foomakers.gilberto.reflect-day',
  ingest: 'com.foomakers.gilberto.ingest',
} as const

type TaskSpec = {
  label: string
  prompt: string
  root: string
  claude: string
  unattended?: boolean
  daily?: { hour: number; minute: number }
  pollMinutes?: number
  onlyIfIngest?: boolean
}

const START = (h: number, m: number): string =>
  `2000-01-01T${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:00`

// cmd.exe /s /c strips the outer quotes; every path is quoted inside, so spaces survive.
const cmdLine = ({ root, claude, prompt, unattended, onlyIfIngest }: TaskSpec): string =>
  `/d /s /c "set "GILBERTO_ROOT=${root}"${unattended ? ' && set "GILBERTO_UNATTENDED=1"' : ''}${onlyIfIngest ? ` && (dir /b "${root}\\_ingest" 2>nul | findstr /v /x /c:.gitkeep >nul)` : ''} && "${claude}" -p "${prompt}""`

const trigger = (s: TaskSpec): string =>
  s.daily
    ? `<CalendarTrigger><StartBoundary>${START(s.daily.hour, s.daily.minute)}</StartBoundary><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>`
    : `<TimeTrigger><StartBoundary>${START(0, 0)}</StartBoundary><Repetition><Interval>PT${s.pollMinutes ?? 5}M</Interval></Repetition></TimeTrigger>`

export const renderTask = (s: TaskSpec): string =>
  [
    '<?xml version="1.0" encoding="UTF-16"?>',
    '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">',
    `<RegistrationInfo><URI>\\${escapeXml(s.label)}</URI></RegistrationInfo>`,
    `<Triggers>${trigger(s)}</Triggers>`,
    '<Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType></Principal></Principals>',
    '<Settings><Enabled>false</Enabled><StartWhenAvailable>true</StartWhenAvailable><ExecutionTimeLimit>PT1H</ExecutionTimeLimit></Settings>',
    `<Actions Context="Author"><Exec><Command>cmd.exe</Command><Arguments>${escapeXml(cmdLine(s))}</Arguments><WorkingDirectory>${escapeXml(s.root)}</WorkingDirectory></Exec></Actions>`,
    '</Task>',
    '',
  ].join('\n')

export const renderTaskMorningBriefing = ({ claude, root }: PlistInput): string =>
  renderTask({
    label: TASK_ID.morningBriefing,
    prompt: '/gilberto-process-surface morning-briefing',
    root,
    claude,
    unattended: true,
    daily: { hour: 7, minute: 0 },
  })

export const renderTaskReflectDay = ({ claude, root }: PlistInput): string =>
  renderTask({
    label: TASK_ID.reflectDay,
    prompt: '/gilberto-process-reflect day',
    root,
    claude,
    unattended: true,
    daily: { hour: 22, minute: 0 },
  })

export const renderTaskIngest = ({ claude, root }: PlistInput): string =>
  renderTask({
    label: TASK_ID.ingest,
    prompt: '/gilberto-process-ingest',
    root,
    claude,
    pollMinutes: 5,
    onlyIfIngest: true,
  })

export const toUtf16 = (xml: string): Buffer =>
  Buffer.concat([Buffer.from([0xff, 0xfe]), Buffer.from(xml, 'utf16le')])
