import { INGEST_PENDING, type LinuxInput, type LinuxJob } from './linux-jobs.js'

export type UnitFile = { name: string; content: string }

const pct = (s: string): string => s.replaceAll('%', '%%')

// systemd word quoting: `\` and `"` escaped, `%` doubled; `$` doubled only where variables expand (Exec*).
const word = (s: string, exec: boolean): string => {
  const e = pct(s.replaceAll('\\', '\\\\').replaceAll('"', '\\"'))
  return `"${exec ? e.replaceAll('$', '$$$$') : e}"`
}

const two = (h: number, m: number): string =>
  `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:00`

export const onCalendar = (hour: number, minute: number): string => `*-*-* ${two(hour, minute)}`

export const renderSystemdUnits = (job: LinuxJob, { claude, root }: LinuxInput): UnitFile[] => {
  const mark = `# gilberto-owned: ${job.label}`
  const service = [
    mark,
    '[Unit]',
    `Description=gilberto ${job.prompt}`,
    '[Service]',
    'Type=oneshot',
    `WorkingDirectory=${pct(root)}`,
    `Environment=${word(`GILBERTO_ROOT=${root}`, false)}`,
    ...(job.unattended ? ['Environment="GILBERTO_UNATTENDED=1"'] : []),
    ...(job.onlyIfIngest
      ? [
          `ExecCondition=/bin/sh -c ${word(INGEST_PENDING, true)} sh ${word(`${root}/_ingest`, true)}`,
        ]
      : []),
    `ExecStart=${word(claude, true)} -p ${word(job.prompt, true)}`,
    '',
  ].join('\n')
  const trigger = job.daily
    ? {
        ext: 'timer',
        body: [
          '[Timer]',
          `OnCalendar=${onCalendar(job.daily.hour, job.daily.minute)}`,
          'Persistent=true',
          '[Install]',
          'WantedBy=timers.target',
        ],
      }
    : {
        ext: 'path',
        body: ['[Path]', `PathModified=${pct(root)}/_ingest`, '[Install]', 'WantedBy=paths.target'],
      }
  return [
    {
      name: `${job.label}.${trigger.ext}`,
      content: [
        mark,
        '[Unit]',
        `Description=gilberto ${job.prompt} trigger`,
        ...trigger.body,
        '',
      ].join('\n'),
    },
    { name: `${job.label}.service`, content: service },
  ]
}
