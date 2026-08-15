-- Server-owned access directory for internal reviewers and closed-test roster records.
-- Only the FastAPI server (service_role) may call these functions. The application
-- additionally checks APP_ADMINISTRATOR_EMAIL before it exposes directory changes.

create type public.access_directory_subject as enum ('internal', 'tester');

create table public.access_directory (
    id uuid primary key default gen_random_uuid(),
    email text not null unique check (email = lower(btrim(email))),
    display_name text,
    subject_type public.access_directory_subject not null,
    internal_role public.internal_role,
    active boolean not null default true,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint access_directory_subject_role_check check (
        (subject_type = 'internal' and internal_role is not null)
        or (subject_type = 'tester' and internal_role is null)
    )
);

create table public.access_directory_events (
    id uuid primary key default gen_random_uuid(),
    entry_id uuid not null references public.access_directory(id) on delete restrict,
    actor_user_id uuid not null references public.internal_users(id) on delete restrict,
    action text not null check (action in ('created', 'updated', 'deactivated')),
    occurred_at timestamptz not null default now()
);

create index access_directory_subject_active_idx
    on public.access_directory (subject_type, active, email);
create index access_directory_events_entry_occurred_idx
    on public.access_directory_events (entry_id, occurred_at desc);

create trigger access_directory_set_updated_at
before update on public.access_directory
for each row execute function public.set_updated_at();

create or replace function public.prevent_access_directory_event_mutation()
returns trigger
language plpgsql
set search_path = public
as $$
begin
    raise exception 'access_directory_events is append-only';
end;
$$;

create trigger access_directory_events_prevent_update
before update or delete on public.access_directory_events
for each row execute function public.prevent_access_directory_event_mutation();

-- Preserve existing internal access when upgrading from the environment allowlist.
insert into public.access_directory (email, display_name, subject_type, internal_role, active)
select email, display_name, 'internal', role, active
from public.internal_users
on conflict (email) do nothing;

alter table public.access_directory enable row level security;
alter table public.access_directory_events enable row level security;
revoke all on table public.access_directory from anon, authenticated;
revoke all on table public.access_directory_events from anon, authenticated;

create or replace function public.manage_sync_internal_user(
    p_user_id uuid,
    p_email text,
    p_display_name text,
    p_initial_role public.internal_role
)
returns public.internal_users
language plpgsql
security definer
set search_path = public
as $$
declare
    synced_user public.internal_users;
    configured_role public.internal_role;
begin
    if p_email is null or char_length(btrim(p_email)) = 0 then
        raise exception 'An internal user email is required';
    end if;

    select internal_role into configured_role
    from public.access_directory
    where email = lower(btrim(p_email))
      and subject_type = 'internal'
      and active = true;

    insert into public.internal_users (id, email, display_name, role, active)
    values (
        p_user_id,
        lower(btrim(p_email)),
        coalesce(nullif(btrim(p_display_name), ''), lower(btrim(p_email))),
        coalesce(configured_role, p_initial_role),
        true
    )
    on conflict (id) do update
    set email = excluded.email,
        display_name = excluded.display_name,
        role = excluded.role,
        active = true
    returning * into synced_user;

    return synced_user;
end;
$$;

create or replace function public.manage_is_internal_email_allowed(p_email text)
returns boolean
language sql
security definer
set search_path = public
stable
as $$
    select exists (
        select 1
        from public.access_directory
        where email = lower(btrim(p_email))
          and subject_type = 'internal'
          and active = true
    );
$$;

create or replace function public.manage_get_internal_access_entry(p_email text)
returns setof public.access_directory
language sql
security definer
set search_path = public
stable
as $$
    select *
    from public.access_directory
    where email = lower(btrim(p_email))
      and subject_type = 'internal'
      and active = true;
$$;

create or replace function public.manage_list_access_directory()
returns setof public.access_directory
language sql
security definer
set search_path = public
stable
as $$
    select *
    from public.access_directory
    order by active desc, subject_type asc, email asc;
$$;

