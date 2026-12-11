-- "Mark fixed" (resume review) and "Mark applied" (JD match): the bullet ids a student has dealt with, saved on the
-- analysis so every device shows the same progress.
-- Until this runs, the app keeps marks in the browser (it checks for the column).
alter table public.resume_analyses add column if not exists marked jsonb not null default '[]'::jsonb;
