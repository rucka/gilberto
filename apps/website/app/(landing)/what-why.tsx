import { Card } from '@gilberto/brand'
import { WHAT_WHY } from './constants'

export function WhatWhy() {
  return (
    <section data-section='what-why' className='mx-auto w-full max-w-5xl px-6 py-12 md:py-16'>
      <h2 className='text-2xl font-bold md:text-3xl'>{WHAT_WHY.title}</h2>
      <p className='mt-3 max-w-3xl text-gilberto-muted'>{WHAT_WHY.what}</p>
      <div className='mt-8 grid gap-4 md:grid-cols-3'>
        {WHAT_WHY.points.map(p => (
          <Card key={p.title}>
            <h3 className='font-semibold'>{p.title}</h3>
            <p className='mt-2 text-sm text-gilberto-muted'>{p.body}</p>
          </Card>
        ))}
      </div>
    </section>
  )
}
