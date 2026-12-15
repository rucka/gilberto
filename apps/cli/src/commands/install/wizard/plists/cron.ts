import type { LinuxInput, LinuxJob } from './linux-jobs.js'

export const shq = (s: string): string => `'${s.replaceAll("'", `'\\''`)}'`

export const cronBegin = (label: string): string => `# BEGIN gilberto ${label}`
export const cronEnd = (label: string): string => `# END gilberto ${label}`

export const renderCronBlock = (job: LinuxJob, { claude, root }: LinuxInput): string => {
  const when = job.daily
    ? `${job.daily.minute} ${job.daily.hour} * * *`
    : `*/${job.pollMinutes ?? 5} * * * *`
  const guard = job.onlyIfIngest
    ? `[ -n "$(ls -A ${shq(`${root}/_ingest`)} 2>/dev/null | grep -vx .gitkeep)" ] && `
    : ''
  const env = `GILBERTO_ROOT=${shq(root)}${job.unattended ? ' GILBERTO_UNATTENDED=1' : ''}`
  const line = `${when} ${guard}${env} ${shq(claude)} -p ${shq(job.prompt)}`
  return [cronBegin(job.label), line.replaceAll('%', '\\%'), cronEnd(job.label), ''].join('\n')
}
