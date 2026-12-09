import { Button, Logo } from '@gilberto/brand'
import { COMMAND, CTAS, HERO } from './constants'
import { InstallCommand } from './install-command'

export function Hero() {
  return (
    <section
      data-section='hero'
      className='mx-auto flex w-full max-w-5xl flex-col items-center gap-6 px-6 py-16 text-center md:py-24'>
      <Logo variant='full' size={64} />
      <h1 className='text-4xl font-bold md:text-6xl'>{HERO.claim}</h1>
      <p className='max-w-2xl text-lg text-gilberto-muted'>{HERO.sub}</p>
      <InstallCommand command={COMMAND} />
      <div className='flex flex-wrap justify-center gap-3'>
        <Button as='a' href={CTAS.start}>
          {HERO.start}
        </Button>
        <Button as='a' variant='outline' href={CTAS.github}>
          {HERO.github}
        </Button>
      </div>
    </section>
  )
}
