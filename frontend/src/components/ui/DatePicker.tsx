'use client'

/**
 * Date and month pickers that match the app theme (the browser's own pickers ignore it and look different in
 * every browser). The calendar opens in a popover in the top layer, so it is never clipped by a dialog or card.
 * Values are ISO strings: "2026-12-24" for dates, "2027-06" for months; "" means empty.
 */
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react'

import { cn, isoDate } from '@/lib/utils'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const MONTHS_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
  'November', 'December']
const WEEKDAYS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']

const trigger = 'flex h-9 w-full items-center gap-2 rounded-md border border-border-strong bg-surface px-3 text-left text-sm ' +
  'text-fg focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/25 disabled:opacity-60'

const pad = (n: number) => String(n).padStart(2, '0')
const iso = (y: number, m: number, d: number) => `${y}-${pad(m + 1)}-${pad(d)}`
const parse = (value: string) => ({ y: Number(value.slice(0, 4)), m: Number(value.slice(5, 7)) - 1, d: Number(value.slice(8, 10)) || 1 })
const addDays = (value: string, days: number) => {
  const { y, m, d } = parse(value)
  return isoDate(new Date(y, m, d + days))
}
const addMonths = (value: string, months: number) => {
  const { y, m, d } = parse(value)
  const last = new Date(y, m + months + 1, 0).getDate()
  return iso(new Date(y, m + months, 1).getFullYear(), new Date(y, m + months, 1).getMonth(), Math.min(d, last))
}
const clamp = (value: string, min?: string, max?: string) => (min && value < min ? min : max && value > max ? max : value)

export function formatLong(value: string) {
  const { y, m, d } = parse(value)
  return `${d} ${MONTHS[m]} ${y}`
}

/** The popover shell: placed under its trigger (or above, if there's no room), closed by Esc or a click outside. */
function usePopover() {
  const button = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)

  const place = useCallback(() => {
    const b = button.current?.getBoundingClientRect()
    const p = panel.current
    if (!b || !p) return
    const width = p.offsetWidth, height = p.offsetHeight
    const below = b.bottom + 6 + height <= window.innerHeight || b.top < height + 6
    p.style.left = `${Math.max(8, Math.min(b.left, window.innerWidth - width - 8))}px`
    p.style.top = `${below ? b.bottom + 6 : b.top - height - 6}px`
  }, [])

  const show = () => {
    const p = panel.current
    if (!p) return
    if (!p.matches(':popover-open')) p.showPopover()
    place()
    setOpen(true)
  }
  const hide = useCallback(() => {
    const p = panel.current
    if (p?.matches(':popover-open')) p.hidePopover()
    setOpen(false)
    button.current?.focus()
  }, [])

  useEffect(() => {
    const p = panel.current
    if (!p) return
    const onToggle = (e: Event) => setOpen((e as ToggleEvent).newState === 'open')
    p.addEventListener('toggle', onToggle)
    return () => p.removeEventListener('toggle', onToggle)
  }, [])

  useEffect(() => {
    if (!open) return
    const onMove = (e: Event) => { if (!panel.current?.contains(e.target as Node)) place() }
    window.addEventListener('resize', onMove)
    window.addEventListener('scroll', onMove, true)
    return () => { window.removeEventListener('resize', onMove); window.removeEventListener('scroll', onMove, true) }
  }, [open, place])

  return { button, panel, open, show, hide }
}

function Panel({ panelRef, label, children }: { panelRef: React.RefObject<HTMLDivElement>; label: string; children: ReactNode }) {
  return (
    <div ref={panelRef} popover="auto" role="dialog" aria-label={label}
      className="fixed inset-auto m-0 w-[17.5rem] rounded-lg border border-border bg-surface p-3 text-fg shadow-pop">
      {children}
    </div>
  )
}

function NavButton({ onClick, disabled, label, children }: { onClick: () => void; disabled?: boolean; label: string; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} aria-label={label}
      className="flex h-8 w-8 items-center justify-center rounded-md text-fg-muted hover:bg-subtle hover:text-fg disabled:pointer-events-none disabled:opacity-30">
      {children}
    </button>
  )
}

type DateProps = {
  value: string; onChange: (value: string) => void; min?: string; max?: string; id?: string; placeholder?: string
  className?: string; disabled?: boolean; clearable?: boolean; 'aria-label'?: string; 'data-testid'?: string
}

