'use client'

import { useQueryClient } from '@tanstack/react-query'
import { useRouter } from 'next/navigation'
import { useEffect, useState, type ReactNode } from 'react'
import { CalendarOff, Download, LogOut, MessageSquareX, Plus, Trash2, X } from 'lucide-react'

import { Badge, Button, ButtonLink, Card, CardHeader, DatePicker, Dialog, Field, Input, Notice, PageHeader, Segmented } from '@/components/ui'
import { useAuth } from '@/features/auth/AuthProvider'
import { useTheme, type Theme } from '@/features/auth/theme'
import { useClearCoach } from '@/features/coach/hooks'
import { useCurrentPlan, usePlannerProfile, useSetBreaks } from '@/features/planner/hooks'
import { COMPANIES, LANGUAGES, ROLES } from '@/features/planner/labels'
import { api } from '@/lib/api/client'
import { clearSnapshots } from '@/lib/snapshot'
import { cn, formatDay, isoDate } from '@/lib/utils'
import { DemoNote } from '@/features/demo/TryDemo'

const SECTIONS = [
  { id: 'profile', label: 'Profile' },
  { id: 'appearance', label: 'Appearance' },
  { id: 'study', label: 'Study plan' },
  { id: 'coach', label: 'Coach' },
  { id: 'data', label: 'Your data' },
  { id: 'account', label: 'Account' },
]

/** Settings: grouped sections with a section menu on wide screens; destructive actions last and confirmed. */
export default function SettingsPage() {
  const { demo } = useAuth()
  if (demo) {
    return (
      <>
        <PageHeader title="Settings" description="Your profile, how the app looks, your study plan's breaks, and your data." />
        <Card className="p-6">
          <p className="font-medium">Settings belong to your own account.</p>
          <p className="mt-1 text-sm text-fg-muted">There you can set your name, add exam weeks and other breaks to your plan,
            export everything as a file, or delete your data at any time.</p>
          <DemoNote className="mt-4 text-sm text-fg-muted">The demo account can&apos;t be changed.</DemoNote>
        </Card>
      </>
    )
  }
  return (
    <>
      <PageHeader title="Settings" description="Your profile, how the app looks, your study plan's breaks, and your data." />
      <div className="lg:grid lg:grid-cols-[180px_minmax(0,1fr)] lg:gap-8">
        <nav className="sticky top-6 hidden self-start lg:block" aria-label="Settings sections">
          <ul className="space-y-0.5 text-sm">
            {SECTIONS.map((s) => (
              <li key={s.id}><a href={`#${s.id}`} className="block rounded-md px-2.5 py-1.5 text-fg-muted hover:bg-subtle hover:text-fg">{s.label}</a></li>
            ))}
          </ul>
        </nav>
        <div className="space-y-6">
          <ProfileSection />
          <AppearanceSection />
          <StudySection />
          <CoachSection />
          <DataSection />
          <AccountSection />
        </div>
      </div>
    </>
  )
}

function Section({ id, title, description, children, action, danger }: { id: string; title: string; description?: string; children: ReactNode; action?: ReactNode; danger?: boolean }) {
  return (
    <Card id={id} className={cn('scroll-mt-6', danger && 'border-danger/30')}>
      <CardHeader title={title} description={description} action={action} />
      {children}
    </Card>
  )
}

function Row({ title, hint, children }: { title: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
      <div className="min-w-0">
        <p className="text-sm font-medium">{title}</p>
        {hint && <p className="mt-0.5 text-sm text-fg-muted">{hint}</p>}
      </div>
      {children}
    </div>
  )
}

function ProfileSection() {
  const { user, updateName } = useAuth()
  const [name, setName] = useState(user?.name ?? '')
  const [state, setState] = useState<'idle' | 'saving' | 'saved' | string>('idle')
  useEffect(() => { setName(user?.name ?? '') }, [user?.name])
  const save = async () => {
    setState('saving')
    try { await updateName(name.trim()); setState('saved'); setTimeout(() => setState('idle'), 2000) } catch (e) { setState(e instanceof Error ? e.message : 'Could not save') }
  }
  const provider = user?.provider === 'google' ? 'Google' : 'Email'
  return (
    <Section id="profile" title="Profile">
      <div className="flex flex-wrap items-center gap-4 px-5 py-4">
        <span className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-primary-soft text-lg font-semibold uppercase text-primary">{user?.name.slice(0, 1)}</span>
        <div className="min-w-0">
          <p className="truncate font-medium">{user?.name}</p>
          <p className="truncate text-sm text-fg-muted">{user?.email}</p>
        </div>
        <Badge className="ml-auto">Signs in with {provider}</Badge>
      </div>
      <div className="border-t border-border px-5 py-4">
        <Field label="Display name" htmlFor="display-name" hint="Shown in greetings and to the coach.">
          <div className="flex gap-2">
            <Input id="display-name" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} className="max-w-sm" />
            <Button variant="secondary" onClick={save} loading={state === 'saving'} disabled={!name.trim() || name.trim() === user?.name}>
              {state === 'saved' ? 'Saved' : 'Save'}
            </Button>
          </div>
        </Field>
        {state !== 'idle' && state !== 'saving' && state !== 'saved' && <Notice className="mt-3">{state}</Notice>}
      </div>
    </Section>
  )
}

