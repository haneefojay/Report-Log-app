-- Multi-tenant management RPCs, pending email memberships, and landlord overview.
-- Apply after 20261115120000_add_multi_tenant_foundation.sql.

-- Allow pending memberships before an invited user signs into Supabase Auth for the first time.
alter table public.tenant_memberships
    alter column user_id drop not null;

update public.tenant_memberships
set email = lower(btrim(email))
where email <> lower(btrim(email));

create unique index if not exists tenant_memberships_tenant_email_idx
    on public.tenant_memberships (tenant_id, lower(email));

-- Link any pending email-based memberships when a user authenticates.
create or replace function public.tenant_sync_user_memberships(
    p_user_id uuid,
    p_email text
)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
    if p_user_id is null or p_email is null or char_length(btrim(p_email)) = 0 then
        return;
    end if;

    update public.tenant_memberships
    set user_id = p_user_id
    where user_id is null
      and lower(email) = lower(btrim(p_email));
end;
$$;

-- Landlord overview: list every organization with project, member, and report counts.
create or replace function public.tenant_list_all_organizations()
returns table (
    id uuid,
    name text,
    slug text,
    logo_url text,
    settings jsonb,
    created_at timestamptz,
    updated_at timestamptz,
    project_count bigint,
    member_count bigint,
    report_count bigint
)
language sql
security definer
set search_path = public
stable
as $$
    select
        o.id,
        o.name,
        o.slug,
        o.logo_url,
        o.settings,
        o.created_at,
        o.updated_at,
        (select count(*) from public.projects p where p.tenant_id = o.id) as project_count,
        (select count(*) from public.tenant_memberships m where m.tenant_id = o.id) as member_count,
        (select count(*) from public.reports r where r.tenant_id = o.id) as report_count
    from public.organizations o
    order by o.created_at desc, o.name asc;
$$;

create or replace function public.tenant_list_user_organizations(
    p_user_id uuid,
    p_email text default null
)
returns setof public.organizations
language sql
security definer
set search_path = public
stable
as $$
    select distinct o.*
    from public.organizations o
    join public.tenant_memberships m on m.tenant_id = o.id
    where m.user_id = p_user_id
       or (p_email is not null and lower(m.email) = lower(btrim(p_email)))
    order by o.created_at asc, o.name asc;
$$;

create or replace function public.tenant_get_organization_by_id(p_tenant_id uuid)
returns setof public.organizations
language sql
security definer
set search_path = public
stable
as $$
    select * from public.organizations where id = p_tenant_id;
$$;

create or replace function public.tenant_get_organization_by_slug(p_slug text)
returns setof public.organizations
language sql
security definer
set search_path = public
stable
as $$
    select * from public.organizations where slug = lower(btrim(p_slug));
$$;

create or replace function public.tenant_create_organization(
    p_name text,
    p_slug text,
    p_owner_user_id uuid default null,
    p_owner_email text default null
)
returns public.organizations
language plpgsql
security definer
set search_path = public
as $$
declare
    v_slug text := lower(btrim(p_slug));
    v_email text := lower(btrim(coalesce(p_owner_email, '')));
    v_resolved_user_id uuid := p_owner_user_id;
    v_org public.organizations;
begin
    if char_length(btrim(coalesce(p_name, ''))) = 0 then
        raise exception 'Organization name is required.';
    end if;

    if v_email = '' then
        raise exception 'Owner email is required.';
    end if;

    if exists (select 1 from public.organizations where slug = v_slug) then
        raise exception 'Organization slug "%" is already taken.', v_slug;
    end if;

    if v_resolved_user_id is null then
        select u.id
        into v_resolved_user_id
        from auth.users u
        where lower(u.email) = v_email
        limit 1;
    end if;

    insert into public.organizations (name, slug)
    values (btrim(p_name), v_slug)
    returning * into v_org;

    insert into public.tenant_memberships (tenant_id, user_id, email, role)
    values (v_org.id, v_resolved_user_id, v_email, 'owner');

    return v_org;
end;
$$;

create or replace function public.tenant_update_organization(
    p_tenant_id uuid,
    p_name text,
    p_slug text,
    p_logo_url text default null
)
returns public.organizations
language plpgsql
security definer
set search_path = public
as $$
declare
    v_slug text := lower(btrim(p_slug));
    v_org public.organizations;