/** A date field. Arrow keys move by day / week, Page Up / Down by month, Enter picks, Esc closes. */
export function DatePicker({ value, onChange, min, max, id, placeholder = 'Pick a date', className, disabled, clearable,
  'aria-label': ariaLabel, 'data-testid': testId }: DateProps) {
  const { button, panel, open, show, hide } = usePopover()
  const today = isoDate()
  const [focus, setFocus] = useState(clamp(value || today, min, max))
  const grid = useRef<HTMLDivElement>(null)
  const title = useId()

  useEffect(() => { if (open) setFocus(clamp(value || today, min, max)) }, [open]) // eslint-disable-line react-hooks/exhaustive-deps
  useLayoutEffect(() => {
    if (open) grid.current?.querySelector<HTMLButtonElement>(`[data-date="${focus}"]`)?.focus()
  }, [open, focus])

  const { y, m } = parse(focus)
  const lead = (new Date(y, m, 1).getDay() + 6) % 7
  const days = new Date(y, m + 1, 0).getDate()
  const cells = [...Array(lead).fill(null), ...Array.from({ length: days }, (_, i) => iso(y, m, i + 1))]
  const allowed = (day: string) => (!min || day >= min) && (!max || day <= max)
  const pick = (day: string) => { onChange(day); hide() }
  const move = (to: string) => setFocus(clamp(to, min, max))

  const onKey = (e: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key]
    if (step) move(addDays(focus, step))
    else if (e.key === 'PageUp' || e.key === 'PageDown') move(addMonths(focus, e.key === 'PageUp' ? -1 : 1))
    else if (e.key === 'Home') move(addDays(focus, -((new Date(y, m, parse(focus).d).getDay() + 6) % 7)))
    else if (e.key === 'End') move(addDays(focus, 6 - ((new Date(y, m, parse(focus).d).getDay() + 6) % 7)))
    else return
    e.preventDefault()
  }

  return (
    <div className={cn('relative', className)}>
      <button ref={button} id={id} type="button" disabled={disabled} onClick={() => (open ? hide() : show())}
        aria-haspopup="dialog" aria-expanded={open} aria-label={ariaLabel ? `${ariaLabel}${value ? `: ${formatLong(value)}` : ''}` : undefined}
        data-testid={testId} data-value={value} className={trigger}>
        <CalendarDays className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden />
        <span className={cn('truncate', !value && 'text-fg-subtle')}>{value ? formatLong(value) : placeholder}</span>
      </button>
      <Panel panelRef={panel} label="Choose a date">
        <div className="mb-2 flex items-center justify-between">
          <NavButton label="Previous month" onClick={() => move(addMonths(focus, -1))} disabled={Boolean(min && iso(y, m, 1) <= min)}>
            <ChevronLeft className="h-4 w-4" />
          </NavButton>
          <p id={title} className="text-sm font-semibold" aria-live="polite">{MONTHS_LONG[m]} {y}</p>
          <NavButton label="Next month" onClick={() => move(addMonths(focus, 1))} disabled={Boolean(max && iso(y, m, days) >= max)}>
            <ChevronRight className="h-4 w-4" />
          </NavButton>
        </div>
        <div className="grid grid-cols-7 text-center text-[11px] font-medium text-fg-subtle" aria-hidden>
          {WEEKDAYS.map((d) => <span key={d} className="py-1">{d}</span>)}
        </div>
        <div ref={grid} role="group" aria-labelledby={title} onKeyDown={onKey} className="grid grid-cols-7 gap-y-0.5">
          {cells.map((day, i) => day === null ? <span key={`x${i}`} /> : (
            <button key={day} type="button" data-date={day} disabled={!allowed(day)} tabIndex={day === focus ? 0 : -1}
              aria-pressed={day === value} aria-current={day === today ? 'date' : undefined} aria-label={formatLong(day)}
              onClick={() => pick(day)}
              className={cn('mx-auto flex h-9 w-9 items-center justify-center rounded-md text-sm tabular-nums transition-colors',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 disabled:pointer-events-none disabled:text-fg-subtle disabled:opacity-40',
                day === value ? 'bg-primary font-semibold text-primary-fg' : 'hover:bg-subtle',
                day === today && day !== value && 'font-semibold text-primary ring-1 ring-inset ring-primary/40')}>
              {Number(day.slice(8))}
            </button>
          ))}
        </div>
        <div className="mt-2 flex items-center justify-between border-t border-border pt-2 text-sm">
          {clearable && value ? (
            <button type="button" className="rounded px-2 py-1 text-fg-muted hover:bg-subtle hover:text-fg" onClick={() => pick('')}>Clear</button>
          ) : <span />}
          {allowed(today) && (
            <button type="button" className="rounded px-2 py-1 font-medium text-primary hover:bg-primary-soft" onClick={() => pick(today)}>Today</button>
          )}
        </div>
      </Panel>
    </div>
  )
}

