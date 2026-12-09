import { PHILOSOPHY } from './constants'

export function Philosophy() {
  return (
    <section data-section='philosophy' className='mx-auto w-full max-w-5xl px-6 py-12 md:py-16'>
      <h2 className='text-2xl font-bold md:text-3xl'>{PHILOSOPHY.title}</h2>
      <dl className='mt-8 grid gap-6 md:grid-cols-3'>
        {PHILOSOPHY.items.map(i => (
          <div key={i.title} className='border-l-4 border-gilberto-primary pl-4'>
            <dt className='font-semibold'>{i.title}</dt>
            <dd className='mt-2 text-sm text-gilberto-muted'>{i.body}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
