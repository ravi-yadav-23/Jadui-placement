'use client'

import { useRouter, useSearchParams } from 'next/navigation'
import { useEffect, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Check, Plus, Sparkles, Trash2, X } from 'lucide-react'

import { Badge, Button, Card, Checkbox, ChoiceCard, Field, Input, Notice, Progress, Segmented, Select, Spinner } from '@/components/ui'
import type { PlannerProfile, PlanPreview, ProfileSuggestions } from '@/lib/api/types'
import { cn, formatDay, formatMinutes, isoDate } from '@/lib/utils'
import { useCreatePlan, useCurrentPlan, usePlannerProfile, usePreviewPlan, useUpdatePlan } from '../hooks'
import { BLOCKERS, BRANCHES, COMPANIES, HISTORY, LANGUAGES, RATING_LABELS, RATING_SUBJECTS, ROLES, subjectLabel, WORRIES } from '../labels'

type Form = PlannerProfile
const STEPS = ['About you', 'Your goal', 'Your week', 'How you study', 'Where you stand', 'What we already know', 'Preview'] as const

/** What the coach "says" at the top of each step: one line on why we ask. */
const INTROS = [
  "Hi! I'll build a day-by-day plan around your life, not a generic list. First, where are you right now?",
  'Where do you want to get to? Your target decides how deep each subject goes.',
  "Let's be honest about time. I plan with a bit less than you say, because life happens.",
  "Everyone studies differently. These answers change how your days are shaped, not what you're tested on.",
  "Where are you starting from? Topics you know get less time; what worries you gets more.",
  'This comes from your resume and mock interviews. I only use what you actually wrote or scored.',
  "Here's your plan. After you create it, I'll tailor the topics to your target and resume.",
] as const

const DEFAULTS: Form = {
  status: 'student', degree: 'btech', year: 3, goal: 'placement', company_types: ['product'], target_role: 'sde',
  target_level: 'entry', weekday_hours: 2, weekend_hours: 4, rest_day: 'none', busy: [], study_time: 'evening',
  session_minutes: 60, learn_by: 'video', blockers: [], language: 'python', language_comfort: 2, ratings: {},
  problems_solved: '0', projects: 0, projects_deployed: false, interview_history: 'none', worries: [],
  target_companies: [], include_gaps: [], stack: [],
}

