# Product v2: planner catch-up, real metrics, dashboard, coach, settings, resume (2026-12-10)

Built in one overnight run. Order = most user pain first. Each part is committed and pushed on its own.

## What the research said (short)

| Area | What good products do | Source |
|---|---|---|
| Missed tasks | Motion: a task that misses its day moves to the next free slot; if nothing fits it is flagged, not dropped. Todoist: one "Reschedule" for overdue work, never piles everything onto today. | usemotion.com help (auto-scheduling, capacity FAQ); Todoist reschedule |
| Dashboard | Show progress and value, not raw data; one accent colour, colour only for status; line charts for trends. | productled.com/blog/saas-dashboard, saasframe 2026 trends |
| AI chat | Fast (typing state named while waiting), trustworthy (say what it used), controllable (copy, retry, clear). Suggested replies and an empty state that teaches. | thefrontkit / patterns.dev AI UI patterns, Smashing "Design patterns for AI interfaces" |
| Settings | Clear sections (profile, preferences, data, danger zone). Export before delete. Say exactly what delete removes; deleting must cascade to every table. | saasframe settings examples, Google Play account-deletion guidance |
| Resume bullets | XYZ formula, start with a verb, include a number, cut "responsible for", 1-2 lines. | Teal, university career centres |
| Resume metrics | Latency / scale / reliability figures are what engineering resumes use; avoid vanity numbers. LLM judges are validated by agreement with human labels (Cohen's kappa, within-1 accuracy). | techinterview.org, enhancv, arXiv 2606.00093 |

## Finding: why "1 December just disappeared"

Checked the live data. The backend *does* re-plan: tasks from missed days are marked missed and the topic's
unfinished minutes are scheduled again from today. But nothing on screen says so: the week view starts at today,
the re-made tasks look brand new, and the old day is simply gone. So it feels like the work vanished.
Second bug: the server's "today" is UTC, so between 00:00 and 05:30 IST it is still yesterday.

## 1. Planner (first)

- **Today in India time.** `today()` uses the user's time zone (default Asia/Kolkata), not the server clock.
- **Carried-over work is visible.** When a re-plan brings back work from missed days, the first new task of each
  such topic says "Moved from Mon 1 Dec". Missed reviews come back too (they already did, now labelled).
- **Catch-up card** on the planner and Today: "You missed 5 tasks (3 h 20 min) on 1-3 Dec. They are spread over
  the next days." Buttons: *Got it*, *Drop them* (mark those topics' missed work as skipped for good), and
  a link to the moved tasks. If the plan no longer fits, it says what would fix it (extra hours or a later date).
- **Spread, don't pile.** Carried-over work is spread over the coming days by the scheduler's normal balancing
  (never all dumped on today); a day never exceeds its hours.
- **"Can't study today"** button: today's open tasks move to later days (today becomes a busy day) in one click.
- **Missed days in the week view**: a collapsible "Earlier this week" block shows missed / done days, so a day
  never silently disappears.
- **Week strip** at the top of the week view: 7 days with planned vs done minutes.

## 2. Real, measured metrics (for the resume)

Nothing here is typed in by hand: every number is computed from production data or a reproducible run.

- **API latency in production.** Middleware already measures every request (Server-Timing). Now each request's
  route, status and duration are buffered in memory and written in one batch every minute to `api_timings`
  (no extra wait on any request). Gives real p50 / p95 per endpoint.
- **Real-user page speed.** The browser reports Core Web Vitals (LCP, INP, CLS, TTFB) for each page to the
  backend, stored in the same table. Gives "LCP p75 = x s on real devices".
- **LLM reliability and cost** from `llm_calls` (already logged): success rate, how often the fallback model
  saved a request, p50 / p95 latency per feature, tokens and cost per mock interview / per resume review.
- **Product outcomes** from existing tables: users, activation (resume uploaded, plan made, mock taken),
  weekly active users, D7 retention, planner task completion rate, **average resume score gain between a
  user's first and latest version**, **average mock-interview score gain from first to latest attempt**.
- **Admin metrics page** `/dashboard/admin` and `backend/scripts/metrics_report.py` (writes a dated markdown
  report). Admin = emails in `ADMIN_EMAILS` (an env var on Render; no email in the public repo).
- **Benchmarks you can rerun:** scheduler speed (full 3-month plan build and re-plan, ms) in
  `backend/scripts/bench_planner.py`.
- **Evals:** the interview-judge eval (needs ~96 calls, runs when quota allows) gives agreement with human labels.

Resume-worthy once 100-200 users have used it for 2-3 weeks, e.g. "Served N students; p95 API latency X ms;
LLM fallback kept 99.x% of N AI calls successful; users improved resume scores by +X points on average".

## 3. Dashboard

- KPI row: readiness (ring), study streak, this week's hours vs goal, mock-interview average with trend.
- Weekly study chart (last 8 weeks, planned vs done) and interview score trend line.
- Heatmap fills its card (bigger cells), tooltips with minutes.
- Catch-up card when work was moved. Tighter layout, less empty space; same data, clearer hierarchy.

## 4. Coach chat

- Message bubbles with avatar, time, copy button; typing state; retry on error.
- Better markdown: numbered lists, headings, inline code.
- Empty state with grouped starter questions; suggestion chips after each answer; clear conversation.
- Enter to send, Shift+Enter new line, auto-growing box, character limit shown.

## 5. Settings

- Sections: Profile (display name), Preferences (theme, time zone, week starts), Study (planner answers,
  pause plan for dates), Data (export everything as JSON, clear coach history, delete all data), Account
  (sign-in method, sign out everywhere, delete account fully).

## 6. Resume analyzer

- Score history across versions (chart).
- Bullet filter by issue (no number, weak start, too long...), "copy rewrite" button, count of bullets with a
  number ("6 of 14 bullets show a result").
- JD match: keyword coverage bar (found / missing) at a glance.

## Not in this run

Streaming coach replies (needs a streaming LLM path), email reminders (needs the domain + Resend), push
notifications, new pillars.

## Checks before each push

Backend: pytest, ruff. Frontend: tsc, lint, production build, Playwright suite. Screenshots of each changed page
(desktop + mobile) looked at before pushing.