type MonthProps = Omit<DateProps, 'min' | 'max'> & { min?: string; max?: string }

/** A month field ("2027-06"): a year stepper over a grid of twelve months. */
export function MonthPicker({ value, onChange, min, max, id, placeholder = 'Pick a month', className, disabled, clearable,
  'aria-label': ariaLabel, 'data-testid': testId }: MonthProps) {
  const { button, panel, open, show, hide } = usePopover()
  const current = isoDate().slice(0, 7)
  const [year, setYear] = useState(Number((value || current).slice(0, 4)))
  const grid = useRef<HTMLDivElement>(null)

  useEffect(() => { if (open) setYear(Number((value || current).slice(0, 4))) }, [open]) // eslint-disable-line react-hooks/exhaustive-deps
  useLayoutEffect(() => {
    if (!open) return
    const target = grid.current?.querySelector<HTMLButtonElement>('[aria-pressed="true"]:not(:disabled)')
      ?? grid.current?.querySelector<HTMLButtonElement>('button:not(:disabled)')
    target?.focus()
  }, [open, year])

  const label = (v: string) => `${MONTHS_LONG[Number(v.slice(5, 7)) - 1]} ${v.slice(0, 4)}`
  const allowed = (v: string) => (!min || v >= min) && (!max || v <= max)
  const pick = (v: string) => { onChange(v); hide() }
  const onKey = (e: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -3, ArrowDown: 3 }[e.key]
    if (!step) return
    e.preventDefault()
    const buttons = [...(grid.current?.querySelectorAll<HTMLButtonElement>('button') ?? [])]
    const at = buttons.indexOf(document.activeElement as HTMLButtonElement)
    for (let i = at + step; i >= 0 && i < buttons.length; i += step) {
      if (!buttons[i].disabled) { buttons[i].focus(); break }
    }
  }

  return (
    <div className={cn('relative', className)}>
      <button ref={button} id={id} type="button" disabled={disabled} onClick={() => (open ? hide() : show())}
        aria-haspopup="dialog" aria-expanded={open} aria-label={ariaLabel ? `${ariaLabel}${value ? `: ${label(value)}` : ''}` : undefined}
        data-testid={testId} data-value={value} className={trigger}>
        <CalendarDays className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden />
        <span className={cn('truncate', !value && 'text-fg-subtle')}>{value ? label(value) : placeholder}</span>
      </button>
      <Panel panelRef={panel} label="Choose a month">
        <div className="mb-2 flex items-center justify-between">
          <NavButton label="Previous year" onClick={() => setYear(year - 1)} disabled={Boolean(min && year <= Number(min.slice(0, 4)))}>
            <ChevronLeft className="h-4 w-4" />
          </NavButton>
          <p className="tabular-nums text-sm font-semibold" aria-live="polite">{year}</p>
          <NavButton label="Next year" onClick={() => setYear(year + 1)} disabled={Boolean(max && year >= Number(max.slice(0, 4)))}>
            <ChevronRight className="h-4 w-4" />
          </NavButton>
        </div>
        <div ref={grid} onKeyDown={onKey} className="grid grid-cols-3 gap-1.5">
          {MONTHS.map((name, i) => {
            const v = `${year}-${pad(i + 1)}`
            return (
              <button key={v} type="button" disabled={!allowed(v)} aria-pressed={v === value} aria-label={label(v)} onClick={() => pick(v)}
                className={cn('h-10 rounded-md text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60',
                  'disabled:pointer-events-none disabled:text-fg-subtle disabled:opacity-40',
                  v === value ? 'bg-primary font-semibold text-primary-fg' : 'hover:bg-subtle',
                  v === current && v !== value && 'font-semibold text-primary ring-1 ring-inset ring-primary/40')}>
                {name}
              </button>
            )
          })}
        </div>
        {clearable && value && (
          <div className="mt-2 border-t border-border pt-2 text-sm">
            <button type="button" className="rounded px-2 py-1 text-fg-muted hover:bg-subtle hover:text-fg" onClick={() => pick('')}>Clear</button>
          </div>
        )}
      </Panel>
    </div>
  )
}
