import { USE_CASES, USE_CASES_TITLE } from './constants'

export function UseCases() {
  return (
    <section data-section='use-cases' className='mx-auto w-full max-w-5xl px-6 py-12 md:py-16'>
      <h2 className='text-2xl font-bold md:text-3xl'>{USE_CASES_TITLE}</h2>
      <div className='mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3'>
        {USE_CASES.map(u => (
          <a
            key={u.href}
            href={u.href}
            className='block rounded-2xl border border-gilberto-border p-5 hover:bg-gilberto-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-gilberto-primary'>
            <h3 className='font-semibold'>{u.title}</h3>
            <p className='mt-2 text-sm text-gilberto-muted'>{u.body}</p>
          </a>
        ))}
      </div>
    </section>
  )
}
