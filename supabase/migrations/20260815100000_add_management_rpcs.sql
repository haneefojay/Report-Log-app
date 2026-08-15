-- Phase 3: server-only internal management operations.
-- Every RPC runs as its owner and is callable only by the FastAPI server's service_role.

create or replace function public.manage_current_internal_user(p_user_id uuid)
returns setof public.internal_users
language sql
security definer
set search_path = public
stable
as $$
    select *
    from public.internal_users
    where id = p_user_id
      and active = true;
$$;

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
begin
    if p_email is null or char_length(btrim(p_email)) = 0 then
        raise exception 'An internal user email is required';
    end if;

    insert into public.internal_users (id, email, display_name, role)
    values (
        p_user_id,
        lower(btrim(p_email)),
        coalesce(nullif(btrim(p_display_name), ''), lower(btrim(p_email))),
        p_initial_role
    )
    on conflict (id) do update
    set email = excluded.email,
        display_name = excluded.display_name
    returning * into synced_user;

    return synced_user;
end;
$$;

create or replace function public.manage_list_reports(
    p_search text default null,
    p_status text default null,
    p_report_type text default null
)
returns table (
    id uuid,
    reference text,
    description text,
    report_type public.report_type,
    status public.report_status,
    source public.report_source,
    reporter_name text,
    submitted_at timestamptz,
    updated_at timestamptz,
    attachment_count bigint
)
language sql
security definer
set search_path = public
stable
as $$
    select
        r.id,
        r.reference,
        r.description,
        r.report_type,
        r.status,
        r.source,
        r.reporter_name,
        r.submitted_at,
        r.updated_at,
        count(a.id) as attachment_count
    from public.reports r
    left join public.attachments a on a.report_id = r.id
    where (
        p_search is null
        or r.reference ilike '%' || btrim(p_search) || '%'
        or r.description ilike '%' || btrim(p_search) || '%'
        or coalesce(r.additional_notes, '') ilike '%' || btrim(p_search) || '%'
        or coalesce(r.reporter_name, '') ilike '%' || btrim(p_search) || '%'
    )
      and (p_status is null or r.status::text = p_status)
      and (p_report_type is null or r.report_type::text = p_report_type)
    group by r.id
    order by r.updated_at desc, r.submitted_at desc;
$$;

create or replace function public.manage_report_counts()
returns table (status public.report_status, report_count bigint)
language sql
security definer
set search_path = public
stable
as $$
    select r.status, count(*) as report_count
    from public.reports r
    group by r.status;
$$;

create or replace function public.manage_report_detail(p_reference text)
returns jsonb
language sql
security definer
set search_path = public
stable
as $$
    select jsonb_build_object(
        'report', to_jsonb(r),
        'attachments', coalesce(
            (
                select jsonb_agg(to_jsonb(a) order by a.uploaded_at asc)
                from public.attachments a
                where a.report_id = r.id
            ),
            '[]'::jsonb
        ),
        'history', coalesce(
            (
                select jsonb_agg(
                    to_jsonb(h) || jsonb_build_object(
                        'actor_display_name', coalesce(u.display_name, h.actor_type::text)
                    )
                    order by h.occurred_at asc
                )
                from public.report_history h
                left join public.internal_users u on u.id = h.actor_user_id
                where h.report_id = r.id
            ),
            '[]'::jsonb
        )
    )
    from public.reports r
    where r.reference = p_reference;
$$;

create or replace function public.manage_apply_report_action(
    p_reference text,
    p_actor_user_id uuid,
    p_new_status public.report_status default null,
    p_internal_note text default null,
    p_resolution_note text default null,
    p_duplicate_reference text default null
)
returns public.reports
language plpgsql
security definer
set search_path = public
as $$
declare
    target_report public.reports;
    canonical_report public.reports;
    prior_status public.report_status;
    effective_status public.report_status;
    note_text text;
    resolution_text text;
    duplicate_text text;