/** The questionnaire. Every question changes the plan (see docs/plans/2026-11-25-task-planner-plan.md §4). */
export function SetupWizard() {
  const router = useRouter()
  const saved = usePlannerProfile()
  const preview = usePreviewPlan()
  const create = useCreatePlan()
  const update = useUpdatePlan()
  const current = useCurrentPlan()
  const [step, setStep] = useState(0)
  const [form, setForm] = useState<Form | null>(null)
  // With a plan already running, new answers update THAT plan (progress kept). "Start over" archives it instead.
  const params = useSearchParams()
  const [fresh, setFresh] = useState(params.get('fresh') === '1')
  const editing = Boolean(current.data) && !current.isPlaceholderData && !fresh
  const save = editing ? update : create

  useEffect(() => {
    if (!saved.data || form) return
    const s = saved.data.suggestions
    setForm(saved.data.profile ? { ...DEFAULTS, ...saved.data.profile } : {
      ...DEFAULTS,
      projects: s.projects ?? 0,
      stack: (s.stack ?? []).slice(0, 10),
      ratings: s.ratings as Form['ratings'],
      include_gaps: s.gaps ?? [],
    })
  }, [saved.data, form])

  if (saved.isLoading || current.isLoading || !form) return <Spinner label="Loading your answers…" />
  const set = (patch: Partial<Form>) => setForm({ ...form, ...patch })
  const error = validate(step, form)
  const next = () => {
    if (step === STEPS.length - 2) preview.mutate(form)
    setStep(step + 1)
    window.scrollTo({ top: 0 })
  }

  return (
    <div className="mx-auto max-w-2xl">
      <div className="mb-5">
        <p className="text-sm text-fg-muted">Step {step + 1} of {STEPS.length}</p>
        <h1 className="mt-1 text-2xl">{STEPS[step]}</h1>
        <Progress value={step + 1} max={STEPS.length} className="mt-3" label="Setup progress" />
      </div>

      <div className="mb-4 flex items-start gap-3">
        <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-primary-soft text-primary" aria-hidden>
          <Sparkles className="h-3.5 w-3.5" />
        </span>
        <p className="rounded-lg rounded-tl-sm bg-subtle px-3.5 py-2.5 text-sm">
          {step === STEPS.length - 1 && editing
            ? "Here's your plan with the new answers. Everything you've ticked stays done; only the coming days change."
            : INTROS[step]}
        </p>
      </div>

      <Card className="p-5 sm:p-6">
        {step === 0 && <AboutYou form={form} set={set} />}
        {step === 1 && <Target form={form} set={set} />}
        {step === 2 && <Time form={form} set={set} />}
        {step === 3 && <Study form={form} set={set} />}
        {step === 4 && <Skills form={form} set={set} />}
        {step === 5 && <Known form={form} set={set} suggestions={saved.data!.suggestions} />}
        {step === 6 && <PreviewStep preview={preview.data} loading={preview.isPending} error={preview.error?.message} />}
      </Card>

      {step === STEPS.length - 1 && current.data && !current.isPlaceholderData && (
        <div className="mt-4 rounded-md border border-border px-4 py-3 text-sm" data-testid="plan-mode">
          {editing ? (
            <p className="text-fg-muted">This updates your current plan and keeps your progress.{' '}
              <button type="button" className="font-medium text-primary hover:underline" onClick={() => setFresh(true)}>Start over with a new plan instead</button>
            </p>
          ) : (
            <p className="text-fg-muted">This starts a new plan from today. Your current plan is archived with its history.{' '}
              <button type="button" className="font-medium text-primary hover:underline" onClick={() => setFresh(false)}>Update the current plan instead</button>
            </p>
          )}
        </div>
      )}
      {save.error && <Notice className="mt-4">{save.error.message}</Notice>}
      <div className="mt-5 flex items-center justify-between">
        <Button variant="ghost" onClick={() => (step ? setStep(step - 1) : router.back())}>
          <ArrowLeft className="h-4 w-4" /> {step ? 'Back' : 'Cancel'}
        </Button>
        {step < STEPS.length - 1 ? (
          <div className="flex items-center gap-3">
            {error && <span className="text-xs text-fg-subtle">{error}</span>}
            <Button onClick={next} disabled={Boolean(error)} data-testid="wizard-next">Continue <ArrowRight className="h-4 w-4" /></Button>
          </div>
        ) : (
          <Button onClick={() => save.mutate(form, { onSuccess: () => router.push('/dashboard/planner') })}
            loading={save.isPending} disabled={!preview.data} data-testid="create-plan">
            <Check className="h-4 w-4" /> {editing ? 'Update my plan' : 'Create my plan'}
          </Button>
        )}
      </div>
    </div>
  )
}

function validate(step: number, f: Form): string | null {
  if (step === 0 && f.status === 'student' && (!f.year || !f.goal)) return 'Choose your year and goal'
  if (step === 0 && f.status === 'professional' && (f.experience_years === null || f.experience_years === undefined)) return 'Choose your experience'
  if (step === 1 && !f.company_types?.length) return 'Choose at least one company type'
  if (step === 1 && f.company_types?.includes('core') && f.branch !== 'ece' && f.branch !== 'eee') return 'The core-company track is for ECE and EEE: choose your branch in step 1, or untick core'
  if (step === 2 && f.weekday_hours * 5 + f.weekend_hours * 2 < 1) return 'Plan at least one hour per week'
  return null
}

type StepProps = { form: Form; set: (patch: Partial<Form>) => void }

function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="space-y-2.5 [&+&]:mt-6">
      <div>
        <h2 className="text-sm font-semibold">{title}</h2>
        {hint && <p className="text-xs text-fg-muted">{hint}</p>}
      </div>
      {children}
    </section>
  )
}

function toggle<T>(list: T[], item: T, max = 99): T[] {
  return list.includes(item) ? list.filter((x) => x !== item) : [...list, item].slice(-max)
}

