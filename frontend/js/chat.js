// Chatbot Web para clientes (prototipo académico con datos 100 % sintéticos).
// Consume sucursales, servicios y disponibilidad desde /api/v1 (proxy local -> FastAPI)
// y apartados/citas/chat mediante el proxy local -> n8n. No almacena secretos ni usa innerHTML/eval.

import { RUNTIME_CONFIG } from './runtime-config.js';

const API_BASE = typeof RUNTIME_CONFIG.apiBaseUrl === 'string'
  ? RUNTIME_CONFIG.apiBaseUrl.trim().replace(/\/+$/, '')
  : '';
const CHAT_ENDPOINT = (typeof RUNTIME_CONFIG.chatWebhookUrl === 'string' && RUNTIME_CONFIG.chatWebhookUrl.trim())
  ? RUNTIME_CONFIG.chatWebhookUrl.trim()
  : '/api/v1/chat';
const N8N_WEBHOOK_BASE = (CHAT_ENDPOINT.startsWith('http://') || CHAT_ENDPOINT.startsWith('https://')) && CHAT_ENDPOINT.endsWith('/chat')
  ? CHAT_ENDPOINT.slice(0, -'/chat'.length)
  : '';
const DRAFT_ENDPOINT = N8N_WEBHOOK_BASE ? `${N8N_WEBHOOK_BASE}/request-draft` : `${API_BASE}/api/v1/requests/draft`;
const BRANCHES_ENDPOINT = `${API_BASE}/api/v1/branches`;
const HOLDS_ENDPOINT = N8N_WEBHOOK_BASE ? `${N8N_WEBHOOK_BASE}/availability-hold` : `${API_BASE}/api/v1/availability/holds`;
const APPOINTMENTS_ENDPOINT = N8N_WEBHOOK_BASE ? `${N8N_WEBHOOK_BASE}/appointment-confirm` : `${API_BASE}/api/v1/appointments`;

function makeId(prefix) {
  const rnd = Math.random().toString(36).slice(2, 10);
  const ts = Date.now().toString(36);
  return `${prefix}_${ts}_${rnd}`;
}

const state = {
  sessionId: makeId('web_sess'),
  pendingRetryPayload: null,
  isBusy: false,
  branches: [],
  services: [],
  selectedBranch: null,
  selectedService: null,
  selectedSlot: null,
  activeHold: null,
  pendingHoldTokenBySlot: {},
  pendingDraftIdemKey: null,
  pendingConfirmIdemKey: null,
  lastRequestId: null,
  lastRequestNumber: null,
  lastRequestStatus: null,
  approvalEventId: null,
  confirmedAppointment: null,
};

const els = {
  sessionIdLabel: document.getElementById('session-id-label'),
  btnNewSession: document.getElementById('btn-new-session'),
  messages: document.getElementById('chat-messages'),
  status: document.getElementById('chat-status'),
  errorBox: document.getElementById('chat-error'),
  errorText: document.getElementById('chat-error-text'),
  btnRetry: document.getElementById('btn-retry-last'),
  form: document.getElementById('chat-form'),
  input: document.getElementById('chat-input'),
  btnSend: document.getElementById('btn-send'),
  firstName: document.getElementById('cust-first-name'),
  lastName: document.getElementById('cust-last-name'),
  phone: document.getElementById('cust-phone'),
  dealerCode: document.getElementById('dealer-code'),
  serviceCode: document.getElementById('service-code'),
  availDate: document.getElementById('availability-date'),
  availTz: document.getElementById('availability-tz'),
  btnCheckAvail: document.getElementById('btn-check-availability'),
  availStatus: document.getElementById('availability-status'),
  slotsList: document.getElementById('slots-list'),
  holdSummary: document.getElementById('hold-summary'),
  btnConfirmAppt: document.getElementById('btn-confirm-appointment'),
  vehModel: document.getElementById('veh-model'),
  vehYear: document.getElementById('veh-year'),
  vehKm: document.getElementById('veh-km'),
  privacyAccepted: document.getElementById('privacy-accepted'),
};

function appendMessage(role, text, metaText = '', isAlert = false) {
  const wrapper = document.createElement('div');
  wrapper.className = `msg ${role === 'user' ? 'msg-user' : 'msg-assistant'}${isAlert ? ' msg-alert' : ''}`;

  const bodyNode = document.createElement('div');
  bodyNode.textContent = text;
  wrapper.appendChild(bodyNode);

  if (metaText) {
    const metaNode = document.createElement('span');
    metaNode.className = 'msg-meta';
    metaNode.textContent = metaText;
    wrapper.appendChild(metaNode);
  }

  els.messages.appendChild(wrapper);
  els.messages.scrollTop = els.messages.scrollHeight;
}

