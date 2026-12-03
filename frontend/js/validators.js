// Validaciones y reglas de estado alineadas con Workflow 02 y migración 009.
// La autoridad definitiva permanece en el backend/RPC.

export const CORRELATION_ID_REGEX = /^[a-zA-Z0-9_-]{8,64}$/;
export const IDEMPOTENCY_KEY_REGEX = /^[a-zA-Z0-9_:-]{8,128}$/;
export const UUID_REGEX = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export const STATUS_LABELS_ES = {
  draft: 'Borrador',
  awaiting_customer_info: 'Esperando información',
  pending_parts_verification: 'Verificación de refacciones',
  parts_unavailable: 'Refacciones no disponibles',
  pending_approval: 'Pendiente de aprobación',
  confirmed: 'Confirmada',
  rejected: 'Rechazada',
  cancelled: 'Cancelada',
  completed: 'Completada',
  expired: 'Expirada'
};

export const OBSERVATION_REQUIRED_ACTIONS = new Set([
  'reject',
  'request_more_info',
  'resume_after_info',
  'mark_parts_unavailable',
  'escalate_safety'
]);

export const IRREVERSIBLE_ACTIONS = new Set([
  'authorize',
  'approve',
  'reject',
  'escalate_safety'
]);

export const ACTION_CATALOG = [
  { id: 'authorize', label: 'Autorizar cita', variant: 'primary' },
  { id: 'mark_parts_available', label: 'Marcar refacciones disponibles', variant: 'primary' },
  { id: 'mark_parts_unavailable', label: 'Refacciones no disponibles', variant: 'warning' },
  { id: 'request_more_info', label: 'Solicitar más información', variant: 'secondary' },
  { id: 'resume_after_info', label: 'Reanudar tras información', variant: 'primary' },
  { id: 'escalate_safety', label: 'Escalar alerta de seguridad', variant: 'warning' },
  { id: 'reject', label: 'Rechazar solicitud', variant: 'danger' }
];

export function isValidCorrelationId(value) {
  return typeof value === 'string' && CORRELATION_ID_REGEX.test(value.trim());
}

export function isValidIdempotencyKey(value) {
  return typeof value === 'string' && IDEMPOTENCY_KEY_REGEX.test(value.trim());
}

export function generateTraceIds(requestId, action) {
  const rand = Math.random().toString(36).slice(2, 10);
  const ts = Date.now().toString(36);
  const shortReq = String(requestId || 'req').replace(/[^a-zA-Z0-9]/g, '').slice(0, 8) || 'req';
  const correlation_id = `ui_${shortReq}_${ts}_${rand}`.slice(0, 64);
  const idempotency_key = `ui:${shortReq}:${action}:${ts}:${rand}`.slice(0, 128);
  return { correlation_id, idempotency_key };
}

export function buildDecisionFingerprint({ requestId, action, observations, slotId, expectedStatus }) {
  return JSON.stringify({
    requestId: String(requestId || ''),
    action: String(action || ''),
    observations: String(observations || '').trim(),
    slotId: action === 'approve' ? String(slotId || '') : '',
    expectedStatus: String(expectedStatus || '')
  });
}

export function createRetryIdempotencyManager(traceFactory = generateTraceIds) {
  let activeOp = null;

  return {
    beginOrReuse(params) {
      const fingerprint = buildDecisionFingerprint(params);
      if (activeOp && activeOp.fingerprint === fingerprint && activeOp.retryPending) {
        activeOp.retryPending = false;
        return {
          correlation_id: activeOp.trace.correlation_id,
          idempotency_key: activeOp.trace.idempotency_key,
          isRetry: true
        };
      }
      const trace = traceFactory(params.requestId, params.action);
      activeOp = {
        fingerprint,
        trace: {
          correlation_id: trace.correlation_id,
          idempotency_key: trace.idempotency_key
        },
        retryPending: false
      };
      return {
        correlation_id: activeOp.trace.correlation_id,
        idempotency_key: activeOp.trace.idempotency_key,
        isRetry: false
      };
    },
    markRetryableFailure() {
      if (activeOp) {
        activeOp.retryPending = true;
      }
    },
    clear() {
      activeOp = null;
    },
    getPendingContext() {
      return activeOp && activeOp.retryPending
        ? { fingerprint: activeOp.fingerprint, ...activeOp.trace }
        : null;
    }
  };
}