function AboutYou({ form, set }: StepProps) {
  const experience = form.experience_years ?? null
  return (
    <>
      <Section title="Where are you right now?">
        <div className="grid gap-2 sm:grid-cols-3">
          {([['student', 'College student', 'Still studying'], ['graduate', 'Graduate', 'Looking for a first job'],
            ['professional', 'Working, 0-3 years', 'Want to switch or grow']] as const).map(([value, title, hint]) => (
            <ChoiceCard key={value} selected={form.status === value} onClick={() => set({ status: value })} title={title} description={hint} />
          ))}
        </div>
      </Section>
      {form.status !== 'professional' && (
        <Section title="Degree" hint="BCA and B.Sc students get extra time on CS fundamentals, which some syllabi skip.">
          <Select value={form.degree ?? 'btech'} onChange={(e) => set({ degree: e.target.value as Form['degree'] })} aria-label="Degree" className="max-w-xs">
            <option value="btech">B.Tech / BE</option><option value="bca">BCA</option><option value="mca">MCA</option>
            <option value="mtech">M.Tech</option><option value="bsc">B.Sc</option><option value="other">Other</option>
          </Select>
        </Section>
      )}
      {form.status !== 'professional' && (form.degree ?? 'btech') in { btech: 1, mtech: 1 } && (
        <Section title="Branch" hint="ECE and EEE students can add a core-company track (their branch subjects) in the next step.">
          <Select value={form.branch ?? ''} onChange={(e) => set({ branch: (e.target.value || null) as Form['branch'] })} aria-label="Branch" className="max-w-xs">
            <option value="">Choose your branch</option>
            {(Object.keys(BRANCHES) as (keyof typeof BRANCHES)[]).map((b) => <option key={b} value={b}>{BRANCHES[b]}</option>)}
          </Select>
        </Section>
      )}
      {form.status === 'student' && (
        <>
          <Section title="Which year are you in?" hint="Earlier years get a longer, lighter plan focused on foundations.">
            <Segmented value={form.year ?? 3} onChange={(year) => set({ year })} label="Year of study"
              options={[1, 2, 3, 4, 5].map((y) => ({ value: y, label: `${y}${['st', 'nd', 'rd', 'th', 'th'][y - 1]} year` }))} />
          </Section>
          <Section title="What are you preparing for?">
            <Segmented value={form.goal ?? 'placement'} onChange={(goal) => set({ goal })} label="Goal"
              options={[{ value: 'internship', label: 'Internship' }, { value: 'placement', label: 'Full-time placement' }]} />
          </Section>
        </>
      )}
      {form.status !== 'professional' && (
        <Section title="When do you graduate?" hint="Optional (month and year). Helps us tailor the plan to your hiring season.">
          <Input type="month" className="max-w-xs" value={form.graduation ?? ''} onChange={(e) => set({ graduation: e.target.value || null })} aria-label="Graduation month" />
        </Section>
      )}
      {form.status === 'professional' && (
        <>
          <Section title="How long have you been working?" hint="We focus on the first three years for now.">
            <Segmented value={experience ?? -1} label="Years of experience"
              onChange={(v) => set({ experience_years: v, target_level: v >= 2 ? 'mid' : 'entry' })}
              options={[{ value: 0.5, label: 'Under 1 year' }, { value: 1, label: '1-2 years' }, { value: 2, label: '2-3 years' }, { value: 3, label: '3 years' }]} />
          </Section>
          <Section title="Your current role and stack" hint="Stack as a comma-separated list, e.g. Java, Spring Boot, MySQL.">
            <div className="grid gap-2 sm:grid-cols-2">
              <Input placeholder="e.g. Backend Engineer" value={form.current_role ?? ''} onChange={(e) => set({ current_role: e.target.value || null })} aria-label="Current role" />
              <Input placeholder="Your stack" value={(form.stack ?? []).join(', ')} aria-label="Stack"
                onChange={(e) => set({ stack: e.target.value.split(',').map((s) => s.trim()).filter(Boolean).slice(0, 20) })} />
            </div>
          </Section>
        </>
      )}
    </>
  )
}

