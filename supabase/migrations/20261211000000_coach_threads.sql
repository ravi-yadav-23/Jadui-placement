-- Coach conversations: each message belongs to a thread, so the coach page can list past chats and start new ones.
-- Rows from before this migration have thread_id NULL; the app shows them as one conversation ("main").
-- Until this runs, the app keeps working with a single conversation (it checks for the column).
alter table public.coach_messages add column if not exists thread_id text;

create index if not exists coach_messages_user_thread on public.coach_messages (user_id, thread_id, created_at desc);