function AppearanceSection() {
  const { theme, setTheme } = useTheme()
  return (
    <Section id="appearance" title="Appearance">
      <Row title="Theme" hint="System follows your device's light or dark setting.">
        <Segmented<Theme> value={theme} onChange={setTheme} label="Theme" options={[
          { value: 'light', label: 'Light' }, { value: 'system', label: 'System' }, { value: 'dark', label: 'Dark' }]} />
      </Row>
      <Row title="Dates and times" hint="Your plan's days follow India time (IST)."><Badge>IST · UTC+5:30</Badge></Row>
    </Section>
  )
}

function StudySection() {
  const profile = usePlannerProfile()
  const answers = profile.data?.profile
  return (
    <Section id="study" title="Study plan" description="Your planner answers. Editing them updates your plan and keeps what you have finished."
      action={<ButtonLink href="/dashboard/planner/setup" variant="secondary" size="sm">{answers ? 'Edit answers' : 'Set up'}</ButtonLink>}>
      {answers ? (
        <dl className="grid gap-x-6 gap-y-3 px-5 py-4 text-sm sm:grid-cols-2">
          <Item label="Status" value={answers.status === 'student' ? `Student, year ${answers.year}` : answers.status === 'professional' ? `Professional, ${answers.experience_years} yrs` : 'Graduate'} />
          <Item label="Target role" value={answers.target_role ? ROLES[answers.target_role].label : 'Not answered'} />
          <Item label="Companies" value={(answers.company_types ?? []).map((c) => COMPANIES[c].label).join(', ')} />
          <Item label="Time" value={`${answers.weekday_hours} h weekdays, ${answers.weekend_hours} h weekend days`} />
          <Item label="Language" value={answers.language ? LANGUAGES[answers.language] : 'Not answered'} />
          <Item label="Target date" value={answers.target_date ? formatDay(answers.target_date) : 'Suggested from your year'} />
        </dl>
      ) : <p className="px-5 py-4 text-sm text-fg-muted">Not set up yet.</p>}
      <Breaks />
    </Section>
  )
}

function Item({ label, value }: { label: string; value: string }) {
  return <div><dt className="text-xs text-fg-subtle">{label}</dt><dd className="mt-0.5">{value}</dd></div>
}

type Break = { start: string; end: string; label?: string | null }