function Target({ form, set }: StepProps) {
  const types = form.company_types ?? []
  const [company, setCompany] = useState('')
  const companies = form.target_companies ?? []
  const addCompany = () => {
    const name = company.trim()
    if (name && !companies.includes(name)) set({ target_companies: [...companies, name].slice(0, 6) })
    setCompany('')
  }
  return (
    <>
      <Section title="Which role are you aiming for?">
        <div className="grid gap-2 sm:grid-cols-3">
          {(Object.keys(ROLES) as (keyof typeof ROLES)[]).map((r) => (
            <ChoiceCard key={r} selected={form.target_role === r} onClick={() => set({ target_role: r })} title={ROLES[r].label} description={ROLES[r].hint} />
          ))}
        </div>
      </Section>
      {form.status === 'professional' ? (
        <Section title="Which interviews are you preparing for?" hint="Design rounds usually start around two years of experience.">
          <Segmented value={form.target_level === 'mid' ? 'mid' : 'entry'} onChange={(target_level) => set({ target_level })} label="Target level" options={[
            { value: 'entry', label: 'SDE-1: coding + fundamentals' }, { value: 'mid', label: 'SDE-1/2: coding + design rounds' }]} />
        </Section>
      ) : <p className="mt-6 text-sm text-fg-muted">Students and graduates prepare for entry-level roles.</p>}
      <Section title="Which kind of companies?" hint="Pick all that apply. Service companies add aptitude; product companies go deeper in each subject.">
        <div className="grid gap-2 sm:grid-cols-3">
          {(Object.keys(COMPANIES) as (keyof typeof COMPANIES)[]).filter((c) => c !== 'core' || form.branch === 'ece' || form.branch === 'eee' || types.includes('core')).map((c) => (
            <ChoiceCard key={c} selected={types.includes(c)} onClick={() => set({ company_types: toggle(types, c) })} title={COMPANIES[c].label} description={COMPANIES[c].hint} />
          ))}
        </div>
      </Section>
      <Section title="Any dream companies?" hint="Optional, up to six. Used to tailor which subtopics get more time.">
        <div className="flex gap-2">
          <Input className="max-w-xs" placeholder="e.g. Razorpay" value={company} maxLength={40} aria-label="Company name"
            onChange={(e) => setCompany(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addCompany() } }} />
          <Button variant="secondary" size="sm" onClick={addCompany} disabled={!company.trim() || companies.length >= 6}><Plus className="h-3.5 w-3.5" /> Add</Button>
        </div>
        {companies.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {companies.map((c) => (
              <button key={c} type="button" onClick={() => set({ target_companies: companies.filter((x) => x !== c) })}
                className="inline-flex items-center gap-1 rounded-full bg-subtle px-2.5 py-1 text-xs hover:bg-border" aria-label={`Remove ${c}`}>
                {c} <X className="h-3 w-3" aria-hidden />
              </button>
            ))}
          </div>
        )}
      </Section>
      <Section title="When are your interviews?" hint="Your placement drive or interview date. Leave it empty and we'll suggest one from your year.">
        <Input type="date" className="max-w-xs" min={isoDate(new Date(Date.now() + 7 * 864e5))} value={form.target_date ?? ''}
          onChange={(e) => set({ target_date: e.target.value || null })} aria-label="Target date" />
      </Section>
    </>
  )
}

