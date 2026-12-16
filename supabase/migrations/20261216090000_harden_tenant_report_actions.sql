-- Harden report actions for multi-tenant workspaces.
--
-- 1. manage_apply_report_action now authorises the actor per report:
--    * tenant-scoped reports: an active member of that organization with the
--      owner, admin, or manager role (or an active internal manager);
--    * legacy reports without a tenant: an active internal manager, as before.
-- 2. Duplicate links can only point at a report in the same organization
--    (or another legacy report), and the error no longer reveals whether a
--    reference exists elsewhere.
-- 3. History rows written by report actions carry the report's tenant_id.
-- 4. tenant_delete_organization lets the server roll back a failed onboarding.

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
    actor_is_internal_manager boolean;
begin
    select * into target_report
    from public.reports
    where reference = p_reference
    for update;

    if not found then
        raise exception 'Report % was not found', p_reference;
    end if;

    select exists (
        select 1
        from public.internal_users
        where id = p_actor_user_id
          and active = true
          and role = 'manager'
    ) into actor_is_internal_manager;

    if target_report.tenant_id is null then
        if not actor_is_internal_manager then
            raise exception 'Only an active manager may update reports';
        end if;
    elsif not actor_is_internal_manager and not exists (
        select 1
        from public.tenant_memberships m
        join public.internal_users u on u.id = m.user_id and u.active = true
        where m.tenant_id = target_report.tenant_id
          and m.user_id = p_actor_user_id
          and m.role in ('owner', 'admin', 'manager')
    ) then
        raise exception 'Only an organization manager may update reports';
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
        where reference = duplicate_text
          and tenant_id is not distinct from target_report.tenant_id;

        if not found then
            raise exception 'The canonical report reference was not found in this organization';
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
            report_id, tenant_id, event_type, prior_status, new_status, event_text,
            actor_type, actor_user_id
        ) values (
            target_report.id, target_report.tenant_id, 'status_changed', prior_status,
            effective_status, coalesce(note_text, resolution_text, 'Status updated.'),
            'internal', p_actor_user_id
        );
    end if;

    if canonical_report.id is not null then
        insert into public.report_history (
            report_id, tenant_id, event_type, event_text, actor_type, actor_user_id
        ) values (
            target_report.id, target_report.tenant_id, 'duplicate_linked',
            'Linked to canonical report ' || canonical_report.reference || '.',
            'internal', p_actor_user_id
        );
    end if;

    if note_text is not null and effective_status = prior_status then
        insert into public.report_history (
            report_id, tenant_id, event_type, event_text, actor_type, actor_user_id
        ) values (
            target_report.id, target_report.tenant_id, 'note_added', note_text,
            'internal', p_actor_user_id
        );
    elsif resolution_text is not null and effective_status = prior_status then
        insert into public.report_history (
            report_id, tenant_id, event_type, event_text, actor_type, actor_user_id
        ) values (
            target_report.id, target_report.tenant_id, 'note_added',
            'Resolution: ' || resolution_text, 'internal', p_actor_user_id
        );
    end if;

    return target_report;
end;
$$;

-- Backfill tenant_id on history rows written by earlier report actions.
update public.report_history h
set tenant_id = r.tenant_id
from public.reports r
where h.report_id = r.id
  and h.tenant_id is null
  and r.tenant_id is not null;

create or replace function public.tenant_delete_organization(p_tenant_id uuid)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
    -- Projects and memberships cascade; reports keep their rows with tenant_id set to null.
    delete from public.organizations where id = p_tenant_id;
end;
$$;

revoke all on function public.manage_apply_report_action(text, uuid, public.report_status, text, text, text) from public, anon, authenticated;
grant execute on function public.manage_apply_report_action(text, uuid, public.report_status, text, text, text) to service_role;

revoke all on function public.tenant_delete_organization(uuid) from public, anon, authenticated;
grant execute on function public.tenant_delete_organization(uuid) to service_role;
