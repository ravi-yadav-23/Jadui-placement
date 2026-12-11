# Backlog

Deferred tasks to do before the project is called finished. Tick them off as you go.

## Resume screener: go-live (from the v2 build, 2026-11-25)

- [ ] **Fix the model name in `backend/.env`.** `gemini-2.0-flash` was shut down on 2026-06-01, so every
      Gemini call in the current app fails. Set `LLM_PRIMARY_MODEL=gemini-3.8-flash` (and `GEMINI_MODEL` for
      the legacy modules). Check current IDs: https://ai.google.dev/gemini-api/docs/deprecations
- [ ] **Apply the database migration** `supabase/migrations/20261124000000_resume_v2.sql`
      (Supabase SQL editor, or `supabase db push`).
- [ ] **Run the real eval** from `backend/`: `python -m evals.resume.run --out ../docs/evals/resume-v1.md`.
      It sends only the made-up resumes in `evals/resume/cases.yaml` and costs a few cents. This is also the
      first real check that Gemini accepts the output schemas. Tune prompts from the results.
- [ ] **First real end-to-end run** against Supabase (not memory/fake mode): upload, review, JD match.
      Not yet verified: the Supabase data layer and JWKS (asymmetric key) login.
- [ ] **Check the GitHub Actions run on `main`** (backend, frontend, e2e) at
      https://github.com/ravi-yadav-23/Jadui-placement/actions
- [ ] **Update CV bullets** in `CV Optimizer/profile/projects/jadui-placement.json`: mark the old,
      inaccurate Jadui bullets unverified; add the new ones (draft in `docs/learn/resume-screener-guide.md`
      §12) with numbers from the eval report.

## Cleanup leftovers (from the Phase 0 cleanup, 2026-11-25)

- [ ] **Drop the unused tables in Supabase** once you have checked they hold nothing you want to keep:
      `workshops`, `github_pr_reviews`, `github_repo_analyses`, and the `role` column on `profiles`
      (the code that used them is deleted). Not done automatically because dropping tables deletes data.
- [ ] **Delete the old audit files in the parent folder** (`../a.txt`, `../report.txt`,
      `../cleanup_manifesto.md`, `../code_audit_report.md`). They are outside git, so deleting them cannot be
      undone; `REVIEW.md` replaces them.
- [ ] **Pick a license.** The README used to say MIT and link a `LICENSE` file that does not exist. Add one
      (e.g. MIT) if you want others to reuse the code.

## Mock interviews: go-live (from the v2 build, 2026-11-25)

- [ ] **Review the question bank** (`backend/app/interview/data/fundamentals.yaml`, `behavioral.yaml`): fix any
      key point you disagree with. Wrong key points teach wrong answers.
- [ ] **Apply the migration** `supabase/migrations/20261126000000_interview_v2.sql` (after the resume one).
- [ ] **Run the real eval** from `backend/`: `python -m evals.interview.run --out ../docs/evals/interview-v1.md`.
      Check key-point precision, the padding and injection rows, and HR answers; tune `interview_judge` if needed.
- [ ] **Try a real interview** in Chrome with voice, then one in practice mode.
- [ ] **Drop the legacy interview tables** `interview_sessions` and `interview_answers` once you've checked
      nothing in them is worth keeping (the code that used them is deleted).
- [ ] **Update CV bullets** with numbers from the eval report (drafts in `docs/learn/mock-interview-guide.md` §14).

## Planner, coach and v1 app: go-live (2026-11-26)

- [ ] **Apply the new migrations, in order:** `20261127000000_planner_v2.sql`, then `20261128000000_coach.sql`
      (after the resume and interview ones).
- [ ] **Review the curriculum** in `backend/app/planner/curriculum/*.yaml`: topics, minutes, suggested problems,
      resources and the subject weights in `weights.yaml`. Then run `python -m evals.planner.run` from `backend/`.
- [ ] **Supabase Auth settings** (dashboard → Authentication → URL configuration): set the Site URL to your
      deployed frontend and add `/auth/reset` and `/dashboard` as redirect URLs (password reset and email
      confirmation links land there).
