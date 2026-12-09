import { CopyButton } from './copy-button'

export function InstallCommand({ command }: { command: string }) {
  return (
    <div className='flex w-full max-w-full items-center gap-3 rounded-xl border border-gilberto-border px-4 py-3'>
      <code
        data-testid='install-command'
        className='min-w-0 flex-1 select-all break-all font-mono text-sm'>
        {command}
      </code>
      <CopyButton text={command} />
    </div>
  )
}
