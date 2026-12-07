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
- [ ] **Add `GROQ_API_KEY` on Render.** The deployed `/health` lists only the two Gemini models, so there is no
      fallback when Gemini is overloaded.
- [ ] **Render free plan sleeps after 15 idle minutes** and took 50 s to answer the first request on 7 Dec. The app
      now pings `/health` on every page load and shows "Starting the server…" instead of looking broken. To remove
      the wait entirely, move to a paid instance (or ping `/health` every 10 minutes from an uptime monitor).
- [ ] Rate limits: Supabase counts sign-in attempts per IP. Through the proxy, requests arrive from Vercel's IPs;
      if many users ever share a limit, raise it in Supabase → Authentication → Rate Limits.