export function getAllowedActionsForRequest(request, advisorRole, hasConfirmedAppointment) {
  if (!request || !request.status) return [];
  const status = request.status;
  const isCritical = Boolean(request.is_safety_critical);
  const isAdmin = advisorRole === 'admin';
  const actions = new Set();

  if (status === 'pending_approval' || (status === 'confirmed' && !hasConfirmedAppointment)) {
    if (!isCritical || isAdmin) {
      actions.add('authorize');
    }
  }
  if (
    status === 'pending_parts_verification' ||
    status === 'parts_unavailable' ||
    status === 'pending_approval' ||
    status === 'awaiting_customer_info' ||
    (status === 'confirmed' && !hasConfirmedAppointment)
  ) {
    if (!isCritical || isAdmin) {
      actions.add('reject');
    }
  }
  if (
    status === 'pending_parts_verification' ||
    status === 'parts_unavailable' ||
    status === 'pending_approval'
  ) {
    actions.add('request_more_info');
  }
  if (status === 'awaiting_customer_info') {
    actions.add('resume_after_info');
  }
  if (status === 'pending_parts_verification') {
    actions.add('mark_parts_unavailable');
    actions.add('mark_parts_available');
  }
  if (status === 'parts_unavailable') {
    actions.add('mark_parts_available');
  }
  if (!['rejected', 'cancelled', 'completed', 'expired'].includes(status) && !hasConfirmedAppointment) {
    actions.add('escalate_safety');
  }

  return ACTION_CATALOG.filter((a) => actions.has(a.id));
}

export function validateDecisionInput({ requestId, action, observations, slotId }) {
  if (!UUID_REGEX.test(String(requestId || ''))) {
    return { ok: false, message: 'Identificador de solicitud inválido.' };
  }
  const obs = String(observations || '').trim();
  if (OBSERVATION_REQUIRED_ACTIONS.has(action) && obs.length === 0) {
    return { ok: false, message: 'Las observaciones son obligatorias para esta acción.' };
  }
  if (action === 'approve' && slotId && !UUID_REGEX.test(String(slotId || ''))) {
    return { ok: false, message: 'El horario seleccionado no es válido.' };
  }
  return { ok: true, observations: obs || null };
}

export function hasVerifiedAppointment(data) {
  if (!data || typeof data !== 'object') return false;
  return Boolean(
    typeof data.appointment_id === 'string' && UUID_REGEX.test(data.appointment_id) &&
    typeof data.slot_id === 'string' && UUID_REGEX.test(data.slot_id) &&
    typeof data.confirmation_code === 'string' && data.confirmation_code.trim() !== '' &&
    data.appointment_status === 'confirmed' &&
    typeof data.confirmed_at === 'string' && !Number.isNaN(Date.parse(data.confirmed_at))
  );
}

// Aviso a Slack tras la decisión del asesor (2026-12-03). Antes, cualquier envío fallido u omitido mostraba
// «Requiere revisión de la integración», aunque la causa fuera que el ambiente no tiene Slack o que el bot no está
// en el canal privado. Devuelve { text, type } para el mensaje del Panel; la decisión ya quedó registrada.
const SLACK_CAUSES = {
  SLACK_NOT_CONFIGURED: 'Slack no está configurado en este ambiente; autoriza la cita desde este Panel.',
  channel_not_found: 'Slack no encontró el canal de aprobación: invita al bot al canal privado (/invite) y verifica el ID del canal.',
  not_in_channel: 'El bot de Slack no es miembro del canal de aprobación: invítalo con /invite.',
  is_archived: 'El canal de aprobación de Slack está archivado.',
  invalid_auth: 'La credencial del bot de Slack no es válida.',
  not_authed: 'Falta la credencial del bot de Slack.',
  token_revoked: 'La credencial del bot de Slack fue revocada; reinstala la app.',
  account_inactive: 'La app de Slack está desactivada; reinstala la app.',
  missing_scope: 'A la app de Slack le falta el permiso chat:write.',
  ratelimited: 'Slack limitó los envíos por exceso de solicitudes; intenta más tarde.'
};

export function slackDeliveryNote(slackNotification, slackError) {
  if (slackNotification === 'sent') {
    return { text: ' Aviso enviado a Slack; continúa la aprobación allí.', type: 'success' };
  }
  // Omitido por regla de negocio (preventivo ordinario o estado distinto): no es una falla de entrega.
  if (slackNotification === 'skipped' && !slackError) return { text: '', type: 'success' };
  if (slackNotification !== 'failed' && slackNotification !== 'skipped') return { text: '', type: 'success' };
  const code = typeof slackError === 'string' ? slackError.trim().slice(0, 60) : '';
  let cause = SLACK_CAUSES[code];
  if (!cause) {
    // HTTP_5xx o excepción de httpx (ReadTimeout, ConnectError…); los códigos de Slack van en minúsculas.
    cause = /^HTTP_/.test(code) || /^[A-Z][A-Za-z]*(?:Error|Timeout|Exception)$/.test(code)
      ? 'No hubo respuesta válida de Slack (red o tiempo de espera).'
      : `Slack rechazó el aviso${code ? ` (código ${code})` : ''}.`;
  }
  const type = code === 'SLACK_NOT_CONFIGURED' ? 'info' : 'warning';
  return { text: ` El aviso no llegó a Slack: ${cause} La decisión quedó registrada; no la repitas.`, type };
}
