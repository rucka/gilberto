import { HOW_IT_WORKS as H } from './constants'

export function HowItWorks() {
  return (
    <section data-section='how-it-works' className='mx-auto w-full max-w-5xl px-6 py-12 md:py-16'>
      <h2 className='text-2xl font-bold md:text-3xl'>{H.title}</h2>
      <p className='mt-3 max-w-3xl text-gilberto-muted'>{H.intro}</p>
      <ol className='mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3'>
        {H.steps.map((s, i) => (
          <li key={s.name} className='rounded-2xl border border-gilberto-border p-5'>
            <span className='font-mono text-sm text-gilberto-muted'>{i + 1}</span>
            <h3 className='font-mono font-semibold text-gilberto-primary'>{s.name}</h3>
            <p className='mt-2 text-sm text-gilberto-muted'>{s.body}</p>
          </li>
        ))}
      </ol>
    </section>
  )
}