function Time({ form, set }: StepProps) {
  const busy = form.busy ?? []
  const updateBusy = (i: number, patch: Partial<(typeof busy)[number]>) => set({ busy: busy.map((b, j) => (j === i ? { ...b, ...patch } : b)) })
  const week = form.weekday_hours * 5 + form.weekend_hours * 2
  return (
    <>
      <Section title="How many hours can you really study?" hint="Count the time you'd actually sit down, not the ideal. Weekly check-ins adjust this later.">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Each weekday (Mon-Fri)" htmlFor="weekday">
            <Input id="weekday" type="number" min={0} max={8} step={0.5} value={form.weekday_hours} onChange={(e) => set({ weekday_hours: Number(e.target.value) })} />
          </Field>
          <Field label="Each weekend day" hint="Weekends get the long tasks: projects, design, mocks." htmlFor="weekend">
            <Input id="weekend" type="number" min={0} max={10} step={0.5} value={form.weekend_hours} onChange={(e) => set({ weekend_hours: Number(e.target.value) })} />
          </Field>
        </div>
        <p className="text-sm text-fg-muted">That&apos;s <span className="tabular font-medium text-fg">{week} hours</span> a week.</p>
      </Section>
      <Section title="A day off each week?">
        <Select value={form.rest_day ?? 'none'} onChange={(e) => set({ rest_day: e.target.value as Form['rest_day'] })} className="max-w-xs" aria-label="Rest day">
          <option value="none">No rest day</option>
          {['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'].map((d) => <option key={d} value={d}>{d[0].toUpperCase() + d.slice(1)}day</option>)}
        </Select>
      </Section>
      <Section title="Busy dates coming up?" hint="Exams, travel, festivals: nothing is planned on these days.">
        <ul className="space-y-2">
          {busy.map((b, i) => (
            <li key={i} className="flex flex-wrap items-center gap-2">
              <Input type="date" className="w-40" value={b.start} onChange={(e) => updateBusy(i, { start: e.target.value })} aria-label="From" />
              <span className="text-fg-subtle">to</span>
              <Input type="date" className="w-40" value={b.end} onChange={(e) => updateBusy(i, { end: e.target.value })} aria-label="To" />
              <Input className="w-36" placeholder="e.g. Mid-sems" value={b.label ?? ''} onChange={(e) => updateBusy(i, { label: e.target.value })} aria-label="Label" />
              <button type="button" onClick={() => set({ busy: busy.filter((_, j) => j !== i) })} className="rounded p-1.5 text-fg-subtle hover:bg-subtle" aria-label="Remove">
                <Trash2 className="h-4 w-4" />
              </button>
            </li>
          ))}
        </ul>
        <Button variant="secondary" size="sm" onClick={() => set({ busy: [...busy, { start: isoDate(), end: isoDate(), label: '' }] })}>
          <Plus className="h-3.5 w-3.5" /> Add busy dates
        </Button>
      </Section>
    </>
  )
}

function Study({ form, set }: StepProps) {
  const blockers = form.blockers ?? []
  return (
    <>
      <Section title="How long can you focus before you need a break?" hint="No session in your plan will be longer than this (projects and design get up to twice as long).">
        <Segmented value={form.session_minutes ?? 60} onChange={(session_minutes) => set({ session_minutes })} label="Session length" options={[
          { value: 30, label: '30 min' }, { value: 45, label: '45 min' }, { value: 60, label: '1 hour' }, { value: 90, label: '1.5 hours' }]} />
      </Section>
      <Section title="When you learn something new, what do you open first?" hint="We put that kind of resource first on every task, and always add the other one.">
        <div className="grid gap-2 sm:grid-cols-3">
          {([['video', 'A video', 'Watch it explained'], ['reading', 'An article', 'Read notes at my pace'], ['doing', 'A problem', 'Try first, read when stuck']] as const).map(([value, title, hint]) => (
            <ChoiceCard key={value} selected={form.learn_by === value} onClick={() => set({ learn_by: value })} title={title} description={hint} />
          ))}
        </div>
      </Section>
      <Section title="What usually gets in the way?" hint="Pick any. Each one changes how your plan is built.">
        <div className="grid gap-2 sm:grid-cols-2">
          {(Object.keys(BLOCKERS) as (keyof typeof BLOCKERS)[]).map((b) => (
            <ChoiceCard key={b} selected={blockers.includes(b)} onClick={() => set({ blockers: toggle(blockers, b) })}
              title={BLOCKERS[b].label} description={BLOCKERS[b].effect} />
          ))}
        </div>
      </Section>
    </>
  )
}

