import { useEffect, useState, type FormEvent } from 'react'
import type { Backup, ImportSummary, Settings as Data, Usage } from '../shared/types.ts'
import { api, messageOf } from './api.ts'
import { plural } from './format.ts'
import { local } from './local.ts'
import { flush, useMarks } from './marks.ts'

/** Chrome offers installation once per page load, possibly before Settings opens. */
let installPrompt: (Event & { prompt(): Promise<unknown> }) | null = null
window.addEventListener('beforeinstallprompt', (event) => {
  event.preventDefault()
  installPrompt = event as typeof installPrompt
  window.dispatchEvent(new Event('installable'))
})

/** Daily limits of the free Cloudflare D1 plan. */
const QUOTA = [['Reads', 'read', 5_000_000], ['Writes', 'written', 100_000]] as const

function Quota() {
  const [usage, setUsage] = useState<Usage | null>(null)
  useEffect(() => {
    api<Usage>('/api/usage').then(setUsage).catch(() => {})
  }, [])
  const reset = new Date(new Date().setUTCHours(24, 0, 0, 0)).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
  return (
    <section>
      <h2>Daily quota</h2>
      <p>What is left today of the free Cloudflare database plan. It resets at {reset}.</p>
      {usage && QUOTA.map(([label, key, limit]) => {
        const left = Math.max(0, 1 - usage[key] / limit)
        return (
          <div key={key} className="quota">
            <p><span>{label}</span><span>{Math.floor(left * 1000) / 10}% left</span></p>
            <meter min={0} max={1} low={0.2} optimum={1} value={left} aria-label={`${label} left today`} />
            <p className="hint">{usage[key].toLocaleString('en')} of {limit.toLocaleString('en')} rows used</p>
          </div>
        )
      })}
      <p className="hint">Counts this app only. Other apps in the same Cloudflare account share the quota.</p>
    </section>
  )
}

export function Settings({ onChange }: { onChange: () => Promise<void> }) {
  const { pending } = useMarks()
  const [data, setData] = useState<Data | null>(null)
  const [apiKey, setApiKey] = useState('')
  const [email, setEmail] = useState('')
  const [message, setMessage] = useState('')
  const [backup, setBackup] = useState<{ file: Backup; summary: ImportSummary } | null>(null)
  const [installable, setInstallable] = useState(!!installPrompt)

  const load = async () => {
    const settings = await api<Data>('/api/settings')
    setData(settings)
    setEmail(settings.email)
  }
  useEffect(() => {
    load().catch((error) => setMessage(messageOf(error)))
    const ready = () => setInstallable(true)
    window.addEventListener('installable', ready)
    return () => window.removeEventListener('installable', ready)
  }, [])

  const attempt = async (action: () => Promise<string>) => {
    setMessage('')
    try {
      setMessage(await action())
    } catch (error) {
      setMessage(messageOf(error))
    }
  }
  const save = (event: FormEvent) => {
    event.preventDefault()
    void attempt(async () => {
      await api('/api/settings', 'PUT', { email, ...(apiKey && { apiKey }) })
      setApiKey('')
      await load()
      return 'Settings saved'
    })
  }
  const exportData = () =>
    attempt(async () => {
      await flush()
      const file = await api<Backup>('/api/export')
      const link = document.createElement('a')
      link.href = URL.createObjectURL(new Blob([JSON.stringify(file, null, 2)], { type: 'application/json' }))
      link.download = `paper-hunter-${file.exportedAt.slice(0, 10)}.json`
      link.click()
      URL.revokeObjectURL(link.href)
      return 'Backup exported'
    })
  const choose = (chosen: File | undefined) =>
    chosen &&
    attempt(async () => {
      let file: Backup
      try {
        file = JSON.parse(await chosen.text())
      } catch {
        throw new Error('This file is not a Paper Hunter backup')
      }
      setBackup({ file, summary: await api<ImportSummary>('/api/import?preview=1', 'POST', file) })
      return ''
    })
  const importData = () =>
    attempt(async () => {
      await api('/api/import', 'POST', backup!.file)
      setBackup(null)
      await onChange()
      return 'Backup imported'
    })
  const signOut = () =>
    attempt(async () => {
      await flush()
      if ((await local.pending()).length && !confirm('Some changes are not synced yet. Sign out and lose them?')) return ''
      await api('/auth/logout', 'POST')
      await local.clear()
      location.href = '/'
      return ''
    })

  return (
    <div className="settings">
      <header className="page-head"><h1>Settings</h1></header>
      <p className="notice" role="status" hidden={!message}>{message}</p>
      <section>
        <h2>PubMed access</h2>
        <p>
          Paper Hunter needs your own free NCBI API key. Create one under API Key Management in your{' '}
          <a href="https://account.ncbi.nlm.nih.gov/settings/" target="_blank" rel="noreferrer">NCBI account settings</a>.
        </p>
        <form className="form" onSubmit={save}>
          <label>
            NCBI API key
            <input
              type="password" autoComplete="off" value={apiKey} onChange={(event) => setApiKey(event.target.value)}
              placeholder={data?.hasApiKey ? 'Saved. Type a new key to replace it.' : ''}
            />
          </label>
          <label>
            Contact email
            <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} />
          </label>
          <p className="hint">Sent to NCBI with each request and to Unpaywall when looking for a free PDF. Without it, only PubMed Central is checked.</p>
          <div className="actions"><button className="primary" disabled={!data}>Save settings</button></div>
        </form>
      </section>
      <section>
        <h2>Sync</h2>
        <p>{pending ? `Pending sync: ${plural(pending, 'change')}` : 'Everything is synced'}</p>
        {pending > 0 && <button onClick={() => void flush()}>Sync now</button>}
      </section>
      <Quota />
      <section>
        <h2>Backup</h2>
        <p>A backup holds your feeds, saved articles and reading marks. It never includes your API key.</p>
        <div className="actions">
          <button onClick={() => void exportData()}>Export data</button>
          <label className="file">
            Import data
            <input type="file" accept="application/json,.json" onChange={(event) => { void choose(event.target.files?.[0]); event.target.value = '' }} />
          </label>
        </div>
        {backup && (
          <div className="notice">
            <p>
              This adds {plural(backup.summary.feeds, 'feed')}, {plural(backup.summary.saved, 'saved article')} and{' '}
              {plural(backup.summary.read, 'reading mark')}. Nothing you have is removed.
            </p>
            <div className="actions">
              <button className="primary" onClick={() => void importData()}>Import data</button>
              <button className="quiet" onClick={() => setBackup(null)}>Cancel</button>
            </div>
          </div>
        )}
      </section>
      <section>
        <h2>Install</h2>
        {installable ? (
          <button onClick={() => { void installPrompt?.prompt(); installPrompt = null; setInstallable(false) }}>Install app</button>
        ) : (
          <p>If the app is not installed yet, open the browser menu and choose Install app or Add to Home screen.</p>
        )}
      </section>
      <section>
        <h2>Account</h2>
        <p>Signing out removes the saved copies from this device.</p>
        <button onClick={() => void signOut()}>Sign out</button>
      </section>
    </div>
  )
}