function setBusy(busy) {
  state.isBusy = busy;
  els.btnSend.disabled = busy;
  els.status.classList.toggle('hidden', !busy);
}

function showError(message, canRetry) {
  els.errorText.textContent = message;
  els.btnRetry.classList.toggle('hidden', !canRetry);
  els.errorBox.classList.remove('hidden');
}

function clearError() {
  els.errorBox.classList.add('hidden');
  els.errorText.textContent = '';
}

function defaultTomorrowIso() {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 10);
}

function translateApiError(status, body, fallbackMsg) {
  const errCode = (body && (body.error_code || (body.error && body.error.code))) || '';
  const rawMsg = (body && (body.message_es || body.message || (body.error && body.error.message_es))) || '';
  if (status === 401) return 'Error de autenticación (401): credencial de servicio o sesión inválida.';
  if (status === 403) return 'Acceso no autorizado (403) para la sucursal o recurso solicitado.';
  if (status === 404) return rawMsg || 'Sucursal, servicio o recurso no encontrado (404).';
  if (status === 409 || errCode === 'AVAILABILITY_CONFLICT') {
    return rawMsg || 'Conflicto de disponibilidad (409): el horario ya fue apartado o el apartado venció. Consulta otro horario.';
  }
  if (status === 422) return rawMsg || 'Parámetros inválidos en la consulta o solicitud (422).';
  if (status >= 500) return rawMsg || 'Error temporal de comunicación con n8n, FastAPI o Supabase. Puedes reintentar.';
  return rawMsg || fallbackMsg;
}

async function loadBranches() {
  try {
    const res = await fetch(`${BRANCHES_ENDPOINT}?limit=100`, { headers: { Accept: 'application/json' } });
    const body = await res.json().catch(() => null);
    if (!res.ok || !Array.isArray(body)) {
      els.dealerCode.textContent = '';
      const opt = document.createElement('option');
      opt.value = 'SYN-064';
      opt.textContent = 'SYN-064 (respaldo local)';
      els.dealerCode.appendChild(opt);
      els.availStatus.textContent = translateApiError(res.status, body, 'No fue posible cargar sucursales.');
      return;
    }

    state.branches = body;
    els.dealerCode.textContent = '';
    for (const branch of body) {
      const opt = document.createElement('option');
      opt.value = branch.code;
      opt.textContent = `${branch.code} — ${branch.city}, ${branch.state}`;
      els.dealerCode.appendChild(opt);
    }

    const preferred = body.find((b) => b.code === 'SYN-064') || body[0];
    if (preferred) {
      els.dealerCode.value = preferred.code;
      await onBranchChanged();
    }
  } catch {
    els.availStatus.textContent = 'Error de conexión al consultar sucursales (/api/v1/branches).';
  }
}

async function onBranchChanged() {
  const code = els.dealerCode.value;
  state.selectedBranch = state.branches.find((b) => b.code === code) || null;
  state.selectedSlot = null;
  els.slotsList.textContent = '';
  els.availTz.value = state.selectedBranch ? state.selectedBranch.timezone : 'America/Mexico_City';

  if (!code) return;
  try {
    const res = await fetch(`${BRANCHES_ENDPOINT}/${encodeURIComponent(code)}/services`, {
      headers: { Accept: 'application/json' },
    });
    const body = await res.json().catch(() => null);
    if (!res.ok || !Array.isArray(body)) {
      els.serviceCode.textContent = '';
      els.availStatus.textContent = translateApiError(res.status, body, 'No fue posible cargar servicios.');
      return;
    }

    state.services = body;
    els.serviceCode.textContent = '';
    for (const svc of body) {
      const opt = document.createElement('option');
      opt.value = svc.service_code;
      const catLabel = svc.service_category === 'preventive' ? 'Preventivo' : 'Correctivo';
      opt.textContent = `${svc.service_name} (${catLabel}, ${svc.effective_duration_minutes} min)`;
      els.serviceCode.appendChild(opt);
    }
    state.selectedService = body[0] || null;
  } catch {
    els.availStatus.textContent = 'Error de conexión al consultar servicios de la sucursal.';
  }
}