function Skills({ form, set }: StepProps) {
  const ratings = (form.ratings ?? {}) as Record<string, number>
  const worries = form.worries ?? []
  return (
    <>
      <Section title="Which language will you code interviews in?">
        <div className="flex flex-wrap items-center gap-3">
          <Select value={form.language ?? 'python'} onChange={(e) => set({ language: e.target.value as Form['language'] })} className="w-40" aria-label="Language">
            {Object.entries(LANGUAGES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Segmented size="sm" value={form.language_comfort ?? 2} onChange={(language_comfort) => set({ language_comfort })} label="Comfort with the language"
            options={[{ value: 1, label: 'Just started' }, { value: 2, label: 'Basics' }, { value: 3, label: 'Comfortable' }, { value: 4, label: 'Strong' }]} />
        </div>
        <p className="text-xs text-fg-muted">&quot;Just started&quot; or &quot;Basics&quot; adds a short module on using the language for DSA.</p>
      </Section>
      <Section title="How well do you know each subject?" hint="Topics you know well get less time. Mock interview scores can override this.">
        <div className="space-y-2">
          {RATING_SUBJECTS.filter(([key]) => key !== 'aptitude' || form.company_types?.includes('service')).map(([key, label]) => (
            <div key={key} className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm">{label}</span>
              <Segmented size="sm" value={ratings[key] ?? 0} label={label}
                onChange={(v) => set({ ratings: { ...ratings, [key]: v } as Form['ratings'] })}
                options={RATING_LABELS.map((l, i) => ({ value: i, label: l }))} />
            </div>
          ))}
        </div>
      </Section>
      <Section title="Which part worries you most?" hint="Pick up to two. They get a bigger share of your time.">
        <div className="flex flex-wrap gap-2">
          {(Object.keys(WORRIES) as (keyof typeof WORRIES)[]).map((w) => (
            <button key={w} type="button" aria-pressed={worries.includes(w)} onClick={() => set({ worries: toggle(worries, w, 2) })}
              className={cn('rounded-full border px-3 py-1.5 text-sm transition-colors', worries.includes(w) ? 'border-primary bg-primary-soft text-primary-soft-fg' : 'border-border hover:border-border-strong')}>
              {WORRIES[w]}
            </button>
          ))}
        </div>
      </Section>
      <Section title="Have you interviewed before? How did it go?">
        <div className="grid gap-2 sm:grid-cols-2">
          {(Object.keys(HISTORY) as (keyof typeof HISTORY)[]).map((h) => (
            <ChoiceCard key={h} selected={form.interview_history === h} onClick={() => set({ interview_history: h })} title={HISTORY[h].label} description={HISTORY[h].effect} />
          ))}
        </div>
      </Section>
      <Section title="Coding problems solved so far (any site)">
        <Segmented value={form.problems_solved ?? '0'} onChange={(problems_solved) => set({ problems_solved })} label="Problems solved" options={[
          { value: '0', label: 'None' }, { value: 'lt50', label: 'Under 50' }, { value: '50_150', label: '50-150' }, { value: '150_300', label: '150-300' }, { value: '300_plus', label: '300+' }]} />
      </Section>
      <Section title="Projects you've built">
        <div className="flex flex-wrap items-center gap-4">
          <Segmented value={form.projects ?? 0} onChange={(projects) => set({ projects })} label="Projects"
            options={[0, 1, 2, 3].map((n) => ({ value: n, label: n === 3 ? '3+' : String(n) }))} />
          <Checkbox checked={Boolean(form.projects_deployed)} onChange={(projects_deployed) => set({ projects_deployed })} label="At least one is deployed / used by people" />
        </div>
      </Section>
    </>
  )
}

function Known({ form, set, suggestions: raw }: StepProps & { suggestions: ProfileSuggestions }) {
  const suggestions = { ...raw, gaps: raw.gaps ?? [], stack: raw.stack ?? [], interview_topics: raw.interview_topics ?? {} }
  const gaps = form.include_gaps ?? []
  const nothing = !suggestions.resume_title && !suggestions.gaps.length && !Object.keys(suggestions.interview_topics).length
  return (
    <>
      {nothing && <p className="text-sm text-fg-muted">Nothing yet. Once you upload a resume or take a mock interview, your gaps and scores show up here and shape the plan. You can continue.</p>}
      {suggestions.resume_title && (
        <Section title="From your resume" hint={`${suggestions.resume_title}: the tailoring step marks topics you already use as "quick review". It never assumes skills you didn't write.`}>
          <p className="text-sm text-fg-muted">{suggestions.projects ?? 0} project(s) found{suggestions.stack.length ? `; skills: ${suggestions.stack.join(', ')}` : ''}.</p>
        </Section>
      )}
      {Object.keys(suggestions.interview_topics).length > 0 && (
        <Section title="From your mock interviews" hint="Weak topics get more time even if you rated them high.">
          <div className="flex flex-wrap gap-2">
            {Object.entries(suggestions.interview_topics).map(([t, s]) => <Badge key={t} tone={s >= 75 ? 'success' : s >= 60 ? 'warning' : 'danger'}>{subjectLabel(t)} {s}</Badge>)}
          </div>
        </Section>
      )}
      {suggestions.gaps.length > 0 && (
        <Section title="Skill gaps to include" hint="Matching topics get higher priority; others become small topics of their own.">
          <div className="space-y-2">
            {suggestions.gaps.map((g) => (
              <Checkbox key={g} label={g} checked={gaps.includes(g)} onChange={(on) => set({ include_gaps: on ? [...gaps, g] : gaps.filter((x) => x !== g) })} />
            ))}
          </div>
        </Section>
      )}
    </>
  )
}

function PreviewStep({ preview, loading, error }: { preview?: PlanPreview; loading: boolean; error?: string }) {
  if (loading) return <Spinner label="Building your plan…" />
  if (error) return <Notice>{error}</Notice>
  if (!preview) return null
  const f = { ...preview.feasibility, cut: preview.feasibility.cut ?? [] }
  const total = preview.allocation.reduce((s, a) => s + a.planned_minutes, 0) || 1
  return (
    <div className="space-y-5" data-testid="plan-preview">
      <div className="grid grid-cols-3 gap-4">
        <div><p className="text-xs text-fg-muted">Until</p><p className="mt-0.5 font-semibold">{formatDay(preview.target_date)}</p></div>
        <div><p className="text-xs text-fg-muted">Weeks</p><p className="tabular mt-0.5 font-semibold">{Math.round(preview.weeks)}</p></div>
        <div><p className="text-xs text-fg-muted">Usable hours / week</p><p className="tabular mt-0.5 font-semibold">{preview.hours_per_week}</p></div>
      </div>
      {f.fits ? (
        <Notice tone="primary">Everything fits. Spare time goes to extra practice and mock interviews.</Notice>
      ) : (
        <Notice tone="warning">
          <p>{f.must_covered ? 'All must-have topics fit, but some others don\'t.' : 'Even the must-have topics don\'t all fit.'}</p>
          {f.cut.length > 0 && <p className="mt-1">Left out: {f.cut.slice(0, 6).join(', ')}{f.cut.length > 6 ? ` and ${f.cut.length - 6} more` : ''}.</p>}
          {f.suggestion && <p className="mt-1">{f.suggestion}</p>}
        </Notice>
      )}
      <div>
        <p className="mb-2 text-sm font-medium">Where your time goes</p>
        <ul className="space-y-2">
          {preview.allocation.filter((a) => a.planned_minutes > 0).sort((a, b) => b.planned_minutes - a.planned_minutes).map((a) => (
            <li key={a.subject} className="grid grid-cols-[120px_1fr_64px] items-center gap-3 text-sm">
              <span>{subjectLabel(a.subject)}</span>
              <div className="h-2 rounded-full bg-subtle"><div className="h-2 rounded-full bg-primary" style={{ width: `${(100 * a.planned_minutes) / total}%` }} /></div>
              <span className="tabular text-right text-xs text-fg-muted">{formatMinutes(a.planned_minutes)}</span>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <p className="mb-2 text-sm font-medium">Phases</p>
        <ol className="space-y-1 text-sm">
          {preview.roadmap.phases.map((p) => (
            <li key={p.name} className="flex justify-between gap-3"><span>{p.name}</span><span className="text-fg-subtle">{formatDay(p.start)} – {formatDay(p.end)}</span></li>
          ))}
        </ol>
      </div>
    </div>
  )
}
