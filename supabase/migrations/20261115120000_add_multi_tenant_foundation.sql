-- Multi-tenant foundation: organizations, projects, memberships.
-- Apply after all v1 migrations have been applied.
-- Adds tenant_id and project_id to reports, attachments, report_history,
-- and access_directory. Existing rows receive NULL tenant/project references
-- so they remain accessible during the migration window.

-- ============================================================================
-- 1. Organizations (Tenants)
-- ============================================================================
create table public.organizations (
    id uuid primary key default gen_random_uuid(),
    name text not null check (char_length(btrim(name)) > 0),
    slug text not null unique check (slug = lower(btrim(slug))),
    logo_url text,
    settings jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create trigger organizations_set_updated_at
before update on public.organizations
for each row execute function public.set_updated_at();

alter table public.organizations enable row level security;

-- ============================================================================
-- 2. Projects (products/platforms under test within an organization)
-- ============================================================================
create table public.projects (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid not null references public.organizations(id) on delete cascade,
    name text not null check (char_length(btrim(name)) > 0),
    slug text not null check (slug = lower(btrim(slug))),
    description text,
    is_public boolean not null default true,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint projects_unique_slug_per_tenant unique (tenant_id, slug)
);

create index projects_tenant_idx on public.projects (tenant_id);

create trigger projects_set_updated_at
before update on public.projects
for each row execute function public.set_updated_at();

alter table public.projects enable row level security;

-- ============================================================================
-- 3. Tenant roles enum and memberships
-- ============================================================================
create type public.tenant_role as enum ('owner', 'admin', 'manager', 'viewer');

create table public.tenant_memberships (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid not null references public.organizations(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    email text not null,
    display_name text,
    role public.tenant_role not null default 'viewer',
    created_at timestamptz not null default now(),
    constraint tenant_memberships_unique_per_org unique (tenant_id, user_id)
);

create index tenant_memberships_user_idx on public.tenant_memberships (user_id);
create index tenant_memberships_tenant_idx on public.tenant_memberships (tenant_id);

alter table public.tenant_memberships enable row level security;

-- ============================================================================
-- 4. Add tenant_id and project_id columns to existing tables
-- ============================================================================

-- 4a. reports
alter table public.reports
    add column tenant_id uuid references public.organizations(id) on delete set null,
    add column project_id uuid references public.projects(id) on delete set null;

create index reports_tenant_project_submitted_idx
    on public.reports (tenant_id, project_id, submitted_at desc)
    where tenant_id is not null;

create index reports_tenant_status_idx
    on public.reports (tenant_id, status)
    where tenant_id is not null;

-- 4b. attachments
alter table public.attachments
    add column tenant_id uuid references public.organizations(id) on delete set null,
    add column project_id uuid references public.projects(id) on delete set null;

-- 4c. report_history
alter table public.report_history
    add column tenant_id uuid references public.organizations(id) on delete set null;

-- 4d. access_directory
alter table public.access_directory
    add column tenant_id uuid references public.organizations(id) on delete set null;

create index access_directory_tenant_idx
    on public.access_directory (tenant_id)
    where tenant_id is not null;

-- ============================================================================
-- 5. Row-Level Security policies for tenant isolation
-- ============================================================================

-- Organizations: only service_role can read/write (server-mediated access).
revoke all on table public.organizations from anon, authenticated;
create policy organizations_service_role_all on public.organizations
    for all to service_role using (true) with check (true);

-- Projects: only service_role through the server.
revoke all on table public.projects from anon, authenticated;
create policy projects_service_role_all on public.projects
    for all to service_role using (true) with check (true);

-- Memberships: only service_role through the server.
revoke all on table public.tenant_memberships from anon, authenticated;
create policy tenant_memberships_service_role_all on public.tenant_memberships
    for all to service_role using (true) with check (true);

-- Reports tenant isolation: when app.current_tenant_id is set, restrict
-- to matching tenant_id or NULL (legacy pre-tenant rows).
-- The FastAPI server sets this via SET LOCAL before queries.
create policy reports_tenant_isolation on public.reports
    for all
    to service_role
    using (
        tenant_id is null
        or tenant_id = coalesce(
            nullif(current_setting('app.current_tenant_id', true), '')::uuid,
            tenant_id
        )
    )
    with check (
        tenant_id is null
        or tenant_id = coalesce(
            nullif(current_setting('app.current_tenant_id', true), '')::uuid,
            tenant_id
        )
    );

-- ============================================================================
-- 6. Server-only management functions for tenant operations
-- ============================================================================

create or replace function public.create_organization(
    p_name text,
    p_slug text,
    p_owner_user_id uuid,
    p_owner_email text
)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
    v_org_id uuid;
begin
    insert into public.organizations (name, slug)
    values (p_name, lower(btrim(p_slug)))
    returning id into v_org_id;

    insert into public.tenant_memberships (tenant_id, user_id, email, role)
    values (v_org_id, p_owner_user_id, lower(btrim(p_owner_email)), 'owner');

    return v_org_id;
end;
$$;

revoke execute on function public.create_organization from public, anon, authenticated;
grant execute on function public.create_organization to service_role;

comment on function public.create_organization is
    'Atomically creates an organization and its owner membership. Server-only.';