async function checkAvailability() {
  clearError();
  const branchCode = els.dealerCode.value;
  const targetDate = els.availDate.value;
  const svcCode = els.serviceCode.value;
  const tz = (els.availTz.value || 'America/Mexico_City').trim();
  state.selectedService = state.services.find((s) => s.service_code === svcCode) || null;

  if (!branchCode || !targetDate) {
    els.availStatus.textContent = 'Selecciona sucursal y fecha para consultar disponibilidad.';
    return;
  }

  const params = new URLSearchParams({
    date: targetDate,
    timezone: tz,
    only_bookable: 'false',
  });
  if (svcCode) params.set('service_code', svcCode);

  els.availStatus.textContent = 'Consultando disponibilidad real en /api/v1...';
  els.slotsList.textContent = '';

  try {
    const res = await fetch(`${BRANCHES_ENDPOINT}/${encodeURIComponent(branchCode)}/availability?${params.toString()}`, {
      headers: { Accept: 'application/json' },
    });
    const body = await res.json().catch(() => null);
    if (!res.ok || !body) {
      els.availStatus.textContent = translateApiError(res.status, body, 'Error al consultar disponibilidad.');
      return;
    }

    const allSlots = Array.isArray(body.slots) ? body.slots : [];
    const bookable = allSlots.filter((s) => s.is_bookable === true);
    const closedExc = allSlots.find((s) => s.exception_is_closed === true);

    if (bookable.length === 0) {
      const reason = closedExc && closedExc.exception_reason
        ? `Sucursal cerrada en esta fecha: ${closedExc.exception_reason}.`
        : 'No hay horarios reservables para esa fecha y servicio.';
      els.availStatus.textContent = `${reason} Prueba otra fecha o sucursal.`;
      appendMessage('assistant', `${reason} Puedes seleccionar otra fecha o cambiar de sucursal.`, `Disponibilidad ${branchCode}`);
      return;
    }

    els.availStatus.textContent = `${bookable.length} horario(s) reservable(s) en ${branchCode} (${tz}):`;
    for (const slot of bookable) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'slot-btn';
      btn.dataset.slotId = slot.slot_id;
      const startLabel = String(slot.requested_local_starts_at || slot.local_starts_at).slice(0, 5);
      const endLabel = String(slot.requested_local_ends_at || slot.local_ends_at).slice(0, 5);
      btn.textContent = `${slot.local_date} · ${startLabel}–${endLabel} (${slot.available_capacity} cupo)`;
      btn.addEventListener('click', () => {
        void requestHoldForSlot(slot, btn);
      });
      els.slotsList.appendChild(btn);
    }
  } catch {
    els.availStatus.textContent = 'Error de comunicación con la API de disponibilidad.';
  }
}

function normalizePhone(rawPhone) {
  const cleaned = String(rawPhone || '').replace(/[\s\-()]/g, '').trim();
  if (!cleaned) return '';
  if (cleaned.startsWith('+')) return cleaned;
  const digits = cleaned.replace(/\D/g, '');
  if (digits.length === 10) return `+52${digits}`;
  if (digits.length >= 11 && digits.length <= 15) return `+${digits}`;
  return cleaned;
}

