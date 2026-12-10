-- Measured metrics: production API timings and real-user Core Web Vitals.
-- Anonymous on purpose: no user id, no paths with ids (route templates like /api/v2/tasks/{task_id} only).
-- Written by the backend in one batch per minute; read only by the admin metrics report.

create table if not exists public.api_timings (
  id          bigint generated always as identity primary key,
  kind        text not null check (kind in ('api', 'web_vital')),
  name        text not null,            -- "GET /api/v2/dashboard" or "LCP" / "INP" / "CLS" / "FCP" / "TTFB"
  page        text,                     -- web vitals: page template, e.g. /dashboard/interview/[id]
  value_ms    real not null,            -- request duration, or the vital (CLS x 1000)
  status      int,                      -- HTTP status (api rows)
  db_ms       real,                     -- time spent in database calls (api rows)
  created_at  timestamptz not null default now()
);

create index if not exists api_timings_kind_created on public.api_timings (kind, created_at);

alter table public.api_timings enable row level security;   -- no policy: backend (service role) only
