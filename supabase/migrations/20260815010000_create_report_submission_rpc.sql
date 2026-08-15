-- Atomically persist a new report, its initial history event, and any already-private
-- attachment metadata. Storage objects are uploaded by FastAPI immediately beforehand;
-- FastAPI removes them if this transaction fails.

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
        (p_report->>'submitted_at')::timestamptz,
        (p_report->>'updated_at')::timestamptz
    )
    returning * into inserted_report;

    insert into public.report_history (
        id,
        report_id,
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
            original_filename,
            mime_type,
            byte_size,
            storage_object_key,
            uploaded_at
        )
        values (
            (attachment_item->>'id')::uuid,
            inserted_report.id,
            attachment_item->>'original_filename',
            attachment_item->>'mime_type',
            (attachment_item->>'byte_size')::bigint,
            attachment_item->>'storage_object_key',
            (attachment_item->>'uploaded_at')::timestamptz
        );

        insert into public.report_history (
            report_id,
            event_type,
            event_text,
            actor_type,
            occurred_at
        )
        values (
            inserted_report.id,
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