begin
    if char_length(btrim(coalesce(p_name, ''))) = 0 then
        raise exception 'Organization name is required.';
    end if;

    if exists (
        select 1 from public.organizations
        where slug = v_slug and id <> p_tenant_id
    ) then
        raise exception 'Organization slug "%" is already taken.', v_slug;
    end if;

    update public.organizations
    set name = btrim(p_name),
        slug = v_slug,
        logo_url = nullif(btrim(coalesce(p_logo_url, '')), '')
    where id = p_tenant_id
    returning * into v_org;

    if not found then
        raise exception 'Organization not found.';
    end if;

    return v_org;
end;
$$;

create or replace function public.tenant_get_membership(
    p_tenant_id uuid,
    p_user_id uuid
)
returns setof public.tenant_memberships
language sql
security definer
set search_path = public
stable
as $$
    select *
    from public.tenant_memberships
    where tenant_id = p_tenant_id
      and user_id = p_user_id;
$$;

create or replace function public.tenant_list_memberships(p_tenant_id uuid)
returns setof public.tenant_memberships
language sql
security definer
set search_path = public
stable
as $$
    select *
    from public.tenant_memberships
    where tenant_id = p_tenant_id
    order by created_at asc, email asc;
$$;

create or replace function public.tenant_add_membership(
    p_tenant_id uuid,
    p_user_id uuid default null,
    p_email text default null,
    p_role public.tenant_role default 'viewer',
    p_display_name text default null
)
returns public.tenant_memberships
language plpgsql
security definer
set search_path = public
as $$
declare
    v_email text := lower(btrim(coalesce(p_email, '')));
    v_resolved_user_id uuid := p_user_id;
    v_membership public.tenant_memberships;
begin
    if v_email = '' then
        raise exception 'Member email is required.';
    end if;

    if exists (
        select 1 from public.tenant_memberships
        where tenant_id = p_tenant_id and lower(email) = v_email
    ) then
        raise exception 'User is already a member of this organization.';
    end if;

    if v_resolved_user_id is null then
        select u.id
        into v_resolved_user_id
        from auth.users u
        where lower(u.email) = v_email
        limit 1;
    end if;

    insert into public.tenant_memberships (tenant_id, user_id, email, display_name, role)
    values (
        p_tenant_id,
        v_resolved_user_id,
        v_email,
        nullif(btrim(coalesce(p_display_name, '')), ''),
        p_role
    )
    returning * into v_membership;

    return v_membership;
end;
$$;

create or replace function public.tenant_update_membership_role_by_id(
    p_tenant_id uuid,
    p_membership_id uuid,
    p_role public.tenant_role
)
returns public.tenant_memberships
language plpgsql
security definer
set search_path = public
as $$
declare
    v_membership public.tenant_memberships;
begin
    update public.tenant_memberships
    set role = p_role
    where tenant_id = p_tenant_id
      and id = p_membership_id
    returning * into v_membership;

    if not found then
        raise exception 'Membership not found.';
    end if;

    return v_membership;
end;
$$;

create or replace function public.tenant_remove_membership_by_id(
    p_tenant_id uuid,
    p_membership_id uuid
)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
    delete from public.tenant_memberships
    where tenant_id = p_tenant_id
      and id = p_membership_id;
end;
$$;

create or replace function public.tenant_create_project(
    p_tenant_id uuid,
    p_name text,
    p_slug text,
    p_description text default null,
    p_is_public boolean default true
)
returns public.projects
language plpgsql
security definer
set search_path = public
as $$
declare
    v_slug text := lower(btrim(p_slug));
    v_project public.projects;
begin
    if char_length(btrim(coalesce(p_name, ''))) = 0 then
        raise exception 'Project name is required.';
    end if;

    if exists (
        select 1 from public.projects
        where tenant_id = p_tenant_id and slug = v_slug
    ) then
        raise exception 'Project slug "%" is already in use within this organization.', v_slug;
    end if;

    insert into public.projects (tenant_id, name, slug, description, is_public)
    values (
        p_tenant_id,
        btrim(p_name),
        v_slug,
        nullif(btrim(coalesce(p_description, '')), ''),
        coalesce(p_is_public, true)
    )
    returning * into v_project;

    return v_project;
end;
$$;

create or replace function public.tenant_update_project(
    p_tenant_id uuid,
    p_project_id uuid,
    p_name text,
    p_slug text,
    p_description text default null,
    p_is_public boolean default true
)
returns public.projects
language plpgsql
security definer
set search_path = public
as $$
declare
    v_slug text := lower(btrim(p_slug));
    v_project public.projects;