- [ ] **Deploy env vars**: frontend needs only `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` and
      `NEXT_PUBLIC_BACKEND_URL` (no AI keys on the frontend any more). Backend: see `.env.example`.
- [ ] **Try the full loop with a real account**: sign up → questionnaire → plan → tick tasks → mock interview →
      coach. Check that the AI roadmap summary and project ideas appear (they fall back to templates silently).
- [ ] **Drop the legacy tables** once you've checked there's nothing to keep. The code that used them is deleted:
      ```sql
      drop table if exists public.user_system_state, public.resume_files, public.resume_results,
        public.interview_sessions, public.interview_answers, public.workshops, public.github_pr_reviews,
        public.github_repo_analyses cascade;
      alter table public.profiles drop column if exists role;   -- only if a legacy profiles table exists
      ```
- [ ] **Update CV bullets** with the planner and coach drafts (`docs/learn/task-planner-guide.md` §12).

## Syllabus v2, AI tailoring, speed (2026-12-02)

Verified on the real database with a throwaway account (deleted afterwards): resume upload + review + JD match,
plan creation + AI tailoring, task tick, re-plan, check-in, dashboard, mock interview, coach, delete-my-data.
No new migrations are needed.

- [ ] **Review the syllabus v2** in `backend/app/planner/curriculum/*.yaml`: subtopic titles, minutes and depth
      (core / deep / extra), and the six `pool: true` topics. Run `python -m evals.planner.run` after edits.
- [ ] **Google Search for tailoring (optional).** Your Gemini key returns `429 RESOURCE_EXHAUSTED` for grounded
      (search) calls, so tailoring currently runs without a live web search (the card says so). Enable billing on
      the Gemini key to turn it on; nothing else changes. Set `PLANNER_WEB_SEARCH=false` in `backend/.env` to stop
      trying.
- [ ] **`gemini-3.8-flash` is often overloaded (503)** right now; requests fall through to `gemini-3.5-flash-lite`
      within a second. If that keeps happening, set `LLM_PRIMARY_MODEL=gemini-3.5-flash-lite` in `backend/.env`.
- [ ] **Check `GET /health`** on the deployed backend lists all three models. When your resume failed on 26 Nov
      and 2 Dec, the saved logs show Gemini 503s and no Groq attempt at all, which means that server process had no
      `GROQ_API_KEY` (an empty `GROQ_API_KEY` set in your shell overrides `backend/.env`).

## Sign-in "Failed to fetch", errors and cold starts (2026-12-07)

Sign-in on jadui-placement.vercel.app failed with a CORS error and "Failed to fetch". Supabase itself answered
correctly; the browser's request to `*.supabase.co` was cut off on the way (some Indian ISPs have blocked that domain
since Feb 2026). The browser now reaches Supabase only through `/sb/*` on our own domain (`next.config.js`
rewrite, `src/lib/supabase.ts`). Sign-in, token refresh and `/auth/v1/user` were verified through the proxy with a
throwaway account (deleted afterwards). Sessions stay signed in: the storage key is unchanged.

- [ ] **Email links still point at supabase.co.** Confirmation and password-reset emails link to
      `https://<project>.supabase.co/auth/v1/verify`, which the same ISPs block. In Supabase → Authentication →
      Email Templates, change the link in each template to our own page:
      - Confirm signup: `{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=email&next=/dashboard`
      - Reset password: `{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=recovery`
      - Magic link: `{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=magiclink`
      - Change email: `{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=email_change`
- [ ] **Supabase → Authentication → URL Configuration:** Site URL `https://jadui-placement.vercel.app`; add
      `https://jadui-placement.vercel.app/**` and `http://localhost:3000/**` to Redirect URLs.
- [x] **Add `GROQ_API_KEY` on Render.** Done 9 Dec: the deployed `/health` now lists `openai/gpt-oss-120b` after
      the two Gemini models, so Groq takes over when Gemini is overloaded.
- [x] **Render free plan sleeps after 15 idle minutes** and took 43-50 s to answer the first request (7 and 9 Dec).
      The app pings `/health` on every page load and shows "Starting the server…" instead of looking broken, and
      since 9 Dec `.github/workflows/keep-awake.yml` pings `/health` every 10 minutes (one always-on free service
      uses ~744 of the 750 free hours a month). After moving the backend, set the repository variable `BACKEND_URL`
      to the new URL. GitHub can delay scheduled runs and pauses them after 60 days without repository activity, so
      still open the site a few minutes before a demo.
