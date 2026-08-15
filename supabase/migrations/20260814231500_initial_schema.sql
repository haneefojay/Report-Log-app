-- Feedback & Issue Tracker v1 foundation.
-- Apply with the Supabase CLI or SQL editor to a development project first.
-- The FastAPI server uses a service-role key; browsers receive no direct table/storage policies.

create extension if not exists pgcrypto;
create extension if not exists pg_trgm;

create type public.report_type as enum (
    'not_sure',
    'bug',
    'suggestion',
    'improvement',
    'usability_feedback',
    'general_feedback',
    'other'
);

create type public.report_status as enum (
    'new',
    'reviewing',
    'in_progress',
    'resolved',
    'closed',
    'duplicate',
    'cannot_reproduce',
    'wont_fix',
    'deferred'
);

create type public.report_source as enum ('external', 'internal');
create type public.internal_role as enum ('viewer', 'manager');
create type public.history_event_type as enum (
    'created',
    'status_changed',
    'note_added',
    'duplicate_linked',
    'attachment_added'
);
create type public.history_actor_type as enum ('external', 'internal', 'system');

create table public.internal_users (
    id uuid primary key references auth.users(id) on delete restrict,
    display_name text not null check (char_length(btrim(display_name)) > 0),
    email text not null unique,
    role public.internal_role not null default 'viewer',
    active boolean not null default true,
    created_at timestamptz not null default now()
);

create table public.reports (
    id uuid primary key default gen_random_uuid(),
    reference text not null unique,
    description text not null check (char_length(btrim(description)) > 0),
    additional_notes text,
    report_type public.report_type not null default 'not_sure',
    status public.report_status not null default 'new',
    source public.report_source not null default 'external',
    reporter_name text,
    reporter_contact text,
    reporter_context jsonb not null default '{}'::jsonb,
    duplicate_of_report_id uuid references public.reports(id) on delete restrict,
    resolution_note text,
    submitted_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    resolved_at timestamptz,
    closed_at timestamptz,
    constraint reports_not_own_duplicate check (duplicate_of_report_id is null or duplicate_of_report_id <> id)
);

create table public.attachments (
    id uuid primary key default gen_random_uuid(),
    report_id uuid not null references public.reports(id) on delete restrict,
    original_filename text not null check (char_length(btrim(original_filename)) > 0),
    mime_type text not null,
    byte_size bigint not null check (byte_size > 0),
    storage_object_key text not null unique,
    uploaded_at timestamptz not null default now()
);

create table public.report_history (
    id uuid primary key default gen_random_uuid(),
    report_id uuid not null references public.reports(id) on delete restrict,
    event_type public.history_event_type not null,
    prior_status public.report_status,
    new_status public.report_status,
    event_text text,
    actor_type public.history_actor_type not null,
    actor_user_id uuid references public.internal_users(id) on delete set null,
    occurred_at timestamptz not null default now(),
    constraint report_history_status_change_values check (
        (event_type = 'status_changed' and prior_status is not null and new_status is not null)
        or (event_type <> 'status_changed')
    )
);

create index reports_submitted_at_idx on public.reports (submitted_at desc);
create index reports_status_submitted_at_idx on public.reports (status, submitted_at desc);
create index reports_type_submitted_at_idx on public.reports (report_type, submitted_at desc);
create index reports_duplicate_of_idx on public.reports (duplicate_of_report_id)
    where duplicate_of_report_id is not null;
create index reports_description_trgm_idx on public.reports using gin (description gin_trgm_ops);
create index reports_notes_trgm_idx on public.reports using gin (additional_notes gin_trgm_ops);
create index reports_reporter_name_trgm_idx on public.reports using gin (reporter_name gin_trgm_ops);
create index attachments_report_id_idx on public.attachments (report_id);
create index report_history_report_id_occurred_at_idx on public.report_history (report_id, occurred_at);

create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = public
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

create trigger reports_set_updated_at
before update on public.reports
for each row execute function public.set_updated_at();

-- FastAPI normally generates the reference before inserting. This trigger makes direct
-- server-side inserts safe as well; uniqueness remains enforced by the table constraint.
create or replace function public.assign_report_reference()
returns trigger
language plpgsql
set search_path = public, extensions
as $$
begin
    if new.reference is null or btrim(new.reference) = '' then
        new.reference := 'RPT-' || to_char(current_date, 'YYYYMMDD') || '-'
            || upper(substring(replace(gen_random_uuid()::text, '-', '') from 1 for 8));
    end if;
    return new;
end;
$$;

create trigger reports_assign_reference
before insert on public.reports
for each row execute function public.assign_report_reference();

-- Report history is an audit log. Changes must be appended as new events.
create or replace function public.prevent_report_history_mutation()
returns trigger
language plpgsql
set search_path = public
as $$
begin
    raise exception 'report_history is append-only';
end;
$$;

create trigger report_history_prevent_update
before update or delete on public.report_history
for each row execute function public.prevent_report_history_mutation();

alter table public.internal_users enable row level security;
alter table public.reports enable row level security;
alter table public.attachments enable row level security;
alter table public.report_history enable row level security;

-- Do not create anon/authenticated policies. In v1, only the trusted FastAPI server
-- uses the service role. This prevents direct browser reads and writes by default.
revoke all on table public.internal_users from anon, authenticated;
revoke all on table public.reports from anon, authenticated;
revoke all on table public.attachments from anon, authenticated;
revoke all on table public.report_history from anon, authenticated;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
    'report-attachments',
    'report-attachments',
    false,
    26214400,
    array['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/quicktime', 'application/pdf']
)
on conflict (id) do update
set public = excluded.public,
    file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;

-- Supabase owns storage.objects and already enforces Row Level Security there.
-- No storage.objects policies are intentionally created. The server creates signed URLs
-- only after its own authorisation checks in Phase 3.