create or replace function public.manage_save_access_directory_entry(
    p_entry_id uuid,
    p_email text,
    p_display_name text,
    p_subject_type public.access_directory_subject,
    p_internal_role public.internal_role,
    p_actor_user_id uuid
)
returns public.access_directory
language plpgsql
security definer
set search_path = public
as $$
declare
    saved_entry public.access_directory;
    previous_entry public.access_directory;
    event_action text;
begin
    if not exists (
        select 1 from public.internal_users where id = p_actor_user_id and active = true
    ) then
        raise exception 'Only an active internal user may change the access directory';
    end if;
    if p_email is null or char_length(btrim(p_email)) < 3 then
        raise exception 'A valid email address is required';
    end if;
    if (p_subject_type = 'internal' and p_internal_role is null)
       or (p_subject_type = 'tester' and p_internal_role is not null) then
        raise exception 'The selected access type and role do not match';
    end if;

    if p_entry_id is null then
        insert into public.access_directory (
            email, display_name, subject_type, internal_role, active
        ) values (
            lower(btrim(p_email)), nullif(btrim(p_display_name), ''),
            p_subject_type, p_internal_role, true
        )
        returning * into saved_entry;
        event_action := 'created';
    else
        select * into previous_entry from public.access_directory where id = p_entry_id for update;
        if not found then
            raise exception 'This access record no longer exists';
        end if;
        update public.access_directory
        set email = lower(btrim(p_email)),
            display_name = nullif(btrim(p_display_name), ''),
            subject_type = p_subject_type,
            internal_role = p_internal_role,
            active = true
        where id = p_entry_id
        returning * into saved_entry;
        event_action := 'updated';
        if previous_entry.email <> saved_entry.email then
            update public.internal_users set active = false where email = previous_entry.email;
        end if;
    end if;

    if saved_entry.subject_type = 'internal' then
        update public.internal_users
        set active = saved_entry.active,
            role = saved_entry.internal_role,
            display_name = coalesce(saved_entry.display_name, email)
        where email = saved_entry.email;
    else
        update public.internal_users set active = false where email = saved_entry.email;
    end if;

    insert into public.access_directory_events (entry_id, actor_user_id, action)
    values (saved_entry.id, p_actor_user_id, event_action);
    return saved_entry;
end;
$$;

create or replace function public.manage_deactivate_access_directory_entry(
    p_entry_id uuid,
    p_actor_user_id uuid
)
returns public.access_directory
language plpgsql
security definer
set search_path = public
as $$
declare
    saved_entry public.access_directory;
begin
    if not exists (
        select 1 from public.internal_users where id = p_actor_user_id and active = true
    ) then
        raise exception 'Only an active internal user may change the access directory';
    end if;
    update public.access_directory
    set active = false
    where id = p_entry_id
    returning * into saved_entry;
    if not found then
        raise exception 'This access record no longer exists';
    end if;
    update public.internal_users set active = false where email = saved_entry.email;
    insert into public.access_directory_events (entry_id, actor_user_id, action)
    values (saved_entry.id, p_actor_user_id, 'deactivated');
    return saved_entry;
end;
$$;

revoke all on function public.manage_is_internal_email_allowed(text) from public, anon, authenticated;
revoke all on function public.manage_get_internal_access_entry(text) from public, anon, authenticated;
revoke all on function public.manage_list_access_directory() from public, anon, authenticated;
revoke all on function public.manage_save_access_directory_entry(uuid, text, text, public.access_directory_subject, public.internal_role, uuid) from public, anon, authenticated;
revoke all on function public.manage_deactivate_access_directory_entry(uuid, uuid) from public, anon, authenticated;

grant execute on function public.manage_is_internal_email_allowed(text) to service_role;
grant execute on function public.manage_get_internal_access_entry(text) to service_role;
grant execute on function public.manage_list_access_directory() to service_role;
grant execute on function public.manage_save_access_directory_entry(uuid, text, text, public.access_directory_subject, public.internal_role, uuid) to service_role;
grant execute on function public.manage_deactivate_access_directory_entry(uuid, uuid) to service_role;