- [x] **Demo account for interviews** (9 Dec): `ravidahiya9350+jadui-demo@gmail.com`, already filled with a resume,
      an Amazon SDE-intern JD and its match, a plan, and one finished mixed interview, so a demo never needs a live
      sign-up. The password is kept outside the repo in `Jadui Placement/DEMO-ACCOUNT.txt`.
- [ ] Rate limits: Supabase counts sign-in attempts per IP. Through the proxy, requests arrive from Vercel's IPs;
      if many users ever share a limit, raise it in Supabase → Authentication → Rate Limits.

## Planner / Today take 7-8 s to open (2026-12-07)

Measured with the new `Server-Timing` header (every API response has it: `app` = time inside the server, `db` =
Supabase calls). Every Supabase call from Render took 250-700 ms, because the two are on different continents:
Supabase is in **Singapore** (AWS ap-southeast-1), Render in its default US region. A page that needed six calls in a
row took 3-4 s on the server alone, plus ~1 s each way between India and the US.

Done in code: the plan comes with its tasks, topics and check-ins in one call; a re-plan writes everything at once
and doesn't read it back (GET /plans/current: 2 rounds -> 1; with a re-plan: ~6 -> 3); the dashboard shares that;
sign-in keys cached for a day and fetched at start-up; the planner and Today open instantly with the last visit's copy
("Updating…") while the fresh one loads.

- [ ] **Move the backend to Render's Singapore region** (the biggest remaining win: database calls drop from
      ~300 ms to ~5-20 ms, and India is ~60 ms from Singapore instead of ~250 ms from the US). Render can't change
      the region of an existing service, so:
      1. Render → New → Web Service → same repo, root `backend`, **Region: Singapore**, same build/start commands.
      2. Copy every environment variable from the old service (Environment → "Export"/copy), incl. `GROQ_API_KEY`.
      3. When its `/health` answers, set `NEXT_PUBLIC_BACKEND_URL` on Vercel to the new URL and redeploy Vercel.
      4. Add the new URL nowhere else (CORS lists the Vercel site, not the backend). Delete the old service.
- [ ] If the server ever runs more than one process (e.g. `--workers 2`), the per-user re-plan lock in
      `planner/service.py` (`refreshed`) no longer covers every request; move it to the database then.

## Real-model evals and Gemini quota (2026-12-10)

The first real-model run of the interview-judge eval (96 calls) stopped partway: the free tier allows only **20
requests per day on `gemini-3.8-flash`** (429 "generate_content_free_tier_requests, limit: 20"), and
`gemini-3.5-flash-lite` was answering 503 "high demand" at the same time. The harnesses now wait and retry when every
model is busy (`evals/common.py`) and report which model answered each prompt, but one run still needs ~100 calls.

- [ ] **Pick how to run the real-model evals:** (a) enable billing on the Gemini key (one run is a few cents) and run
      on the production model; (b) pin the eval to Groq (`LLM_PRIMARY_MODEL` cannot be Groq today, so this needs a
      small switch) once the local `GROQ_API_KEY` is valid; or (c) spread one run over several days (needs caching).
