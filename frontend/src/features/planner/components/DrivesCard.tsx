'use client'

import { useState } from 'react'
import { CalendarDays, Copy, Check, Flag, Plus, RefreshCw, Trash2 } from 'lucide-react'

import { Button, Card, DatePicker, Dialog, Field, Input, Notice, Segmented, Select } from '@/components/ui'
import type { Drive, PlanDetail } from '@/lib/api/types'
import { formatDay, isoDate } from '@/lib/utils'
import { useCalendarLink, useCalendarSettings, useSetDrives } from '../hooks'

/**
 * Drives, OAs and interviews with a date: the plan works back from each one (timed practice in its format, more
 * time for what it tests, a light day before, nothing on the day).
 */
export function DrivesCard({ plan, readOnly }: { plan: PlanDetail; readOnly: boolean }) {
  const setDrives = useSetDrives()
  const [adding, setAdding] = useState(false)
  const drives = plan.drives ?? []
  const asInput = (): Drive[] => drives.map((d) => ({ company: d.company, date: d.date, round: d.round }))
  if (readOnly && !drives.length) return null
  return (
    <Card className="p-4 sm:p-5" data-testid="drives-card">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 gap-3">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-primary-soft text-primary"><Flag className="h-4 w-4" aria-hidden /></span>
          <div className="min-w-0">
            <p className="font-medium">Drives and online tests</p>
            <p className="mt-0.5 text-sm text-fg-muted">
              {drives.length ? 'The plan works back from each date: timed practice in its format, more time for what it tests, and a light day before.'
                : 'Got a test date (TCS NQT, an Amazon OA, an interview)? Add it and the plan prepares you for it.'}
            </p>
          </div>
        </div>
        {!readOnly && <Button size="sm" variant="secondary" onClick={() => setAdding(true)} data-testid="add-drive"><Plus className="h-3.5 w-3.5" aria-hidden /> Add a date</Button>}
      </div>
      {!!drives.length && (
        <ul className="mt-3 divide-y divide-border rounded-md border border-border">
          {drives.map((d, i) => (
            <li key={`${d.company}-${d.date}`} className="flex items-center gap-3 px-3 py-2.5 text-sm">
              <div className="min-w-0 flex-1">
                <p className="font-medium">{d.company} <span className="font-normal text-fg-muted">· {d.format_label}</span></p>
                <p className="text-xs text-fg-subtle">{formatDay(d.date)} · {d.days_left === 0 ? 'today' : d.days_left === 1 ? 'tomorrow' : `in ${d.days_left} days`} · {d.about}</p>
              </div>
              {!readOnly && (
                <button type="button" aria-label={`Remove ${d.company}`} title="Remove" disabled={setDrives.isPending}
                  onClick={() => setDrives.mutate(asInput().filter((_, j) => j !== i))}
                  className="rounded p-1.5 text-fg-subtle hover:bg-subtle hover:text-fg"><Trash2 className="h-4 w-4" /></button>
              )}
            </li>
          ))}
        </ul>
      )}
      {setDrives.error && !adding && <Notice className="mt-3">{setDrives.error.message}</Notice>}
      {adding && <AddDriveDialog plan={plan} existing={asInput()} onClose={() => setAdding(false)} />}
    </Card>
  )
}

function AddDriveDialog({ plan, existing, onClose }: { plan: PlanDetail; existing: Drive[]; onClose: () => void }) {
  const setDrives = useSetDrives()
  const [company, setCompany] = useState('')
  const [date, setDate] = useState('')
  const [round, setRound] = useState<'test' | 'interview'>('test')
  const valid = company.trim() && date
  const save = () => setDrives.mutate([...existing, { company: company.trim(), date, round }], { onSuccess: onClose })
  return (
    <Dialog open onClose={onClose} title="Add a drive or test date" description="The plan adds timed practice in its format before the date."
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button disabled={!valid} loading={setDrives.isPending} onClick={save} data-testid="save-drive">Add</Button>
      </>}>
      <div className="space-y-4">
        <Field label="Company or test" htmlFor="drive-company" hint="e.g. TCS NQT, Infosys, Amazon OA">
          <Input id="drive-company" maxLength={40} value={company} onChange={(e) => setCompany(e.target.value)} />
        </Field>
        <Field label="Date" htmlFor="drive-date" hint={`Between today and your target date, ${formatDay(plan.target_date)}.`}>
          <DatePicker id="drive-date" min={isoDate()} max={plan.target_date} value={date} onChange={setDate} />
        </Field>
        <Field label="Round" htmlFor="drive-round">
          <Segmented value={round} onChange={setRound} label="Round" options={[{ value: 'test', label: 'Online test / OA' }, { value: 'interview', label: 'Interview' }]} />
        </Field>
      </div>
      {setDrives.error && <Notice className="mt-3">{setDrives.error.message}</Notice>}
    </Dialog>
  )
}