begin
    if char_length(btrim(coalesce(p_name, ''))) = 0 then
        raise exception 'Project name is required.';
    end if;

    if exists (
        select 1 from public.projects
        where tenant_id = p_tenant_id
          and slug = v_slug
          and id <> p_project_id
    ) then
        raise exception 'Project slug "%" is already in use within this organization.', v_slug;
    end if;

    update public.projects
    set name = btrim(p_name),
        slug = v_slug,
        description = nullif(btrim(coalesce(p_description, '')), ''),
        is_public = coalesce(p_is_public, true)
    where tenant_id = p_tenant_id
      and id = p_project_id
    returning * into v_project;

    if not found then
        raise exception 'Project not found.';
    end if;

    return v_project;
end;
$$;

create or replace function public.tenant_get_project_by_slug(
    p_tenant_id uuid,
    p_slug text
)
returns setof public.projects
language sql
security definer
set search_path = public
stable
as $$
    select *
    from public.projects
    where tenant_id = p_tenant_id
      and slug = lower(btrim(p_slug));
$$;

create or replace function public.tenant_get_project_by_id(p_project_id uuid)
returns setof public.projects
language sql
security definer
set search_path = public
stable
as $$
    select * from public.projects where id = p_project_id;
$$;

create or replace function public.tenant_list_projects(p_tenant_id uuid)
returns setof public.projects
language sql
security definer
set search_path = public
stable
as $$
    select *
    from public.projects
    where tenant_id = p_tenant_id
    order by created_at asc, name asc;
$$;

revoke all on function public.tenant_sync_user_memberships(uuid, text) from public, anon, authenticated;
revoke all on function public.tenant_list_all_organizations() from public, anon, authenticated;
revoke all on function public.tenant_list_user_organizations(uuid, text) from public, anon, authenticated;
revoke all on function public.tenant_get_organization_by_id(uuid) from public, anon, authenticated;
revoke all on function public.tenant_get_organization_by_slug(text) from public, anon, authenticated;
revoke all on function public.tenant_create_organization(text, text, uuid, text) from public, anon, authenticated;
revoke all on function public.tenant_update_organization(uuid, text, text, text) from public, anon, authenticated;
revoke all on function public.tenant_get_membership(uuid, uuid) from public, anon, authenticated;
revoke all on function public.tenant_list_memberships(uuid) from public, anon, authenticated;
revoke all on function public.tenant_add_membership(uuid, uuid, text, public.tenant_role, text) from public, anon, authenticated;
revoke all on function public.tenant_update_membership_role_by_id(uuid, uuid, public.tenant_role) from public, anon, authenticated;
revoke all on function public.tenant_remove_membership_by_id(uuid, uuid) from public, anon, authenticated;
revoke all on function public.tenant_create_project(uuid, text, text, text, boolean) from public, anon, authenticated;
revoke all on function public.tenant_update_project(uuid, uuid, text, text, text, boolean) from public, anon, authenticated;
revoke all on function public.tenant_get_project_by_slug(uuid, text) from public, anon, authenticated;
revoke all on function public.tenant_get_project_by_id(uuid) from public, anon, authenticated;
revoke all on function public.tenant_list_projects(uuid) from public, anon, authenticated;

grant execute on function public.tenant_sync_user_memberships(uuid, text) to service_role;
grant execute on function public.tenant_list_all_organizations() to service_role;
grant execute on function public.tenant_list_user_organizations(uuid, text) to service_role;
grant execute on function public.tenant_get_organization_by_id(uuid) to service_role;
grant execute on function public.tenant_get_organization_by_slug(text) to service_role;
grant execute on function public.tenant_create_organization(text, text, uuid, text) to service_role;
grant execute on function public.tenant_update_organization(uuid, text, text, text) to service_role;
grant execute on function public.tenant_get_membership(uuid, uuid) to service_role;
grant execute on function public.tenant_list_memberships(uuid) to service_role;
grant execute on function public.tenant_add_membership(uuid, uuid, text, public.tenant_role, text) to service_role;
grant execute on function public.tenant_update_membership_role_by_id(uuid, uuid, public.tenant_role) to service_role;
grant execute on function public.tenant_remove_membership_by_id(uuid, uuid) to service_role;
grant execute on function public.tenant_create_project(uuid, text, text, text, boolean) to service_role;
grant execute on function public.tenant_update_project(uuid, uuid, text, text, text, boolean) to service_role;
grant execute on function public.tenant_get_project_by_slug(uuid, text) to service_role;
grant execute on function public.tenant_get_project_by_id(uuid) to service_role;
grant execute on function public.tenant_list_projects(uuid) to service_role;
