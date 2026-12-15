import { describe, expect, it } from 'vitest'
import { renderCronBlock } from './cron.js'
import { LINUX_JOBS } from './linux-jobs.js'

const input = { claude: "/opt/My Tools/cl'aude", root: '/home/Zoë/100% Vault' }
const [mb, reflect, ingest] = LINUX_JOBS.map(j => renderCronBlock(j, input))

describe('cron block renderer', () => {
  it('daily jobs: marker block with default cadence', () => {
    expect(mb).toMatch(/^# BEGIN gilberto com\.foomakers\.gilberto\.morning-briefing\n/)
    expect(mb).toMatch(/\n# END gilberto com\.foomakers\.gilberto\.morning-briefing\n$/)
    expect(mb).toContain('\n0 7 * * * ')
    expect(reflect).toContain('\n0 22 * * * ')
  })
  it('ingest polls every 5 minutes', () => {
    expect(ingest).toContain('\n*/5 * * * * ')
  })
  it('paths shell-quoted; % escaped for cron; quotes and non-ASCII safe', () => {
    expect(mb).toContain(
      "GILBERTO_ROOT='/home/Zoë/100\\% Vault' GILBERTO_UNATTENDED=1 '/opt/My Tools/cl'\\''aude' -p '/gilberto-process-surface morning-briefing'",
    )
  })
  it('ingest runs only when _ingest holds files other than .gitkeep; not unattended', () => {
    expect(ingest).toContain(
      `[ -n "$(ls -A '/home/Zoë/100\\% Vault/_ingest' 2>/dev/null | grep -vx .gitkeep)" ] && GILBERTO_ROOT=`,
    )
    expect(ingest).not.toContain('GILBERTO_UNATTENDED')
  })
})