- [ ] **Fix the local `backend/.env` `GROQ_API_KEY`** (Groq answers 401 Invalid API Key; Render's key works).
- [ ] **Production capacity:** if Render uses the same free-tier key, the live app gets 20 judge/review calls a day on
      the main model before it moves to flash-lite and then Groq. Use a separate key for evals and local work.

## Google + email-code sign-in: setup (2026-12-10)

The code is live: the sign-in and sign-up pages offer **Continue with Google** and **Email me a code** (a 6-digit
code; the first code for a new address creates the account). Password sign-in stays behind "Sign in with a password
instead" for the demo account. Google uses Google's own button and `signInWithIdToken`, so the browser never opens
`*.supabase.co` (blocked by some Indian ISPs). The production Google client ID is in `GoogleButton.tsx` (public by design); until Supabase has the
Google provider switched on, the button shows but sign-in fails, and
email codes only reach Supabase team members.

- [ ] **Google Cloud** (console.cloud.google.com, new project "Jadui Placement"):
      1. APIs & Services → OAuth consent screen → External. App name, support email, logo optional.
         Scopes: only `openid`, `email`, `profile` (no Google review needed). Then **Publish app**; in "Testing"
         only listed test users can sign in (max 100).
      2. Credentials → Create credentials → OAuth client ID → **Web application**.
         Authorized JavaScript origins: `https://jadui-placement.vercel.app`, `http://localhost:3000`,
         `http://localhost`, and later `https://jaduiplacement.in`, `https://www.jaduiplacement.in`.
         Redirect URIs: none needed (the button uses a popup).
- [ ] **Supabase** → Authentication → Sign In / Providers → Google → enable. Client IDs: the client ID from above.
      Client secret: the secret from above. Leave "Skip nonce checks" off.
- [ ] **Vercel** → Settings → Environment Variables: `NEXT_PUBLIC_GOOGLE_CLIENT_ID=<client ID>` (a client ID is
      public, not a secret), then redeploy. Same line in `frontend/.env.local` for local work.
- [ ] **Email provider (required for real users).** Supabase's built-in email only sends to project team members,
      a few per hour. Resend's free plan: 100 emails/day, 3,000/month.
      1. resend.com → Domains → add `jaduiplacement.in` → add the DNS records it shows at your domain registrar.
      2. Resend → API Keys → create one (sending access).
      3. Supabase → Authentication → Emails → SMTP Settings: host `smtp.resend.com`, port `465`, user `resend`,
         password = the API key, sender `no-reply@jaduiplacement.in`, name `Jadui Placement`.
      4. Supabase → Authentication → Rate Limits: emails per hour → 100.
- [ ] **Email templates** (Supabase → Authentication → Emails → Templates). The code needs `{{ .Token }}`; put this
      body in both **Magic Link** (existing users) and **Confirm signup** (new users), subject
      "Your Jadui Placement code":
      ```html
      <h2>Your Jadui Placement sign-in code</h2>
      <p style="font-size:28px;font-weight:bold;letter-spacing:4px">{{ .Token }}</p>
      <p>Enter it on the sign-in page. It expires in 10 minutes. If you didn't ask for it, ignore this email.</p>
      ```
      Authentication → Providers → Email: Email OTP length 6, expiry 600 seconds.
- [ ] **New domain** (when bought): add it in Vercel → Domains; add it to Render `ALLOWED_ORIGINS`, Supabase URL
      Configuration (Site URL + Redirect URLs) and the Google client's JavaScript origins.
- [ ] **Fresh start**: wipe test users and data in Supabase before inviting real users (deletes the demo account
      too). To keep a password demo account, re-create it in Supabase → Authentication → Users → Add user
      (email + password, auto-confirm), then sign in with "Sign in with a password instead" and redo the demo steps.

## Connected dashboard + coach everywhere (2026-12-10)

Done: the Today page has insights (rule-based, no AI: weakest interview topic vs. the plan, behind schedule, new
gaps, resume score, no recent mock, score trend, streak), each with "Ask coach"; a road-to-target card (phases, time
passed vs. plan done); a 12-week study heatmap; subjects with their mock-interview score. The coach opens as a side
panel on every page ("Ask coach"), is sent the page you have open (on an interview report or resume analysis it sees
that result, scoped to your own rows), and uses prompt `coach.v2`.

- [ ] Coach v2 has only been run with the fake model: try 10 real questions on production (report page, planner,
      dashboard) before the users arrive, and compare with v1 if answers look worse.
- [ ] Next ideas: a coach action that adds a gap to the plan in one click (today it sends you to plan setup);
      weekly email digest once the email provider is set up.

## Product v2 overnight build: go-live (2026-12-11)

Done (plan: `docs/plans/2026-12-10-product-v2-plan.md`): missed tasks now move forward with a "Moved from <day>"
badge and a catch-up card; "Can't study today" and breaks (exams, travel) in Settings; the day follows India time
(IST); new dashboard (KPI row, weekly study chart, mock-score trend); coach chat redesign; settings with profile,
breaks, data export and account delete; resume score history, bullet stats + issue filter, JD coverage bar; real
usage metrics (API timings, web vitals, LLM stats) with an admin-only Metrics page.

- [ ] **Run the migration** `supabase/migrations/20261210000000_metrics.sql` in the Supabase SQL editor. Until then
      the backend logs one warning and drops timing samples (nothing breaks).
- [ ] **Set `ADMIN_EMAILS` on Render** to a JSON list holding your sign-in email, e.g. `["you@example.com"]`. This
      turns on the Metrics page in the sidebar for you only. Don't put the email in the repo.
- [ ] **The main Gemini model fails in production.** In the first metrics report, `gemini-3.8-flash` failed on all 27
      of its calls and the fallback models answered instead (77% of requests answered overall). The cause wasn't
      logged then; `llm_calls.error` now stores it. Most likely the 20/day free-tier limit (see "Real-model evals and
      Gemini quota" above). Check the new error text after a day of use; enabling billing on the key is the fix.
- [ ] **Metrics report:** from `backend/`, `.venv/Scripts/python scripts/metrics_report.py --days 30` writes
      `docs/metrics/<date>.md` (gitignored). A resume line is marked "ready" only once there's enough data: 30+ users,
      10+ before/after pairs, 500+ requests, 100+ web-vital samples. Use only ready lines on the resume.
- [ ] **Planner benchmark:** `.venv/Scripts/python scripts/bench_planner.py` (no network, no DB). Measured on this
      machine 2026-12-10: median 7.1 / 11.2 / 13.0 ms to build a full plan of ~480-565 tasks.
- [ ] **Account delete** needs `SUPABASE_SERVICE_ROLE_KEY` on Render (already used elsewhere) to remove the login too;
      try it once with a throwaway account.
- [ ] Not built (out of scope for this pass): streaming coach replies; email reminders (waits for the email provider).

## Voice interviews, written follow-ups, coach chat history (2026-12-11)

Done: the mock interview is now a chat. The interviewer reads each question aloud (speaker on/off in the header), you
answer by mic or typing, and the whole conversation stays on screen. Questions come first: 3-15 per interview
(default 10). Follow-ups are picked from a written list on each question (`follow_ups` in the bank YAML, and the
planner prompt `interview_plan` v2 writes them for project questions), so there is no AI call while you answer. All
answers are scored at the end in batches of 6 (`interview_judge_batch` v1), about 2 AI calls for a 10-question
interview instead of one per answer. The coach keeps past conversations (New chat, history list, delete) and has a
mic and read-aloud.

- [x] **Run the migration** `supabase/migrations/20261211000000_coach_threads.sql` (done 2026-12-11) in the Supabase SQL editor. Until
      then the coach keeps working as a single conversation (no history list).
- [ ] **Read through the follow-up lists** in `backend/app/interview/data/fundamentals.yaml` and `behavioral.yaml`
      (2 per question). A follow-up is skipped when the answer already mentions one of its `unless` words; tune the
      wording and words as you like.
- [ ] Voice uses the browser's own speech service (Web Speech API): works in Chrome and Edge, and the mic is missing
      in Firefox. Typing always works.
- [ ] If end-of-interview scoring fails (for example the Gemini limit), the page shows "Try scoring again". Answers
      are kept, so nothing is lost.

## Demo account (2026-12-11)

Done: "Try the demo" on the landing page, login and signup pages, plus a shareable link `/demo`. It opens a
read-only account for Aarav Mehta, a made-up student (his resume is fictional, made for the demo), 8 weeks into a
16-week plan: two resume versions with reviews, three mock interviews, 8 weeks of ticked tasks with a few missed
days, weekly check-ins and today's tasks.

How it works:
- The demo uses the existing Supabase user `DEMO_USER_ID` (in `backend/app/core/config.py`). Set `DEMO_USER_ID=` on
  Render to switch the demo off.
- Read-only on the server: `DemoGuard` (`backend/app/demo/guard.py`) refuses every write for that user, and the AI
  client refuses any call for it. This also holds if someone signs in to that account with its password. The coach
  is shown locked with sign-up links; re-plan, task ticks, uploads, interviews and settings are hidden.
- The AI ran once, offline: `backend/app/demo/data/fixture.json` holds its output (resume reviews, plan tailoring,
  interview feedback). Nothing calls the AI when someone opens the demo.
- Each day the first visitor's request rebuilds the account from that snapshot so the dates stay current
  (`app/demo/seed.py`, about a second, no AI). It deletes and re-inserts only the demo user's own rows.

- [ ] **To change the demo** (resume, answers, profile): edit `backend/scripts/demo/` (resume HTML, spoken answers)
      or the profile and job description in `backend/scripts/build_demo_fixture.py`, then run
      `.venv/Scripts/python scripts/build_demo_fixture.py` from `backend` (real models, about 16 AI calls; use
      `--fake` for a dry run) and commit the new `fixture.json`. To re-render the resume PDFs from the HTML, print
      them to PDF (A4) as `backend/app/demo/data/resume-v1.pdf` / `resume-v2.pdf`.
- [ ] The first demo visit after deploy replaces whatever the demo user had before (including its old resume file).

## Planner phase 1: stop losing work (2026-12-11)

Done (from the planner audit report, phase 1):
- **Edit answers keeps your progress.** "Edit answers" now updates the same plan (`PUT /plans/current`): finished
  topics, ticked tasks and history stay; only the coming days re-plan. "Start over with a new plan" is still offered
  on the last step (and `POST /plans` still archives).
- **No double load after a mid-day re-plan.** Once you've ticked or skipped something today, a re-plan, check-in or
  break change leaves today alone and plans from tomorrow.
- **Late ticks.** Tasks from the last 3 days can be ticked in "Last 7 days"; the plan then takes the moved work back
  out. Un-ticking makes it missed again.
- **Drop work.** "Remove from plan" on any open or missed task, and "Drop the missed work" on the catch-up card. Work
  missed three times in a row is set aside automatically instead of moving again, and the card says so.
- **End of plan.** After the target date: a summary card (time studied, topics, mocks) with "Add 2 more weeks", "Add
  4 weeks" or "Start a new plan". The dashboard says the plan ended instead of "0 days left".
- **Doesn't fit → choices.** When must-have topics no longer fit (or topics get cut), the planner shows them with
  one-click "Study N min more a day", "Move the date to …" or "Leave them out" (`PATCH /plans/current`).
- **Answers that did nothing now count:** named target companies add their kind of interview (TCS → aptitude,
  Google → harder DSA); the internship goal adds a little DSA time; "my phone distracts me" caps sittings at 45 min;
  "I don't know what to study next" adds a step-by-step line to every learning session; graduation goes to the AI
  tailoring. The study-time question was removed (nothing used it).
- **Smaller fixes:** a skipped review stays due (it no longer counts as done); AI tailoring that lands after you
  ticked something is now applied with your progress kept (the card no longer describes changes that weren't made);
  "part N" titles no longer restart at part 1 after a re-plan; the page's "today" is India time, like the server's.

Phase 2 followed the same day (below).

## Planner phase 2: a live planner (2026-12-11)

Done (from the planner audit report, phase 2). The signals live in `backend/app/planner/live.py` (pure functions):
- **One-tap rating after a task.** Ticking a task opens "Took 30 min, less / 50 min / longer / about double" and
  "Felt easy / OK / hard" (reviews: "Remembered it / Mostly / Forgot a lot"), `POST /tasks/{id}/feedback`. Times
  give a per-subject pace (geometric mean of actual / estimate, pulled towards 1.0 until there are ~4 ratings,
  clamped 0.6-1.8); upcoming sessions are sized to it (`details.work` keeps the estimate so the pace never feeds on
  itself). "Hard" gives a topic an extra early review; a review rated "forgot a lot" stays due; "easy" skips one.
- **Re-plan on events, and say what changed.** Skipping, mock interviews, ratings, catch-up week and coach edits
  re-plan straight away. Each re-plan records notes (topics added or closed by a mock score, topics cut or back in,
  pace changes, work set aside) shown in a "Your plan changed" card until dismissed.
- **Every mock score feeds the plan**, by the latest score per area: below 60 adds a fix topic (CS re-learn,
  "rehearse HR answers" from behavioural questions, "rehearse project stories" from project / JD questions); 75+
  closes that topic (if not started), the subject's checkpoint mock, and its interview gaps.
- **Forecast.** "On track for 27 Feb" / "About 3 weeks behind" / "Ahead" on the planner and the dashboard journey:
  remaining work x your pace / your real study rate over the last 14 days (planned hours x 0.85 for the first week;
  "ahead" only from real data). A dashboard insight when real pace says you're behind.
- **Catch-up week.** Offered when you're behind at your real pace, when 3+ missed tasks wait, or on a Monday after a
  week with missed work ("New week, fresh start"); at most once a week. For 7 days no new topics start, reviews get
  up to 35% of the day (most overdue first) and started topics come first.
- **Coach tools that edit the plan:** add/remove daily minutes, move the target date, drop a topic, change a topic's
  priority (a cut topic made a must comes back), start a catch-up week. Each button shows an app-written preview
  of the change before "Apply" (prompt `coach.v3`).
- **Forgiving streak.** Rest days, breaks and days with nothing planned never break it, and 2 missed days a week are
  forgiven; the dashboard shows the skip days left.

Not done yet: a DSA interview track (so DSA scores could feed the plan the same way). Problem difficulty and
reminders followed in phase 3 (below).

## Planner phase 3: smarter planning (2026-12-11)

Done (from the planner audit report, phase 3):
- **FSRS spaced reviews** (`backend/app/planner/fsrs.py`, FSRS-5 default parameters). Each learned topic has a
  memory state (stability, difficulty); a review is due when recall would drop to 90% (93% for "I forget what I
  study"), the most forgotten first. Reviews are rated Forgot / Hard to recall / Recalled / Easy; ticking alone
  counts as "Recalled", and un-ticking restores the state from before. Review tasks show the chance you still
  remember the topic, recall prompts from its subtopics (CS) or a problem to re-solve without looking (DSA).
  Plans made before FSRS get a state worked out from when each topic was learned and the reviews done.
- **Per-topic mastery** (`mastery.py`): an Elo-style rating from session ratings, review grades and mock scores,
  shown as Familiar / Proficient / Mastered on the Progress tab with each topic's memory %. DSA practice skips the
  warm-up problems a strong student would almost surely solve, so practice starts near 85% expected success.
- **Drives and OAs** (`drives.py`): add "TCS NQT on 23 Dec" or "Amazon OA" (`PUT /plans/current/drives`). The plan
  adds timed practice in the round's format on days -21, -14, -10, -7, -4 and -2, gives the tested subjects twice
  their share for 3 weeks, keeps the day before light (an hour, with a revision task) and plans nothing on the day.
  Formats (service-company test, coding OA, core-company test, interview) describe the usual shape of a round,
  not a specific company's current paper.
- **Fuller syllabus:** aptitude in every entry-level target (product 6%, top product 4%); a timed OA practice topic;
  an SQL problem set (LeetCode SQL 50); spoken and written English for service / core targets; and a core track
  for ECE / EEE (new branch question and "Core (ECE / EEE)" company type; circuits, digital, analog, signals,
  communication, embedded, control, machines, power systems, power electronics).
- **Calendar feed and reminder** (`calendar_feed.py`): a private iCalendar link (Planner, Calendar button) with one
  study block a day at the reminder time you pick, an alert when it starts, and your drive dates. It updates when
  the plan changes. The link is signed (no new secret or table); "make a new link" turns the old one off.
- **Focus timer and planned vs real time:** start a timer on any task (25-minute blocks with a break nudge, survives
  reloads); "Done" ticks the task and saves its real time, which also feeds your pace. The Progress tab compares
  planned and real minutes per subject for the last 14 days.

Not done yet: the weekly review email (needs an email provider account and API key, e.g. Resend, plus a daily job),
push notifications in the browser, and recent company question lists (no source that can be verified and kept
current).

## Setup questionnaire: no assumed answers (2026-12-11)

Done:
- Nothing that shapes the plan is preselected for a new user (language, comfort, year, goal, role, company type,
  hours, rest day, session length, learning style, subject ratings, coding and project history): each must be picked
  before Continue unlocks. Study time ("when do you usually study?") is now asked; it sets the calendar reminder.
- The preview lists every answer the plan is built from, with a "Change" link per step and "Back to preview".
- New step "Coding and projects": problem level, the kinds of problems solved most (less time, easiest problems
  skipped), coding sites (DSA tasks link to a LeetCode / Codeforces problem list by topic; other sites get their
  practice page), and project worries (multi-select; each gives the matching project step more time, or makes the
  second feature optional for "I never finish").
- "Which parts worry you?" takes any number of answers (was two).
- One themed date and month picker everywhere (the browser's own picker ignored the dark theme).

Not done / check:
- GeeksforGeeks, CodeChef, HackerRank and Code360 links go to the site's practice page, not a topic list
  (their topic-filter URLs aren't stable enough to rely on).
- E2E planner tests share one test user, so they can race when run with many local workers; CI runs one worker.

## Assumed defaults elsewhere + resume review page (2026-12-11)

Done:
- Planner profiles carry `questionnaire_version`. Version 1 (made before the no-assumed-answers wizard) shows a
  "check your answers" banner on the planner; the wizard flags pre-filled answers and asks study time again.
- A blank target role in a mock interview or a general resume review uses the role from the study plan
  ("Backend Engineer intern"), not "Software Engineer"; both forms say so in the placeholder.
- Project-idea tech follows the coding language: other languages' stacks (FastAPI for a Java user) are left out
  unless the resume or stack lists them.
- Calendar reminder time is a themed menu (30-minute steps) instead of the browser's time picker.
- Settings says editing answers updates the plan (it used to say "builds a new plan").
- Resume review page: score ring with a verdict (Good from 75, strong from 85), compact sub-score rows with their
  own explanation, "Fix these first" with bullet ids turned into links to the bullet, "What's working",
  resume-wide findings as callouts, rewrites with fill-in blanks (Copy gives the finished bullet), "Mark fixed"
  per bullet with a progress count (kept in the browser), section names instead of raw keys, model details moved
  to a tooltip.
- Resume parsing completes a bullet the AI cut at a line break (it ends on "and", "using", a comma...) from the
  file's text. Applies to resumes uploaded from now on; re-upload an older resume to fix its bullets.

Not done / check:
- "Mark fixed" lives in the browser only (not synced across devices). (Synced since 2026-12-12, see below.)
- The JD match page got the new score card; its other sections are unchanged (done below).

## JD match page redesign (2026-12-11)

Done:
- The fit tier ("Good fit", "Stretch"...) is the verdict inside the score card, and the ring takes the tier's colour
  (no more "Fair" next to "Good fit"); the message no longer repeats the tier name.
- "What to do next": up to 5 steps built from the match (eligibility rules, missing must-haves, skills only listed,
  keywords to surface, tailored bullets). Each step jumps to its section or filters the requirements.
- "Lead with these": the top 3 bullets from the match's bullet order, with their text.
- Requirements: coverage bar, filters (All / Missing / Partial or only listed / Proven, must-haves only), sorted
  missing first, a "Next:" line per requirement, evidence quotes, and an "In your study plan" badge for gaps.
- Keywords as chips: ones you have but don't show, and ones not on the resume (only add once really used).
- Tailored bullets: before/after, fill-in blanks, Copy, "Mark applied" with a progress count (kept in the browser).
- "Added to your study plan" lists the gaps with a link to the planner.

Not done / check:
- "Mark applied" is per browser, like "Mark fixed". (Synced since 2026-12-12, see below.)

## "Mark fixed" / "Mark applied" sync across devices (2026-12-12)

- [ ] **Run the migration** `supabase/migrations/20261212000000_review_marks.sql` in the Supabase SQL editor. Until
      then marks stay in each browser, as before (nothing breaks); within 5 minutes of running it they start syncing,
      no restart needed.

Done:
- Marks are saved on the analysis (`resume_analyses.marked`) through `PUT`/`DELETE /analyses/{id}/marks/{bullet_id}`,
  so every device shows the same progress. The page picks up changes from another device when you come back to it.
- Marks made before syncing (kept in a browser) are sent up the first time that browser opens the page.
- A mark that can't be saved (offline) is kept in the browser and sent up next time; the page says so.
- The demo account keeps marks in the browser (it can't change anything on the server).