/** Exams, travel, festivals: no study is planned on those days and the work moves around them. */
function Breaks() {
  const plan = useCurrentPlan()
  const save = useSetBreaks()
  const [adding, setAdding] = useState(false)
  const [draft, setDraft] = useState<Break>({ start: '', end: '', label: '' })
  if (!plan.data) return null
  const breaks: Break[] = plan.data.busy ?? []
  const submit = (next: Break[]) => save.mutate(next, { onSuccess: () => { setAdding(false); setDraft({ start: '', end: '', label: '' }) } })
  const valid = draft.start && draft.end && draft.end >= draft.start
  return (
    <div className="border-t border-border px-5 py-4" data-testid="breaks">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="flex items-center gap-1.5 text-sm font-medium"><CalendarOff className="h-4 w-4 text-fg-subtle" aria-hidden /> Breaks</p>
          <p className="mt-0.5 text-sm text-fg-muted">Exams, travel or festivals: nothing is planned on those days, and the work moves around them.</p>
        </div>
        {!adding && <Button variant="secondary" size="sm" onClick={() => setAdding(true)}><Plus className="h-3.5 w-3.5" /> Add a break</Button>}
      </div>
      {breaks.length > 0 && (
        <ul className="mt-3 divide-y divide-border rounded-md border border-border">
          {breaks.map((b, i) => (
            <li key={`${b.start}-${i}`} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
              <span><span className="font-medium">{b.label || 'Break'}</span> <span className="text-fg-muted">· {formatDay(b.start)}{b.end !== b.start ? ` – ${formatDay(b.end)}` : ''}</span></span>
              <button type="button" aria-label={`Remove ${b.label || 'break'}`} disabled={save.isPending}
                onClick={() => submit(breaks.filter((_, j) => j !== i))} className="rounded p-1 text-fg-subtle hover:bg-subtle hover:text-fg">
                <X className="h-4 w-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {adding && (
        <div className="mt-3 grid gap-3 rounded-md border border-border p-3 sm:grid-cols-[1fr_1fr_1.3fr_auto] sm:items-end">
          <Field label="From" htmlFor="break-start"><DatePicker id="break-start" min={isoDate()} max={plan.data.target_date} value={draft.start} onChange={(v) => setDraft({ ...draft, start: v, end: !draft.end || draft.end < v ? v : draft.end })} /></Field>
          <Field label="To" htmlFor="break-end"><DatePicker id="break-end" min={draft.start || isoDate()} max={plan.data.target_date} value={draft.end} onChange={(v) => setDraft({ ...draft, end: v })} /></Field>
          <Field label="What is it? (optional)" htmlFor="break-label"><Input id="break-label" maxLength={60} placeholder="Mid-sem exams" value={draft.label ?? ''} onChange={(e) => setDraft({ ...draft, label: e.target.value })} /></Field>
          <div className="flex gap-2">
            <Button size="md" disabled={!valid} loading={save.isPending} onClick={() => submit([...breaks, { ...draft, label: draft.label?.trim() || null }])}>Save</Button>
            <Button size="md" variant="ghost" onClick={() => setAdding(false)}>Cancel</Button>
          </div>
        </div>
      )}
      {!breaks.length && !adding && <p className="mt-3 text-sm text-fg-subtle">No breaks coming up.</p>}
      {save.error && <Notice className="mt-3">{save.error.message}</Notice>}
    </div>
  )
}

function CoachSection() {
  const clear = useClearCoach()
  const [done, setDone] = useState(false)
  return (
    <Section id="coach" title="Coach">
      <Row title="Conversation history" hint="The coach keeps your conversation so it can refer back to it. Clearing it can't be undone.">
        <Button variant="secondary" loading={clear.isPending} disabled={done}
          onClick={() => confirm('Delete your whole conversation with the coach?') && clear.mutate(undefined, { onSuccess: () => setDone(true) })}>
          <MessageSquareX className="h-4 w-4" /> {done ? 'Cleared' : 'Clear history'}
        </Button>
      </Row>
    </Section>
  )
}

function DataSection() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const download = async () => {
    setBusy(true); setError('')
    try {
      const data = await api<unknown>('/me/export')
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
      const a = Object.assign(document.createElement('a'), { href: url, download: `jadui-placement-data-${isoDate()}.json` })
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not export your data.')
    } finally { setBusy(false) }
  }
  return (
    <Section id="data" title="Your data" description="Everything you create here is private to your account.">
      <Row title="Download my data" hint="Your plans, tasks, resumes (details, not the files), analyses, interviews, gaps and coach messages, as one JSON file.">
        <Button variant="secondary" onClick={download} loading={busy}><Download className="h-4 w-4" /> Download</Button>
      </Row>
      {error && <Notice className="mx-5 mb-4">{error}</Notice>}
      <div className="border-t border-border">
        <ConfirmDelete kind="data" />
      </div>
    </Section>
  )
}

function AccountSection() {
  const { signOut } = useAuth()
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  return (
    <Section id="account" title="Account" danger>
      <Row title="Sign out" hint="On this device, or on every device you're signed in on.">
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={async () => { await signOut(); router.replace('/auth/login') }}><LogOut className="h-4 w-4" /> Sign out</Button>
          <Button variant="ghost" loading={busy} onClick={async () => { setBusy(true); await signOut(true); router.replace('/auth/login') }}>Sign out everywhere</Button>
        </div>
      </Row>
      <div className="border-t border-border"><ConfirmDelete kind="account" /></div>
    </Section>
  )
}

/** "Delete all my data" (keeps the sign-in) and "Delete my account" (data + sign-in). Typed confirmation. */
function ConfirmDelete({ kind }: { kind: 'data' | 'account' }) {
  const [open, setOpen] = useState(false)
  const [typed, setTyped] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const client = useQueryClient()
  const router = useRouter()
  const { signOut } = useAuth()
  const account = kind === 'account'
  const remove = async () => {
    setBusy(true)
    try {
      await api<void>(account ? '/me/account' : '/me/data', { method: 'DELETE' })
      client.clear()
      clearSnapshots()
      if (account) { await signOut(); router.replace('/') } else router.replace('/dashboard')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not delete.')
      setBusy(false)
    }
  }
  return (
    <>
      <Row title={account ? 'Delete my account' : 'Delete all my data'}
        hint={account ? 'Deletes all your data and your sign-in account. You can sign up again later with the same email.'
          : 'Removes your resumes and files, job descriptions, analyses, interviews, plans and coach messages. Your sign-in stays.'}>
        <Button variant="danger" onClick={() => setOpen(true)}><Trash2 className="h-4 w-4" /> {account ? 'Delete account' : 'Delete data'}</Button>
      </Row>
      <Dialog open={open} onClose={() => setOpen(false)} title={account ? 'Delete your account?' : 'Delete all your data?'}
        description="This can't be undone. Download your data first if you want a copy."
        footer={<>
          <Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="danger" disabled={typed !== 'DELETE'} loading={busy} onClick={remove}>{account ? 'Delete my account' : 'Delete everything'}</Button>
        </>}>
        <Field label={<>Type <span className="font-mono">DELETE</span> to confirm</>} htmlFor={`confirm-${kind}`}>
          <Input id={`confirm-${kind}`} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
        </Field>
        {error && <Notice className="mt-3">{error}</Notice>}
      </Dialog>
    </>
  )
}