/** "Add to calendar": a private feed of your study blocks and drives, with an alert at your reminder time. */
export function CalendarButton() {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button variant="secondary" size="sm" onClick={() => setOpen(true)} data-testid="calendar-button">
        <CalendarDays className="h-3.5 w-3.5" aria-hidden /> Calendar
      </Button>
      {open && <CalendarDialog onClose={() => setOpen(false)} />}
    </>
  )
}

function CalendarDialog({ onClose }: { onClose: () => void }) {
  const link = useCalendarLink(true)
  const change = useCalendarSettings()
  const [copied, setCopied] = useState(false)
  const [time, setTime] = useState<string | null>(null)
  const data = link.data
  const copy = async () => {
    if (!data) return
    await navigator.clipboard.writeText(data.url).catch(() => undefined)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 2000)
  }
  return (
    <Dialog open onClose={onClose} title="Put your plan in your calendar"
      description="One study block a day at your reminder time, with an alert, plus your drive dates. It follows the plan when it changes."
      footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      {link.isLoading && <p className="text-sm text-fg-muted">Getting your link…</p>}
      {link.error && <Notice>{link.error.message}</Notice>}
      {data && (
        <div className="space-y-4 text-sm">
          <Field label="Reminder time (India time)" htmlFor="reminder-time" hint="Your study block starts then, and calendar apps alert you.">
            <div className="flex gap-2">
              <Select id="reminder-time" className="max-w-[9rem]" value={time ?? data.reminder_time} onChange={(e) => setTime(e.target.value)}>
                {reminderTimes(data.reminder_time).map((t) => <option key={t} value={t}>{clockLabel(t)}</option>)}
              </Select>
              <Button size="sm" variant="secondary" disabled={!time || time === data.reminder_time} loading={change.isPending && !!time}
                onClick={() => time && change.mutate({ reminder_time: time }, { onSuccess: () => setTime(null) })}>Save</Button>
            </div>
          </Field>
          <div>
            <p className="font-medium">Your private link</p>
            <div className="mt-1.5 flex gap-2">
              <Input readOnly value={data.url} aria-label="Calendar link" onFocus={(e) => e.target.select()} data-testid="calendar-url" />
              <Button size="sm" variant="secondary" onClick={copy}>{copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />} {copied ? 'Copied' : 'Copy'}</Button>
            </div>
            <ul className="mt-2 space-y-1 text-fg-muted">
              <li><span className="font-medium text-fg">Google Calendar:</span> Other calendars, +, From URL, paste the link. Google refreshes it every few hours and may not alert you for calendars added by link; the phone calendar app shows the alert.</li>
              <li><span className="font-medium text-fg">Phone or Outlook:</span> <a className="font-medium text-primary hover:underline" href={data.webcal_url}>open it in your calendar app</a>.</li>
            </ul>
          </div>
          <p className="text-xs text-fg-subtle">
            Anyone with the link can see your study plan. Shared it by mistake?{' '}
            <button type="button" className="inline-flex items-center gap-1 font-medium text-fg-muted underline hover:text-fg" disabled={change.isPending}
              onClick={() => change.mutate({ reset: true })}><RefreshCw className="h-3 w-3" aria-hidden /> Make a new link</button> (the old one stops working).
          </p>
          {change.error && <Notice>{change.error.message}</Notice>}
        </div>
      )}
    </Dialog>
  )
}

/** Reminder times every 30 minutes from 5 am to 11:30 pm, plus your saved time if it's off the grid. */
function reminderTimes(current: string) {
  const grid = Array.from({ length: 38 }, (_, i) => `${String(5 + Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}`)
  return grid.includes(current) ? grid : [...grid, current].sort()
}

function clockLabel(hhmm: string) {
  const [h, m] = hhmm.split(':').map(Number)
  return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${h < 12 ? 'am' : 'pm'}`
}
