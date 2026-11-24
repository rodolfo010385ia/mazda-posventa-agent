-- Migración 008: Extensión de estados de solicitud, acciones de aprobación e idempotencia en approval_events.
-- Entorno académico con datos 100% sintéticos. No modifica migraciones históricas ni datos existentes.

-- 1. Ampliar estados permitidos en public.service_requests.status (agregando awaiting_customer_info y expired).
alter table public.service_requests
  drop constraint if exists service_requests_status_check;

alter table public.service_requests
  add constraint service_requests_status_check check (
    status in (
      'draft',
      'awaiting_customer_info',
      'pending_parts_verification',
      'parts_unavailable',
      'pending_approval',
      'confirmed',
      'rejected',
      'cancelled',
      'completed',
      'expired'
    )
  );

-- 2. Ampliar estados y acciones en public.approval_events para la etapa 8.4.
alter table public.approval_events
  drop constraint if exists approval_events_new_status_check;

alter table public.approval_events
  add constraint approval_events_new_status_check check (
    new_status in (
      'draft',
      'awaiting_customer_info',
      'pending_parts_verification',
      'parts_unavailable',
      'pending_approval',
      'confirmed',
      'rejected',
      'cancelled',
      'completed',
      'expired'
    )
  );

alter table public.approval_events
  drop constraint if exists approval_events_action_check;

alter table public.approval_events
  add constraint approval_events_action_check check (
    action in (
      'parts_available',
      'parts_unavailable',
      'parts_later_available',
      'authorize',
      'approve',
      'reject',
      'cancel',
      'complete',
      'preventive_auto_confirm',
      'request_more_info',
      'resume_after_info',
      'mark_parts_unavailable',
      'mark_parts_available',
      'escalate_safety',
      'expire'
    )
  );

alter table public.approval_events
  drop constraint if exists approval_observation_required;

alter table public.approval_events
  add constraint approval_observation_required check (
    action not in ('parts_unavailable', 'mark_parts_unavailable', 'reject', 'request_more_info', 'resume_after_info', 'escalate_safety')
    or length(trim(coalesce(observations, ''))) > 0
  );

-- 3. Columnas e índice único parcial para idempotencia de decisiones en approval_events.
alter table public.approval_events
  add column if not exists idempotency_key text,
  add column if not exists request_payload_hash text;

create unique index if not exists uq_approval_events_request_idem
  on public.approval_events(request_id, idempotency_key)
  where idempotency_key is not null;
