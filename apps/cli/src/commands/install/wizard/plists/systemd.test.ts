import { describe, expect, it } from 'vitest'
import { LINUX_JOBS } from './linux-jobs.js'
import { renderSystemdUnits } from './systemd.js'

const input = { claude: '/opt/My Tools/cl"aude', root: '/home/Zoë/100% Vault' }
const [mb, reflect, ingest] = LINUX_JOBS.map(j => renderSystemdUnits(j, input))
const file = (fs: ReturnType<typeof renderSystemdUnits>, ext: string): string =>
  fs.find(f => f.name.endsWith(ext))!.content

describe('systemd unit renderers', () => {
  it('daily jobs: .timer + .service, OnCalendar from default cadence', () => {
    expect(mb!.map(f => f.name)).toEqual([
      'com.foomakers.gilberto.morning-briefing.timer',
      'com.foomakers.gilberto.morning-briefing.service',
    ])
    expect(file(mb!, '.timer')).toContain('OnCalendar=*-*-* 07:00:00')
    expect(file(reflect!, '.timer')).toContain('OnCalendar=*-*-* 22:00:00')
  })
  it('ingest: .path watching _ingest + .service', () => {
    expect(ingest!.map(f => f.name)).toEqual([
      'com.foomakers.gilberto.ingest.path',
      'com.foomakers.gilberto.ingest.service',
    ])
    expect(file(ingest!, '.path')).toContain('PathModified=/home/Zoë/100%% Vault/_ingest')
  })
  it('ExecStart quoted; spaces, quotes, % and non-ASCII safe', () => {
    const s = file(mb!, '.service')
    expect(s).toContain(
      'ExecStart="/opt/My Tools/cl\\"aude" -p "/gilberto-process-surface morning-briefing"',
    )
    expect(s).toContain('Environment="GILBERTO_ROOT=/home/Zoë/100%% Vault"')
    expect(s).toContain('WorkingDirectory=/home/Zoë/100%% Vault')
    expect(s).toContain('Environment="GILBERTO_UNATTENDED=1"')
  })
  it('ingest service runs only when _ingest has files; not unattended', () => {
    const s = file(ingest!, '.service')
    expect(s).toContain('ExecCondition=/bin/sh -c "test -n \\"$$(ls -A \\"$$1\\"')
    expect(s).toContain('sh "/home/Zoë/100%% Vault/_ingest"')
    expect(s).not.toContain('GILBERTO_UNATTENDED')
  })
  it('every unit carries the ownership marker', () => {
    for (const f of [...mb!, ...ingest!])
      expect(f.content).toContain(`# gilberto-owned: ${f.name.replace(/\.\w+$/, '')}`)
  })
})
