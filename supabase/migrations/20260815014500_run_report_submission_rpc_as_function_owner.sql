-- The RPC is only executable by service_role, but it must use its owner's table
-- permissions to atomically create the report, initial history, and attachments.
alter function public.create_report_submission(jsonb, jsonb, jsonb)
security definer;

-- Retain a predictable, minimal search path for this security-definer function.
alter function public.create_report_submission(jsonb, jsonb, jsonb)
set search_path = public;
