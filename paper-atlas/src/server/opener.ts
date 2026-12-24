import { spawn } from 'node:child_process'

/** Opens a file, folder or link with the system's default program. */
export function systemOpen(target: string): Promise<void> {
  // PowerShell reads the target from the environment, so no character in it is ever interpreted.
  const [command, args] = process.platform === 'win32'
    ? ['powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
      /^https?:/.test(target) ? 'Start-Process $env:PAPER_ATLAS_TARGET' : 'Invoke-Item -LiteralPath $env:PAPER_ATLAS_TARGET']] as const
    : ['xdg-open', [target]] as const
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, {
      detached: process.platform !== 'win32',
      windowsHide: true,
      stdio: 'ignore',
      env: { ...process.env, PAPER_ATLAS_TARGET: target },
    })
    child.once('error', reject)
    child.once('spawn', () => {
      child.unref()
      resolve()
    })
  })
}
