-- The FastAPI server invokes this function with Supabase's server-only service_role.
-- Public clients must not be able to call it directly.
grant execute on function public.create_report_submission(jsonb, jsonb, jsonb)
to service_role;
