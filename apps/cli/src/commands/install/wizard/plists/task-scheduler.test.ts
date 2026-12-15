import { describe, expect, it } from 'vitest'
import {
  renderTaskIngest,
  renderTaskMorningBriefing,
  renderTaskReflectDay,
} from './task-scheduler.js'

const input = {
  claude: 'C:\\Program Files\\nodejs\\claude.cmd',
  root: 'C:\\Users\\Zoë & Co\\My Vault',
}

describe('task scheduler renderers', () => {
  it('daily jobs: disabled, daily trigger at default time', () => {
    const mb = renderTaskMorningBriefing(input)
    expect(mb).toContain('<Enabled>false</Enabled>')
    expect(mb).toContain('<StartBoundary>2000-01-01T07:00:00</StartBoundary>')
    expect(mb).toContain('<ScheduleByDay>')
    expect(renderTaskReflectDay(input)).toContain(
      '<StartBoundary>2000-01-01T22:00:00</StartBoundary>',
    )
  })
  it('ingest polls every 5 minutes, disabled', () => {
    const x = renderTaskIngest(input)
    expect(x).toContain('<Interval>PT5M</Interval>')
    expect(x).toContain('<Enabled>false</Enabled>')
  })
  it('paths with spaces, & and non-ASCII are quoted and XML-escaped', () => {
    const x = renderTaskMorningBriefing(input)
    expect(x).toContain('<WorkingDirectory>C:\\Users\\Zoë &amp; Co\\My Vault</WorkingDirectory>')
    expect(x).toContain(
      '<Arguments>/d /s /c &quot;set &quot;GILBERTO_ROOT=C:\\Users\\Zoë &amp; Co\\My Vault&quot; &amp;&amp; set &quot;GILBERTO_UNATTENDED=1&quot; &amp;&amp; &quot;C:\\Program Files\\nodejs\\claude.cmd&quot; -p &quot;/gilberto-process-surface morning-briefing&quot;&quot;</Arguments>',
    )
    expect(x).toContain('<Command>cmd.exe</Command>')
    expect(x).toContain('<URI>\\com.foomakers.gilberto.morning-briefing</URI>')
  })
  it('ingest launches claude only when _ingest holds files other than .gitkeep', () => {
    const x = renderTaskIngest(input)
    expect(x).toContain(
      'dir /b &quot;C:\\Users\\Zoë &amp; Co\\My Vault\\_ingest&quot; 2&gt;nul | findstr /v /x /c:.gitkeep &gt;nul',
    )
    expect(x.indexOf('findstr')).toBeLessThan(x.indexOf('claude.cmd'))
    expect(renderTaskMorningBriefing(input)).not.toContain('findstr')
  })
  it('ingest is attended-less env: no GILBERTO_UNATTENDED', () => {
    expect(renderTaskIngest(input)).not.toContain('GILBERTO_UNATTENDED')
  })
})
