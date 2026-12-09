import { Button } from '@gilberto/brand'
import { GITHUB_URL, OPEN_SOURCE as O } from './constants'

export function OpenSource() {
  return (
    <section
      data-section='open-source'
      className='mx-auto w-full max-w-3xl px-6 py-12 text-center md:py-16'>
      <h2 className='text-2xl font-bold md:text-3xl'>{O.title}</h2>
      <p className='mt-3 text-gilberto-muted'>{O.body}</p>
      <div className='mt-6 flex flex-wrap justify-center gap-3'>
        <Button as='a' href={GITHUB_URL}>
          {O.github}
        </Button>
        <Button as='a' variant='outline' href={O.contributeHref}>
          {O.contribute}
        </Button>
      </div>
    </section>
  )
}