async function ensureDraftRequest() {
  if (state.lastRequestId) return state.lastRequestId;

  const firstName = (els.firstName.value || '').trim() || 'Cliente Web';
  const lastName = (els.lastName.value || '').trim();
  const phone = normalizePhone(els.phone.value);
  const model = (els.vehModel.value || '').trim();
  const yearNum = Number.parseInt(els.vehYear.value, 10);
  const kmNum = Number.parseInt(els.vehKm.value, 10);
  const privacyAccepted = Boolean(els.privacyAccepted.checked);

  const phoneDigits = phone.replace(/\D/g, '');
  const missing = [];
  if (!phone || phoneDigits.length < 10 || phoneDigits.length > 15) {
    missing.push('un teléfono válido de 10 a 15 dígitos (ej. 5512345678)');
  }
  if (!model) missing.push('el modelo de tu vehículo (ej. Mazda 3)');
  if (!privacyAccepted) missing.push('aceptar el aviso de privacidad');

  if (missing.length > 0) {
    showError(`Para apartar un horario, por favor completa: ${missing.join(', ')}.`, false);
    return null;
  }

  if (!state.pendingDraftIdemKey) {
    state.pendingDraftIdemKey = `draft_${state.sessionId}`;
  }

  const draftPayload = {
    idempotency_key: state.pendingDraftIdemKey,
    correlation_id: `corr_${state.sessionId}`.slice(0, 64),
    dealer_code: els.dealerCode.value || 'SYN-064',
    service_code: els.serviceCode.value || null,
    channel: 'web',
    privacy_notice_accepted: true,
    privacy_notice_version: 'v2.5-syn',
    customer: {
      first_name: firstName,
      phone,
      ...(lastName ? { last_name: lastName } : {}),
    },
    vehicle: {
      model,
      ...(!Number.isNaN(yearNum) ? { model_year: yearNum } : {}),
      ...(!Number.isNaN(kmNum) ? { odometer_km: kmNum } : {}),
    },
  };

  try {
    const res = await fetch(DRAFT_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(draftPayload),
    });
    const body = await res.json().catch(() => null);
    if (!res.ok || !body || body.ok === false || !body.request_id) {
      showError(translateApiError(res.status, body, 'No fue posible crear la solicitud borrador.'), res.status >= 500);
      return null;
    }
    state.lastRequestId = body.request_id;
    state.lastRequestNumber = body.request_number || null;
    state.lastRequestStatus = body.status || 'draft';
    return state.lastRequestId;
  } catch {
    showError('Error de comunicación al registrar la solicitud borrador vía n8n.', true);
    return null;
  }
}

