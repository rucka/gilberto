import { Button } from '@gilberto/brand'
import { COMMAND, INSTALL } from './constants'
import { InstallCommand } from './install-command'

export function Cta() {
  return (
    <section
      data-section='install'
      className='mx-auto w-full max-w-3xl px-6 py-12 text-center md:py-16'>
      <h2 className='text-2xl font-bold md:text-3xl'>{INSTALL.title}</h2>
      <p className='mt-3 text-gilberto-muted'>{INSTALL.body}</p>
      <div className='mt-6 flex justify-center'>
        <InstallCommand command={COMMAND} />
      </div>
      <p className='mt-6 text-sm text-gilberto-muted'>{INSTALL.alt}</p>
      <code className='mt-2 inline-block max-w-full break-all font-mono text-sm'>
        {INSTALL.altCommand}
      </code>
      <div className='mt-6'>
        <Button as='a' href={INSTALL.guideHref}>
          {INSTALL.guide}
        </Button>
      </div>
    </section>
  )
}