begin
    if not exists (
        select 1
        from public.internal_users
        where id = p_actor_user_id
          and active = true
          and role = 'manager'
    ) then
        raise exception 'Only an active manager may update reports';
    end if;

    select * into target_report
    from public.reports
    where reference = p_reference
    for update;

    if not found then
        raise exception 'Report % was not found', p_reference;
    end if;
    prior_status := target_report.status;

    note_text := nullif(btrim(p_internal_note), '');
    resolution_text := nullif(btrim(p_resolution_note), '');
    duplicate_text := nullif(btrim(p_duplicate_reference), '');

    if p_new_status is null and note_text is null and resolution_text is null
       and duplicate_text is null then
        raise exception 'Choose a change before saving';
    end if;

    if duplicate_text is not null then
        select * into canonical_report
        from public.reports
        where reference = duplicate_text;

        if not found then
            raise exception 'The canonical report reference was not found';
        end if;
        if canonical_report.id = target_report.id then
            raise exception 'A report cannot be marked as a duplicate of itself';
        end if;
        if p_new_status is not null and p_new_status <> 'duplicate' then
            raise exception 'A duplicate link sets the status to Duplicate';
        end if;
        effective_status := 'duplicate';
    else
        effective_status := coalesce(p_new_status, target_report.status);
    end if;

    if effective_status in ('resolved', 'closed')
       and resolution_text is null
       and coalesce(target_report.resolution_note, '') = '' then
        raise exception 'A resolution note is required before resolving or closing';
    end if;

    update public.reports
    set status = effective_status,
        duplicate_of_report_id = case
            when canonical_report.id is not null then canonical_report.id
            else duplicate_of_report_id
        end,
        resolution_note = coalesce(resolution_text, resolution_note),
        resolved_at = case
            when effective_status = 'resolved' and target_report.status <> 'resolved'
                then now()
            else resolved_at
        end,
        closed_at = case
            when effective_status = 'closed' and target_report.status <> 'closed'
                then now()
            else closed_at
        end
    where id = target_report.id
    returning * into target_report;

    if effective_status <> prior_status then
        insert into public.report_history (
            report_id, event_type, prior_status, new_status, event_text, actor_type, actor_user_id
        ) values (
            target_report.id, 'status_changed', prior_status, effective_status,
            coalesce(note_text, resolution_text, 'Status updated.'), 'internal', p_actor_user_id
        );
    end if;

    if canonical_report.id is not null then
        insert into public.report_history (
            report_id, event_type, event_text, actor_type, actor_user_id
        ) values (
            target_report.id, 'duplicate_linked',
            'Linked to canonical report ' || canonical_report.reference || '.',
            'internal', p_actor_user_id
        );
    end if;

    if note_text is not null and effective_status = prior_status then
        insert into public.report_history (
            report_id, event_type, event_text, actor_type, actor_user_id
        ) values (
            target_report.id, 'note_added', note_text, 'internal', p_actor_user_id
        );
    elsif resolution_text is not null and effective_status = prior_status then
        insert into public.report_history (
            report_id, event_type, event_text, actor_type, actor_user_id
        ) values (
            target_report.id, 'note_added', 'Resolution: ' || resolution_text,
            'internal', p_actor_user_id
        );
    end if;

    return target_report;
end;
$$;

revoke all on function public.manage_current_internal_user(uuid) from public, anon, authenticated;
revoke all on function public.manage_sync_internal_user(uuid, text, text, public.internal_role) from public, anon, authenticated;
revoke all on function public.manage_list_reports(text, text, text) from public, anon, authenticated;
revoke all on function public.manage_report_counts() from public, anon, authenticated;
revoke all on function public.manage_report_detail(text) from public, anon, authenticated;
revoke all on function public.manage_apply_report_action(text, uuid, public.report_status, text, text, text) from public, anon, authenticated;

grant execute on function public.manage_current_internal_user(uuid) to service_role;
grant execute on function public.manage_sync_internal_user(uuid, text, text, public.internal_role) to service_role;
grant execute on function public.manage_list_reports(text, text, text) to service_role;
grant execute on function public.manage_report_counts() to service_role;
grant execute on function public.manage_report_detail(text) to service_role;
grant execute on function public.manage_apply_report_action(text, uuid, public.report_status, text, text, text) to service_role;
