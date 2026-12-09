import { Card } from '@gilberto/brand'
import type { ReactNode } from 'react'
import { ARCHITECTURE as A } from './constants'

function Block({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <Card>
      <div data-testid={id}>
        <h3 className='font-semibold'>{title}</h3>
        {children}
      </div>
    </Card>
  )
}

function Lines({ lines }: { lines: string[] }) {
  return (
    <ul className='mt-3 space-y-1 font-mono text-sm text-gilberto-muted'>
      {lines.map(l => (
        <li key={l}>{l}</li>
      ))}
    </ul>
  )
}

export function Architecture() {
  return (
    <section data-section='architecture' className='mx-auto w-full max-w-5xl px-6 py-12 md:py-16'>
      <h2 className='text-2xl font-bold md:text-3xl'>{A.title}</h2>
      <p className='mt-3 max-w-3xl text-gilberto-muted'>{A.intro}</p>
      <div className='mt-8 grid gap-4 md:grid-cols-2'>
        <Block id='world-repo' title={A.repo.title}>
          <Lines lines={A.repo.lines} />
        </Block>
        <Block id='world-vault' title={A.vault.title}>
          <Lines lines={A.vault.lines} />
        </Block>
      </div>
      <div className='mt-4 grid gap-4 md:grid-cols-3'>
        <Block id='pillars' title='Pillars'>
          <ul className='mt-3 flex flex-wrap gap-2 font-mono text-sm'>
            {A.pillars.map(p => (
              <li key={p} className='rounded-md border border-gilberto-border px-2 py-0.5'>
                {p}
              </li>
            ))}
          </ul>
        </Block>
        <Block id='anatomy' title='Anatomy'>
          <p className='mt-3 text-sm text-gilberto-muted'>{A.anatomy}</p>
        </Block>
        <Block id='skills' title='Skills'>
          <ul className='mt-3 space-y-1 text-sm'>
            {A.skills.map(s => (
              <li key={s.name}>
                <span className='font-mono'>{s.name}</span>
                <span className='text-gilberto-muted'>: {s.role}</span>
              </li>
            ))}
          </ul>
        </Block>
      </div>
    </section>
  )
}
