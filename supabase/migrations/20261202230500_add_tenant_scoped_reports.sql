-- Scope report submission and management listing/counts by tenant_id and project_id.
-- Apply after 20261201113000_add_tenant_management_rpcs.sql.

create or replace function public.tenant_is_member_email(p_email text)
returns boolean
language sql
security definer
set search_path = public
stable
as $$
    select exists (
        select 1
        from public.tenant_memberships
        where lower(email) = lower(btrim(coalesce(p_email, '')))
    );
$$;

revoke all on function public.tenant_is_member_email(text) from public, anon, authenticated;
grant execute on function public.tenant_is_member_email(text) to service_role;

create or replace function public.create_report_submission(
    p_report jsonb,
    p_created_event jsonb,
    p_attachments jsonb default '[]'::jsonb
)
returns public.reports
language plpgsql
security definer
set search_path = public
as $$
declare
    inserted_report public.reports;
    attachment_item jsonb;
    v_tenant_id uuid := nullif(p_report->>'tenant_id', '')::uuid;
    v_project_id uuid := nullif(p_report->>'project_id', '')::uuid;
begin
    insert into public.reports (
        id,
        reference,
        description,
        additional_notes,
        report_type,
        status,
        source,
        reporter_name,
        reporter_contact,
        reporter_context,
        tenant_id,
        project_id,
        submitted_at,
        updated_at
    )
    values (
        (p_report->>'id')::uuid,
        p_report->>'reference',
        p_report->>'description',
        nullif(p_report->>'additional_notes', ''),
        (p_report->>'report_type')::public.report_type,
        (p_report->>'status')::public.report_status,
        (p_report->>'source')::public.report_source,
        nullif(p_report->>'reporter_name', ''),
        nullif(p_report->>'reporter_contact', ''),
        coalesce(p_report->'reporter_context', '{}'::jsonb),
        v_tenant_id,
        v_project_id,
        (p_report->>'submitted_at')::timestamptz,
        (p_report->>'updated_at')::timestamptz
    )
    returning * into inserted_report;

    insert into public.report_history (
        id,
        report_id,
        tenant_id,
        event_type,
        new_status,
        event_text,
        actor_type,
        actor_user_id,
        occurred_at
    )
    values (
        (p_created_event->>'id')::uuid,
        inserted_report.id,
        v_tenant_id,
        (p_created_event->>'event_type')::public.history_event_type,
        (p_created_event->>'new_status')::public.report_status,
        p_created_event->>'event_text',
        (p_created_event->>'actor_type')::public.history_actor_type,
        nullif(p_created_event->>'actor_user_id', '')::uuid,
        (p_created_event->>'occurred_at')::timestamptz
    );

    for attachment_item in select value from jsonb_array_elements(p_attachments)
    loop
        insert into public.attachments (
            id,
            report_id,
            tenant_id,
            project_id,
            original_filename,
            mime_type,
            byte_size,
            storage_object_key,
            uploaded_at
        )
        values (
            (attachment_item->>'id')::uuid,
            inserted_report.id,
            v_tenant_id,
            v_project_id,
            attachment_item->>'original_filename',
            attachment_item->>'mime_type',
            (attachment_item->>'byte_size')::bigint,
            attachment_item->>'storage_object_key',
            (attachment_item->>'uploaded_at')::timestamptz
        );

        insert into public.report_history (
            report_id,
            tenant_id,
            event_type,
            event_text,
            actor_type,
            occurred_at
        )
        values (
            inserted_report.id,
            v_tenant_id,
            'attachment_added',
            'Attachment added.',
            (p_created_event->>'actor_type')::public.history_actor_type,
            (attachment_item->>'uploaded_at')::timestamptz
        );
    end loop;

    return inserted_report;
end;
$$;

revoke all on function public.create_report_submission(jsonb, jsonb, jsonb)
from public, anon, authenticated;
grant execute on function public.create_report_submission(jsonb, jsonb, jsonb)
to service_role;

create or replace function public.manage_list_tenant_reports(
    p_search text default null,
    p_status text default null,
    p_report_type text default null,
    p_tenant_id uuid default null,
    p_project_id uuid default null,
    p_include_unscoped boolean default false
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
    attachment_count bigint,
    tenant_id uuid,
    project_id uuid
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
        count(a.id) as attachment_count,
        r.tenant_id,
        r.project_id
    from public.reports r
    left join public.attachments a on a.report_id = r.id
    where (
        (p_tenant_id is not null and r.tenant_id = p_tenant_id)
        or (p_tenant_id is null and p_include_unscoped and r.tenant_id is null)
    )
      and (p_project_id is null or r.project_id = p_project_id)
      and (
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

revoke all on function public.manage_list_tenant_reports(text, text, text, uuid, uuid, boolean)
from public, anon, authenticated;
grant execute on function public.manage_list_tenant_reports(text, text, text, uuid, uuid, boolean)
to service_role;

create or replace function public.manage_tenant_report_counts(
    p_tenant_id uuid default null,
    p_project_id uuid default null,
    p_include_unscoped boolean default false
)
returns table (status public.report_status, report_count bigint)
language sql
security definer
set search_path = public
stable
as $$
    select r.status, count(*) as report_count
    from public.reports r
    where (
        (p_tenant_id is not null and r.tenant_id = p_tenant_id)
        or (p_tenant_id is null and p_include_unscoped and r.tenant_id is null)
    )
      and (p_project_id is null or r.project_id = p_project_id)
    group by r.status;
$$;

revoke all on function public.manage_tenant_report_counts(uuid, uuid, boolean)
from public, anon, authenticated;
grant execute on function public.manage_tenant_report_counts(uuid, uuid, boolean)
to service_role;