async function requestHoldForSlot(slot, btnEl) {
  clearError();
  for (const node of els.slotsList.querySelectorAll('.slot-btn')) {
    node.classList.remove('selected');
  }
  btnEl.classList.add('selected');
  state.selectedSlot = slot;

  const reqId = await ensureDraftRequest();
  if (!reqId) return;

  // Clave idempotente estable por sesión + slot para reintentos seguros
  if (!state.pendingHoldTokenBySlot[slot.slot_id]) {
    state.pendingHoldTokenBySlot[slot.slot_id] = `hold_${state.sessionId}_${slot.slot_id.slice(0, 8)}`;
  }
  const holdToken = state.pendingHoldTokenBySlot[slot.slot_id];

  const payload = {
    slot_id: slot.slot_id,
    channel: 'web',
    hold_token: holdToken,
    service_id: state.selectedService ? state.selectedService.service_id : null,
    request_id: reqId,
    ttl_minutes: 15,
  };

  try {
    const res = await fetch(HOLDS_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const body = await res.json().catch(() => null);
    if (!res.ok || !body || body.ok === false) {
      const msg = translateApiError(res.status, body, 'No fue posible apartar el horario.');
      showError(msg, res.status >= 500);
      return;
    }

    state.activeHold = body;
    els.holdSummary.classList.remove('hidden', 'confirmed');
    els.holdSummary.textContent =
      `Apartado temporal activo (NO es cita confirmada). Token: ${body.hold_token}. ` +
      `Vence: ${new Date(body.expires_at).toLocaleTimeString('es-MX')}. ` +
      `Siguiente paso: envía tu solicitud en el chat para validación.`;
    appendMessage(
      'assistant',
      `Se creó un apartado temporal para el ${slot.local_date} (${String(slot.local_starts_at).slice(0, 5)}). ` +
      `Aún NO es una cita confirmada; envía tu mensaje para registrar la solicitud.`,
      `Apartado temporal · ${body.status}`
    );
    updateConfirmButtonVisibility();
  } catch {
    showError('Error de comunicación al solicitar apartado temporal vía n8n.', true);
  }
}

function updateConfirmButtonVisibility() {
  const canConfirm = Boolean(
    state.activeHold &&
    state.activeHold.status === 'active' &&
    state.lastRequestId &&
    state.approvalEventId &&
    state.lastRequestStatus !== 'confirmed'
  );
  els.btnConfirmAppt.classList.toggle('hidden', !canConfirm);
}

async function confirmApprovedAppointment() {
  if (!state.activeHold || !state.selectedSlot || !state.lastRequestId || !state.approvalEventId) return;
  clearError();

  if (!state.pendingConfirmIdemKey) {
    state.pendingConfirmIdemKey = `conf_${state.sessionId}_${state.activeHold.hold_token}`.slice(0, 128);
  }

  const payload = {
    request_id: state.lastRequestId,
    approval_event_id: state.approvalEventId,
    hold_token: state.activeHold.hold_token,
    idempotency_key: state.pendingConfirmIdemKey,
    slot_id: state.selectedSlot.slot_id,
  };

  try {
    const res = await fetch(APPOINTMENTS_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const body = await res.json().catch(() => null);
    if (!res.ok || !body || body.ok === false || body.status !== 'confirmed') {
      const msg = translateApiError(res.status, body, 'No se pudo confirmar la cita.');
      showError(msg, res.status >= 500);
      return;
    }

    state.confirmedAppointment = body;
    state.lastRequestStatus = 'confirmed';
    els.holdSummary.classList.remove('hidden');
    els.holdSummary.classList.add('confirmed');
    const summaryText =
      `Cita confirmada · Folio: ${state.lastRequestNumber || body.request_id} · ` +
      `Código: ${body.confirmation_code} · Sucursal: ${els.dealerCode.value} · ` +
      `Servicio: ${state.selectedService ? state.selectedService.service_name : 'Posventa'} · ` +
      `Fecha: ${state.selectedSlot.local_date} ${String(state.selectedSlot.local_starts_at).slice(0, 5)}.`;
    els.holdSummary.textContent = summaryText;
    els.btnConfirmAppt.classList.add('hidden');
    appendMessage('assistant', summaryText, 'Estado: Cita confirmada');
  } catch {
    showError('Error de comunicación al confirmar la cita vía n8n.', true);
  }
}

function buildPayload(messageText, existingMessageId = null) {
  const msgId = existingMessageId || makeId('msg');
  const firstName = (els.firstName.value || '').trim() || 'Cliente';
  const lastName = (els.lastName.value || '').trim();
  const phone = normalizePhone(els.phone.value);
  const model = (els.vehModel.value || '').trim();
  const yearNum = Number.parseInt(els.vehYear.value, 10);
  const kmNum = Number.parseInt(els.vehKm.value, 10);

  const customer = {
    first_name: firstName,
    preferred_contact_channel: 'web',
    privacy_notice_accepted: Boolean(els.privacyAccepted.checked),
  };
  if (lastName) customer.last_name = lastName;
  if (phone) customer.phone = phone;

  const payload = {
    channel: 'web',
    channel_user_id: state.sessionId,
    session_id: state.sessionId,
    message_id: msgId,
    message_text: messageText,
    received_at: new Date().toISOString(),
    correlation_id: `corr_${msgId}`.slice(0, 64),
    dealer_code: els.dealerCode.value || 'SYN-064',
    customer,
  };

  if (state.lastRequestId) {
    payload.existing_request_id = state.lastRequestId;
    if (state.lastRequestNumber) payload.existing_request_number = state.lastRequestNumber;
  }

  if (state.activeHold && state.activeHold.hold_id && state.activeHold.hold_token) {
    payload.existing_hold = {
      hold_id: state.activeHold.hold_id,
      hold_token: state.activeHold.hold_token,
      request_id: state.activeHold.request_id || state.lastRequestId || null,
      slot_id: state.activeHold.slot_id || (state.selectedSlot ? state.selectedSlot.slot_id : null),
      expires_at: state.activeHold.expires_at || null,
    };
  }

  if (state.selectedSlot) {
    payload.preferred_slot = {
      slot_id: state.selectedSlot.slot_id,
      starts_at: state.selectedSlot.starts_at,
      ends_at: state.selectedSlot.ends_at,
    };
  }

  if (model || !Number.isNaN(yearNum) || !Number.isNaN(kmNum)) {
    payload.vehicle = { make: 'Mazda' };
    if (model) payload.vehicle.model = model;
    if (!Number.isNaN(yearNum)) payload.vehicle.model_year = yearNum;
    if (!Number.isNaN(kmNum)) payload.vehicle.odometer_km = kmNum;
  }

  return payload;
}

async function sendChatPayload(payload, isRetry = false) {
  if (state.isBusy) return;
  clearError();
  setBusy(true);

  if (!isRetry) {
    appendMessage('user', payload.message_text, `Mensaje ${payload.message_id}`);
  }

  try {
    const res = await fetch(CHAT_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });

    const body = await res.json().catch(() => null);
    if (!res.ok && (res.status >= 500 || res.status === 404)) {
      state.pendingRetryPayload = payload;
      const errMsg = res.status === 404
        ? 'El servicio de chat no está activo en n8n local (HTTP 404). Puedes reintentar sin duplicar tu mensaje.'
        : translateApiError(res.status, body, `Error temporal HTTP ${res.status}.`);
      showError(errMsg, true);
      return;
    }

    state.pendingRetryPayload = null;
    if (!body) {
      showError(`Respuesta inválida del servidor local (HTTP ${res.status}).`, false);
      return;
    }

    if (!res.ok && res.status !== 403) {
      showError(translateApiError(res.status, body, `Error en la solicitud (HTTP ${res.status}).`), false);
      return;
    }

    const hasExistingHold = Boolean(state.activeHold && state.activeHold.hold_id && state.lastRequestId);
    if (body.request_id && (!hasExistingHold || body.request_id === state.lastRequestId || (body.hold_id && body.hold_token))) {
      state.lastRequestId = body.request_id;
      if (body.request_number) state.lastRequestNumber = body.request_number;
    } else if (body.request_number && (!hasExistingHold || body.request_id === state.lastRequestId)) {
      state.lastRequestNumber = body.request_number;
    }
    if (body.hold_id && body.hold_token) {
      state.activeHold = {
        hold_id: body.hold_id,
        hold_token: body.hold_token,
        slot_id: (state.selectedSlot && state.selectedSlot.slot_id) || null,
        expires_at: body.expires_at || null,
        request_id: state.lastRequestId || body.request_id || null,
      };
      if (els.holdSummary) {
        els.holdSummary.classList.remove('hidden', 'confirmed');
        els.holdSummary.textContent =
          `Apartado temporal activo (NO es cita confirmada). Token: ${body.hold_token}. ` +
          `Expira: ${formatDateTime(body.expires_at)}.`;
      }
    }
    if (body.decision_event_id || body.approval_event_id) {
      state.approvalEventId = body.decision_event_id || body.approval_event_id;
    }
    state.lastRequestStatus = body.internal_status || body.status || body.outcome || null;
    updateConfirmButtonVisibility();

    const replyText = body.message_es || (body.error && body.error.message_es) || 'Solicitud procesada.';
    const metaParts = [
      `Canal: ${body.channel || 'web'}`,
      `Estado: ${body.visible_status_es || body.outcome || '—'}`,
    ];
    if (body.request_number) metaParts.push(`Folio: ${body.request_number}`);
    if (body.idempotent_replay) metaParts.push('Replay idempotente');

    appendMessage('assistant', replyText, metaParts.join(' · '), Boolean(body.safety_alert || res.status === 403));
  } catch {
    state.pendingRetryPayload = payload;
    showError('No se pudo conectar con el servidor local. Puedes reintentar sin duplicar tu mensaje.', true);
  } finally {
    setBusy(false);
  }
}

function resetSession() {
  state.sessionId = makeId('web_sess');
  state.pendingRetryPayload = null;
  state.selectedSlot = null;
  state.activeHold = null;
  state.pendingHoldTokenBySlot = {};
  state.pendingDraftIdemKey = null;
  state.pendingConfirmIdemKey = null;
  state.lastRequestId = null;
  state.lastRequestNumber = null;
  state.lastRequestStatus = null;
  state.approvalEventId = null;
  state.confirmedAppointment = null;
  els.sessionIdLabel.textContent = state.sessionId;
  els.messages.textContent = '';
  els.holdSummary.classList.add('hidden');
  els.holdSummary.classList.remove('confirmed');
  els.btnConfirmAppt.classList.add('hidden');
  clearError();
  appendMessage(
    'assistant',
    'Hola, soy el asistente de posventa Mazda (prototipo académico). Puedo consultar sucursales, servicios y horarios disponibles reales, apartar un horario temporal y registrar tu solicitud. No emito diagnósticos definitivos.',
    'Sesión iniciada'
  );
}

els.dealerCode.addEventListener('change', () => { void onBranchChanged(); });
els.btnCheckAvail.addEventListener('click', () => { void checkAvailability(); });
els.btnConfirmAppt.addEventListener('click', () => { void confirmApprovedAppointment(); });

els.form.addEventListener('submit', (ev) => {
  ev.preventDefault();
  const text = (els.input.value || '').trim();
  if (!text) {
    showError('Escribe un mensaje antes de enviar.', false);
    return;
  }
  const payload = buildPayload(text);
  els.input.value = '';
  void sendChatPayload(payload, false);
});

els.btnRetry.addEventListener('click', () => {
  if (!state.pendingRetryPayload) return;
  void sendChatPayload(state.pendingRetryPayload, true);
});

els.btnNewSession.addEventListener('click', () => {
  resetSession();
});

els.availDate.value = defaultTomorrowIso();
resetSession();
void loadBranches();
