// Portal de Citas y Asistente Virtual Mazda Posventa.
// Consume sucursales, servicios y disponibilidad pública desde FastAPI
// y ejecuta apartados/citas/chat vía n8n sin exponer secretos en el navegador.

import { RUNTIME_CONFIG } from './runtime-config.js';
import { initDealerMapController } from './dealer-map.js';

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

const MAZDA_MODELS = [
  'Mazda 2 Sedán',
  'Mazda 2 Hatchback',
  'Mazda 3 Sedán',
  'Mazda 3 Hatchback',
  'Mazda CX-3',
  'Mazda CX-30',
  'Mazda CX-5',
  'Mazda CX-50',
  'Mazda CX-70',
  'Mazda CX-9',
  'Mazda CX-90',
  'Mazda MX-5',
  'Mazda 6',
  'Mazda CX-7',
  'Mazda 5',
];

const TIMEZONE_LABELS = {
  'America/Mexico_City': 'Hora del Centro de México',
  'America/Monterrey': 'Hora del Centro (Monterrey)',
  'America/Cancun': 'Hora de Quintana Roo',
  'America/Merida': 'Hora del Centro (Mérida)',
  'America/Mazatlan': 'Hora del Pacífico (Mazatlán)',
  'America/Hermosillo': 'Hora de Sonora',
  'America/Chihuahua': 'Hora del Centro (Chihuahua)',
  'America/Tijuana': 'Hora del Noroeste (Tijuana)',
};

function makeId(prefix) {
  const rnd = Math.random().toString(36).slice(2, 10);
  const ts = Date.now().toString(36);
  return `${prefix}_${ts}_${rnd}`;
}

const state = {
  sessionId: makeId('web_sess'),
  pendingRetryPayload: null,
  isBusy: false,
  isReserving: false,
  isDrawerOpen: false,
  branches: [],
  services: [],
  selectedBranch: null,
  selectedService: null,
  selectedSlot: null,
  activeHold: null,
  holdCountdownTimer: null,
  lastRequestId: null,
  lastRequestNumber: null,
  lastRequestStatus: null,
  approvalEventId: null,
  pendingDraftIdemKey: null,
  pendingHoldTokenBySlot: {},
  pendingConfirmIdemKey: null,
  comboActiveIndex: -1,
  filteredModels: [...MAZDA_MODELS],
};

const els = {
  dealerCode: document.getElementById('dealer-code'),
  btnOpenMap: document.getElementById('btn-open-map'),
  branchAddressHint: document.getElementById('branch-address-hint'),
  serviceCode: document.getElementById('service-code'),
  availDate: document.getElementById('availability-date'),
  btnCheckAvail: document.getElementById('btn-check-availability'),
  availStatus: document.getElementById('availability-status'),
  slotsList: document.getElementById('slots-list'),
  selectedSlotBanner: document.getElementById('selected-slot-banner'),
  bookingFeedback: document.getElementById('booking-feedback'),
  btnReserveSlot: document.getElementById('btn-reserve-slot'),
  holdSummary: document.getElementById('hold-summary'),
  btnConfirmAppt: document.getElementById('btn-confirm-appointment'),
  firstName: document.getElementById('cust-first-name'),
  lastName: document.getElementById('cust-last-name'),
  phone: document.getElementById('cust-phone'),
  vehModel: document.getElementById('veh-model'),
  btnModelToggle: document.getElementById('btn-model-toggle'),
  vehModelListbox: document.getElementById('veh-model-listbox'),
  vehYear: document.getElementById('veh-year'),
  vehKm: document.getElementById('veh-km'),
  privacyAccepted: document.getElementById('privacy-accepted'),
  btnNewSession: document.getElementById('btn-new-session'),
  btnOpenAssistantTop: document.getElementById('btn-open-assistant-top'),
  btnOpenAssistantInline: document.getElementById('btn-open-assistant-inline'),
  assistantLauncherWrap: document.getElementById('assistant-launcher-wrap'),
  assistantCallout: document.getElementById('assistant-callout'),
  btnToggleChat: document.getElementById('btn-toggle-chat'),
  assistantDrawer: document.getElementById('assistant-drawer'),
  btnCloseChat: document.getElementById('btn-close-chat'),
  messages: document.getElementById('chat-messages'),
  status: document.getElementById('chat-status'),
  errorBox: document.getElementById('chat-error'),
  errorText: document.getElementById('chat-error-text'),
  btnRetry: document.getElementById('btn-retry-last'),
  form: document.getElementById('chat-form'),
  input: document.getElementById('chat-input'),
  btnSend: document.getElementById('btn-send'),
  quickChips: Array.from(document.querySelectorAll('.quick-chip')),
};

function formatDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('es-MX', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function formatTimeOnly(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleTimeString('es-MX', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

function cleanServiceName(name) {
  return String(name || '')
    .replace(/\s*\(sint[eé]tico\)\s*/gi, ' ')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

function formatTimezoneLabel(tz) {
  const clean = String(tz || 'America/Mexico_City').trim();
  return TIMEZONE_LABELS[clean] || clean.replace(/_/g, ' ');
}

function todayLocalIso() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function defaultTomorrowIso() {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function populateYearOptions() {
  if (!els.vehYear) return;
  const currentMax = Math.max(new Date().getFullYear() + 1, 2027);
  els.vehYear.textContent = '';
  const placeholderOpt = document.createElement('option');
  placeholderOpt.value = '';
  placeholderOpt.textContent = 'Selecciona el año';
  els.vehYear.appendChild(placeholderOpt);
  for (let y = currentMax; y >= 1995; y -= 1) {
    const opt = document.createElement('option');
    opt.value = String(y);
    opt.textContent = String(y);
    els.vehYear.appendChild(opt);
  }
}

/* Combobox buscable de modelos Mazda */
function closeModelListbox() {
  els.vehModelListbox.classList.add('hidden');
  els.vehModel.setAttribute('aria-expanded', 'false');
  state.comboActiveIndex = -1;
}

function renderModelOptions(filterText = '') {
  const q = String(filterText || '').trim().toLowerCase();
  state.filteredModels = q
    ? MAZDA_MODELS.filter((m) => m.toLowerCase().includes(q))
    : [...MAZDA_MODELS];

  els.vehModelListbox.textContent = '';
  if (state.filteredModels.length === 0) {
    const empty = document.createElement('li');
    empty.className = 'combo-empty';
    empty.textContent = 'Puedes conservar el modelo que escribiste.';
    els.vehModelListbox.appendChild(empty);
    state.comboActiveIndex = -1;
    return;
  }

  state.filteredModels.forEach((modelName, idx) => {
    const li = document.createElement('li');
    li.className = `combo-option${idx === state.comboActiveIndex ? ' active' : ''}`;
    li.setAttribute('role', 'option');
    li.setAttribute('aria-selected', String(idx === state.comboActiveIndex));
    li.textContent = modelName;
    li.addEventListener('mousedown', (ev) => {
      ev.preventDefault();
      selectModelOption(modelName);
    });
    els.vehModelListbox.appendChild(li);
  });
}

function openModelListbox() {
  renderModelOptions(els.vehModel.value);
  els.vehModelListbox.classList.remove('hidden');
  els.vehModel.setAttribute('aria-expanded', 'true');
}

function selectModelOption(modelName) {
  els.vehModel.value = modelName;
  closeModelListbox();
}

/* Control del Drawer del Asistente (colapsado por defecto) */
function openAssistantDrawer(prefillPrompt = '') {
  state.isDrawerOpen = true;
  els.assistantDrawer.classList.remove('hidden');
  els.assistantDrawer.setAttribute('aria-hidden', 'false');
  els.assistantLauncherWrap.classList.add('hidden');
  els.btnToggleChat.setAttribute('aria-expanded', 'true');
  if (prefillPrompt) {
    els.input.value = prefillPrompt;
  }
  els.input.focus();
}

function closeAssistantDrawer() {
  state.isDrawerOpen = false;
  els.assistantDrawer.classList.add('hidden');
  els.assistantDrawer.setAttribute('aria-hidden', 'true');
  els.assistantLauncherWrap.classList.remove('hidden');
  els.btnToggleChat.setAttribute('aria-expanded', 'false');
}

function showBookingFeedback(message) {
  if (!els.bookingFeedback) return;
  els.bookingFeedback.textContent = message;
  els.bookingFeedback.classList.remove('hidden');
}

function clearBookingFeedback() {
  if (!els.bookingFeedback) return;
  els.bookingFeedback.textContent = '';
  els.bookingFeedback.classList.add('hidden');
}

function appendMessage(role, text, metaText = '', isAlert = false) {
  const wrapper = document.createElement('div');
  wrapper.className = `msg ${role === 'user' ? 'msg-user' : 'msg-assistant'}${isAlert ? ' msg-alert' : ''}`;
  wrapper.textContent = text;

  if (metaText) {
    const meta = document.createElement('span');
    meta.className = 'msg-meta';
    meta.textContent = metaText;
    wrapper.appendChild(meta);
  }

  els.messages.appendChild(wrapper);
  els.messages.scrollTop = els.messages.scrollHeight;
}

function setBusy(busy) {
  state.isBusy = busy;
  els.btnSend.disabled = busy;
  els.input.disabled = busy;
  els.status.classList.toggle('hidden', !busy);
}

function showError(message, canRetry) {
  els.errorText.textContent = message;
  els.errorBox.classList.remove('hidden');
  els.btnRetry.classList.toggle('hidden', !canRetry);
}

function clearError() {
  els.errorBox.classList.add('hidden');
  els.errorText.textContent = '';
}

function translateApiError(status, body, fallbackMsg) {
  const errCode = (body && (body.error_code || (body.error && body.error.code))) || '';
  const rawMsg = (body && (body.message_es || body.message || (body.error && body.error.message_es))) || '';
  if (status === 401) return 'No pudimos validar la autorización de esta consulta. Intenta recargar la página.';
  if (status === 403) return 'No tienes permiso para consultar la información solicitada.';
  if (status === 404) return rawMsg || 'No encontramos la sucursal o servicio seleccionado.';
  if (status === 409 || errCode === 'AVAILABILITY_CONFLICT') {
    return rawMsg || 'Este horario acaba de ser tomado o su reserva temporal venció. Por favor elige otro horario.';
  }
  if (status === 422) return rawMsg || 'Verifica que todos los campos obligatorios sean válidos.';
  if (status >= 500) return rawMsg || 'El servicio de citas presenta una demora temporal. Puedes volver a intentarlo en unos segundos.';
  return rawMsg || fallbackMsg;
}

function renderSelectedBranchHint() {
  if (!els.branchAddressHint) return;
  const b = state.selectedBranch;
  if (!b) {
    els.branchAddressHint.classList.add('hidden');
    els.branchAddressHint.textContent = '';
    return;
  }
  const parts = [];
  if (b.name) parts.push(b.name);
  if (b.address) parts.push(b.address);
  if (b.postal_code) parts.push(`C.P. ${b.postal_code}`);
  if (parts.length === 0) {
    els.branchAddressHint.classList.add('hidden');
    return;
  }
  els.branchAddressHint.textContent = parts.join(' · ');
  els.branchAddressHint.classList.remove('hidden');
}

async function loadBranches() {
  try {
    const res = await fetch(`${BRANCHES_ENDPOINT}?limit=100`, { headers: { Accept: 'application/json' } });
    const body = await res.json().catch(() => null);
    if (!res.ok || !Array.isArray(body)) {
      els.dealerCode.textContent = '';
      const opt = document.createElement('option');
      opt.value = 'SYN-064';
      opt.textContent = 'Mazda Querétaro (respaldo)';
      els.dealerCode.appendChild(opt);
      els.availStatus.textContent = translateApiError(res.status, body, 'No fue posible cargar los distribuidores.');
      return;
    }

    state.branches = body;
    els.dealerCode.textContent = '';
    for (const branch of body) {
      const opt = document.createElement('option');
      opt.value = branch.code;
      opt.textContent = `${branch.name || branch.code} — ${branch.city}, ${branch.state}`;
      els.dealerCode.appendChild(opt);
    }
    const defaultBranch = body.find((b) => b.code === 'SYN-064') || body[0];
    if (defaultBranch) {
      els.dealerCode.value = defaultBranch.code;
      state.selectedBranch = defaultBranch;
      renderSelectedBranchHint();
      await loadServicesForBranch(defaultBranch.code);
    }
  } catch {
    els.availStatus.textContent = 'No pudimos conectar con el catálogo de sucursales.';
  }
}

async function loadServicesForBranch(branchCode) {
  els.serviceCode.textContent = '';
  const loadingOpt = document.createElement('option');
  loadingOpt.value = '';
  loadingOpt.textContent = 'Cargando servicios...';
  els.serviceCode.appendChild(loadingOpt);

  try {
    const res = await fetch(`${BRANCHES_ENDPOINT}/${encodeURIComponent(branchCode)}/services`, {
      headers: { Accept: 'application/json' },
    });
    const body = await res.json().catch(() => null);
    if (!res.ok || !Array.isArray(body)) {
      els.serviceCode.textContent = '';
      const errOpt = document.createElement('option');
      errOpt.value = '';
      errOpt.textContent = 'Sin servicios disponibles';
      els.serviceCode.appendChild(errOpt);
      els.availStatus.textContent = translateApiError(res.status, body, 'No fue posible cargar los servicios.');
      return;
    }

    state.services = body;
    els.serviceCode.textContent = '';
    for (const svc of body) {
      const opt = document.createElement('option');
      const svcCode = svc.service_code || svc.code || '';
      const svcName = cleanServiceName(svc.service_name || svc.name || svcCode);
      const durMin = svc.effective_duration_minutes ?? svc.default_duration_minutes ?? svc.duration_minutes;
      opt.value = svcCode;
      const typeLabel = svc.service_category === 'corrective' ? 'Correctivo' : 'Preventivo';
      const durTxt = durMin ? ` · ${durMin} min` : '';
      opt.textContent = `${svcName} (${typeLabel}${durTxt})`;
      els.serviceCode.appendChild(opt);
    }
    state.selectedService = body[0] || null;
  } catch {
    els.availStatus.textContent = 'No fue posible cargar los servicios del distribuidor.';
  }
}

async function loadAvailability() {
  clearError();
  clearBookingFeedback();
  const branchCode = els.dealerCode.value;
  const serviceCode = els.serviceCode.value;
  const minDate = todayLocalIso();
  const dateVal = els.availDate.value || defaultTomorrowIso();
  const tzVal = (state.selectedBranch && state.selectedBranch.timezone) || 'America/Mexico_City';

  if (!branchCode) {
    els.availStatus.textContent = 'Selecciona un distribuidor para consultar disponibilidad.';
    return;
  }

  if (dateVal < minDate) {
    els.availStatus.textContent = 'Por favor selecciona la fecha de hoy o un día futuro.';
    els.slotsList.textContent = '';
    state.selectedSlot = null;
    if (els.selectedSlotBanner) els.selectedSlotBanner.classList.add('hidden');
    return;
  }

  els.availStatus.textContent = 'Consultando horarios disponibles...';
  els.slotsList.textContent = '';
  state.selectedSlot = null;
  if (els.selectedSlotBanner) {
    els.selectedSlotBanner.classList.add('hidden');
  }

  const params = new URLSearchParams({
    date: dateVal,
    timezone: tzVal,
    only_bookable: 'false',
  });
  if (serviceCode) params.set('service_code', serviceCode);

  try {
    const res = await fetch(`${BRANCHES_ENDPOINT}/${encodeURIComponent(branchCode)}/availability?${params.toString()}`, {
      headers: { Accept: 'application/json' },
    });
    const body = await res.json().catch(() => null);
    if (!res.ok || !body) {
      els.availStatus.textContent = translateApiError(res.status, body, 'No fue posible consultar disponibilidad.');
      return;
    }

    if (body.calendar_exception && body.calendar_exception.is_closed) {
      els.availStatus.textContent = `La sucursal permanece cerrada en la fecha elegida (${body.calendar_exception.reason || 'día inhábil'}).`;
      return;
    }

    const bookableSlots = (body.slots || []).filter((s) => Boolean(s.is_bookable ?? s.bookable));
    if (bookableSlots.length === 0) {
      els.availStatus.textContent = 'No encontramos horarios disponibles para esta fecha. Prueba con otro día.';
      return;
    }

    const branchLabel = (state.selectedBranch && state.selectedBranch.name) || branchCode;
    els.availStatus.textContent = `${bookableSlots.length} horario(s) disponible(s) en ${branchLabel}:`;
    for (const slot of bookableSlots) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'slot-btn';
      btn.setAttribute('role', 'radio');
      btn.setAttribute('aria-checked', 'false');

      const startLabel = String(slot.local_starts_at).slice(0, 5);
      const endLabel = String(slot.local_ends_at).slice(0, 5);

      const timeSpan = document.createElement('span');
      timeSpan.className = 'slot-time';
      timeSpan.textContent = `${startLabel} – ${endLabel} hrs`;

      const capSpan = document.createElement('span');
      capSpan.className = 'slot-cap';
      capSpan.textContent = slot.available_capacity === 1 ? 'Disponible (1 lugar)' : `Disponible (${slot.available_capacity} lugares)`;

      btn.appendChild(timeSpan);
      btn.appendChild(capSpan);
      btn.addEventListener('click', () => {
        selectSlotCandidate(slot, btn);
      });
      els.slotsList.appendChild(btn);
    }
  } catch {
    els.availStatus.textContent = 'No pudimos consultar la disponibilidad en este momento. Intenta nuevamente.';
  }
}

function selectSlotCandidate(slot, btnEl) {
  clearBookingFeedback();
  for (const node of els.slotsList.querySelectorAll('.slot-btn')) {
    node.classList.remove('selected');
    node.setAttribute('aria-checked', 'false');
  }
  btnEl.classList.add('selected');
  btnEl.setAttribute('aria-checked', 'true');
  state.selectedSlot = slot;

  const startLabel = String(slot.local_starts_at).slice(0, 5);
  const endLabel = String(slot.local_ends_at).slice(0, 5);
  if (els.selectedSlotBanner) {
    els.selectedSlotBanner.textContent = `Horario elegido: ${slot.local_date} de ${startLabel} a ${endLabel} hrs. Completa tus datos y confirma tu apartado.`;
    els.selectedSlotBanner.classList.remove('hidden');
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

function stopHoldCountdown() {
  if (state.holdCountdownTimer !== null) {
    clearInterval(state.holdCountdownTimer);
    state.holdCountdownTimer = null;
  }
}

function renderFriendlyHoldCard({ slotDate, startTime, expiresAt, requestNumber }) {
  if (!els.holdSummary) return;
  stopHoldCountdown();

  const expTime = formatTimeOnly(expiresAt);
  els.holdSummary.classList.remove('hidden', 'confirmed');
  els.holdSummary.textContent = '';

  const title = document.createElement('span');
  title.className = 'hold-summary-title';
  title.textContent = 'Horario apartado temporalmente por 15 minutos';
  els.holdSummary.appendChild(title);

  const desc = document.createElement('div');
  const slotInfo = slotDate && startTime ? `${slotDate} a las ${startTime} hrs` : 'el horario seleccionado';
  const folioTxt = requestNumber ? ` Folio de seguimiento: ${requestNumber}.` : '';
  desc.textContent =
    `Reservamos ${slotInfo} hasta las ${expTime} mientras un asesor valida tu solicitud.${folioTxt} ` +
    'Tu cita aún no es definitiva hasta recibir confirmación.';
  els.holdSummary.appendChild(desc);

  if (expiresAt) {
    const countdownBadge = document.createElement('span');
    countdownBadge.className = 'hold-countdown';
    els.holdSummary.appendChild(countdownBadge);

    const updateTimer = () => {
      const remainingMs = Date.parse(expiresAt) - Date.now();
      if (Number.isNaN(remainingMs)) {
        countdownBadge.classList.add('hidden');
        stopHoldCountdown();
        return;
      }
      if (remainingMs <= 0) {
        countdownBadge.textContent = 'Apartado vencido — selecciona otro horario';
        stopHoldCountdown();
        return;
      }
      const totalSec = Math.floor(remainingMs / 1000);
      const mins = String(Math.floor(totalSec / 60)).padStart(2, '0');
      const secs = String(totalSec % 60).padStart(2, '0');
      countdownBadge.textContent = `Tiempo restante del apartado: ${mins}:${secs}`;
    };

    updateTimer();
    state.holdCountdownTimer = setInterval(updateTimer, 1000);
  }
}

async function ensureDraftRequest() {
  if (state.lastRequestId) return state.lastRequestId;

  const firstName = (els.firstName.value || '').trim();
  const lastName = (els.lastName.value || '').trim();
  const phone = normalizePhone(els.phone.value);
  const model = (els.vehModel.value || '').trim();
  const yearNum = Number.parseInt(els.vehYear.value, 10);
  const kmNum = Number.parseInt(els.vehKm.value, 10);
  const privacyAccepted = Boolean(els.privacyAccepted.checked);

  const phoneDigits = phone.replace(/\D/g, '');
  const missing = [];
  if (!firstName) missing.push('tu nombre');
  if (!phone || phoneDigits.length < 10 || phoneDigits.length > 15) {
    missing.push('un teléfono válido de 10 dígitos (ej. 5512345678)');
  }
  if (!model) missing.push('el modelo de tu Mazda');
  if (Number.isNaN(yearNum)) missing.push('el año de tu vehículo');
  if (Number.isNaN(kmNum)) missing.push('el rango de kilometraje');
  if (!privacyAccepted) missing.push('aceptar el aviso de privacidad');

  if (missing.length > 0) {
    showBookingFeedback(`Para apartar tu horario, por favor completa: ${missing.join(', ')}.`);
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
      model_year: yearNum,
      odometer_km: kmNum,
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
      showBookingFeedback(translateApiError(res.status, body, 'No fue posible registrar tu solicitud en este momento.'));
      return null;
    }
    state.lastRequestId = body.request_id;
    state.lastRequestNumber = body.request_number || null;
    state.lastRequestStatus = body.status || 'draft';
    return state.lastRequestId;
  } catch {
    showBookingFeedback('No pudimos comunicarnos con el servicio de citas. Revisa tu conexión e inténtalo de nuevo.');
    return null;
  }
}

async function requestHoldForSlot(slot) {
  clearBookingFeedback();
  clearError();

  if (!slot || !slot.slot_id) {
    showBookingFeedback('Primero elige un horario disponible en el Paso 2.');
    return;
  }

  state.isReserving = true;
  els.btnReserveSlot.disabled = true;
  els.btnReserveSlot.textContent = 'Apartando horario...';

  try {
    const reqId = await ensureDraftRequest();
    if (!reqId) return;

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

    const res = await fetch(HOLDS_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const body = await res.json().catch(() => null);
    if (!res.ok || !body || body.ok === false) {
      showBookingFeedback(translateApiError(res.status, body, 'No fue posible apartar el horario seleccionado.'));
      return;
    }

    state.activeHold = body;
    renderFriendlyHoldCard({
      slotDate: slot.local_date,
      startTime: String(slot.local_starts_at).slice(0, 5),
      expiresAt: body.expires_at,
      requestNumber: state.lastRequestNumber,
    });

    appendMessage(
      'assistant',
      `Apartamos temporalmente el horario del ${slot.local_date} a las ${String(slot.local_starts_at).slice(0, 5)} hrs por 15 minutos` +
      `${state.lastRequestNumber ? ` (Folio ${state.lastRequestNumber})` : ''}. ` +
      'Tu solicitud quedó enviada para revisión de un asesor; si necesitas agregar comentarios o preguntar algo adicional, escríbeme aquí.',
    );
    updateConfirmButtonVisibility();
  } catch {
    showBookingFeedback('No pudimos completar el apartado en este momento. Intenta nuevamente.');
  } finally {
    state.isReserving = false;
    els.btnReserveSlot.disabled = false;
    els.btnReserveSlot.textContent = 'Apartar horario por 15 min y solicitar cita';
  }
}

function updateConfirmButtonVisibility() {
  const canConfirm = Boolean(
    state.activeHold &&
    state.activeHold.hold_token &&
    state.lastRequestId &&
    state.lastRequestStatus === 'pending_confirmation',
  );
  els.btnConfirmAppt.classList.toggle('hidden', !canConfirm);
}

async function confirmAppointment() {
  clearError();
  clearBookingFeedback();
  if (!state.activeHold || !state.lastRequestId) {
    showBookingFeedback('Primero aparta un horario disponible.');
    return;
  }

  if (!state.pendingConfirmIdemKey) {
    state.pendingConfirmIdemKey = `conf_${state.sessionId}_${state.activeHold.hold_token}`.slice(0, 128);
  }

  const payload = {
    idempotency_key: state.pendingConfirmIdemKey,
    correlation_id: `corr_${state.sessionId}`.slice(0, 64),
    request_id: state.lastRequestId,
    slot_id: state.activeHold.slot_id,
    hold_token: state.activeHold.hold_token,
    service_id: state.selectedService ? state.selectedService.service_id : null,
    approval_event_id: state.approvalEventId || null,
    channel: 'web',
  };

  try {
    const res = await fetch(APPOINTMENTS_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const body = await res.json().catch(() => null);
    if (!res.ok || !body || body.ok === false || body.appointment_status !== 'confirmed') {
      showBookingFeedback(translateApiError(res.status, body, 'La cita aún espera aprobación del asesor.'));
      return;
    }

    stopHoldCountdown();
    els.holdSummary.classList.remove('hidden');
    els.holdSummary.classList.add('confirmed');
    els.holdSummary.textContent = '';
    const title = document.createElement('span');
    title.className = 'hold-summary-title';
    title.textContent = '¡Cita confirmada!';
    els.holdSummary.appendChild(title);
    const bodyText = document.createElement('div');
    bodyText.textContent = `Código de confirmación: ${body.confirmation_code}. Confirmada el ${formatDateTime(body.confirmed_at)}.`;
    els.holdSummary.appendChild(bodyText);

    els.btnConfirmAppt.classList.add('hidden');
    appendMessage('assistant', `Tu cita ha sido confirmada con éxito. Código: ${body.confirmation_code}.`);
  } catch {
    showBookingFeedback('No pudimos confirmar la cita en este momento. Reintenta en unos segundos.');
  }
}

function buildPayload(messageText, reuseMsgId = null) {
  const msgId = reuseMsgId || makeId('msg');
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
  if (phone && phone.replace(/\D/g, '').length >= 10) customer.phone = phone;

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
    appendMessage('user', payload.message_text);
  }

  let res;
  try {
    res = await fetch(CHAT_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  } catch {
    state.pendingRetryPayload = payload;
    showError('No pudimos conectar con el asistente en este momento. Puedes reintentar sin duplicar tu mensaje.', true);
    setBusy(false);
    return;
  }

  try {
    const body = await res.json().catch(() => null);
    if (!res.ok && (res.status >= 500 || res.status === 404)) {
      state.pendingRetryPayload = payload;
      const errMsg = res.status === 404
        ? 'El asistente en línea no está disponible temporalmente. Puedes reintentar en un momento.'
        : translateApiError(res.status, body, `Ocurrió una demora temporal (código ${res.status}).`);
      showError(errMsg, true);
      return;
    }

    state.pendingRetryPayload = null;
    if (!body) {
      showError('Recibimos una respuesta inesperada del asistente. Intenta nuevamente.', false);
      return;
    }

    if (!res.ok && res.status !== 403) {
      showError(translateApiError(res.status, body, 'No fue posible procesar tu consulta.'), false);
      return;
    }

    const extCtx = (body.extracted_context && typeof body.extracted_context === 'object') ? body.extracted_context : null;
    if (extCtx) {
      if (extCtx.dealer_code && els.dealerCode && els.dealerCode.value !== extCtx.dealer_code && typeof selectBranchByCode === 'function') {
        selectBranchByCode(extCtx.dealer_code);
      }
      if (extCtx.service_code && els.serviceCode) {
        const hasOpt = Array.from(els.serviceCode.options || []).some((o) => o.value === extCtx.service_code);
        if (hasOpt) els.serviceCode.value = extCtx.service_code;
      }
      const c = extCtx.customer || {};
      if (c.first_name && els.firstName && (!els.firstName.value.trim() || els.firstName.value.trim().toLowerCase() === 'cliente')) {
        els.firstName.value = c.first_name;
      }
      if (c.last_name && els.lastName && !els.lastName.value.trim()) els.lastName.value = c.last_name;
      if (c.phone && els.phone && !els.phone.value.trim()) els.phone.value = c.phone;
      if (extCtx.privacy_notice_accepted === true && els.privacyAccepted && !els.privacyAccepted.checked) {
        els.privacyAccepted.checked = true;
      }
      const v = extCtx.vehicle || {};
      if (v.model && els.vehModel && !els.vehModel.value.trim()) els.vehModel.value = v.model;
      if (v.model_year && els.vehYear && !els.vehYear.value) els.vehYear.value = String(v.model_year);
      if (v.odometer_km !== undefined && v.odometer_km !== null && els.vehKm && !els.vehKm.value) {
        const kmNum = Number(v.odometer_km);
        const kmRanges = [10000, 15000, 20000, 30000, 40000, 60000, 80000, 100000, 120000];
        const closestKm = kmRanges.reduce((best, cur) => (Math.abs(cur - kmNum) < Math.abs(best - kmNum) ? cur : best), kmRanges[0]);
        const hasKmOpt = Array.from(els.vehKm.options || []).some((o) => o.value === String(closestKm));
        if (hasKmOpt) els.vehKm.value = String(closestKm);
      }
    }

    const hasExistingHold = Boolean(state.activeHold && state.activeHold.hold_id && state.lastRequestId);
    if (body.request_id && (!hasExistingHold || body.request_id === state.lastRequestId || (body.hold_id && body.hold_token))) {
      state.lastRequestId = body.request_id;
      if (body.request_number) state.lastRequestNumber = body.request_number;
    } else if (body.request_number && (!hasExistingHold || body.request_id === state.lastRequestId)) {
      state.lastRequestNumber = body.request_number;
    }

    if (body.hold_id && body.hold_token) {
      const slotLabel = (extCtx && extCtx.slot_label) ? String(extCtx.slot_label) : '';
      const dateMatch = slotLabel.match(/\b(\d{4}-\d{2}-\d{2})\b/);
      const timeMatch = slotLabel.match(/\b(\d{2}:\d{2})\b/);
      const cardDate = (state.selectedSlot && state.selectedSlot.local_date) || (dateMatch ? dateMatch[1] : null);
      const cardTime = (state.selectedSlot && String(state.selectedSlot.local_starts_at).slice(0, 5)) || (timeMatch ? timeMatch[1] : null);
      state.activeHold = {
        hold_id: body.hold_id,
        hold_token: body.hold_token,
        slot_id: (state.selectedSlot && state.selectedSlot.slot_id) || (extCtx && extCtx.slot_id) || (state.activeHold && state.activeHold.slot_id) || null,
        expires_at: body.expires_at || null,
        request_id: state.lastRequestId || body.request_id || null,
      };
      renderFriendlyHoldCard({
        slotDate: cardDate,
        startTime: cardTime,
        expiresAt: body.expires_at,
        requestNumber: state.lastRequestNumber || body.request_number || null,
      });
    }

    if (body.decision_event_id || body.approval_event_id) {
      state.approvalEventId = body.decision_event_id || body.approval_event_id;
    }
    state.lastRequestStatus = body.internal_status || body.status || body.outcome || null;
    updateConfirmButtonVisibility();

    const rawReply = body.message_es || (body.error && body.error.message_es) || 'Consulta procesada.';
    const cleanReply = String(rawReply).replace(/hold_web_sess_[a-zA-Z0-9_]+/g, 'tu apartado temporal');
    const metaParts = [];
    if (body.request_number) metaParts.push(`Folio: ${body.request_number}`);
    if (body.safety_alert || res.status === 403) metaParts.push('Atención prioritaria');

    appendMessage('assistant', cleanReply, metaParts.join(' · '), Boolean(body.safety_alert || res.status === 403));
  } catch {
    showError('Ocurrió un problema al mostrar la respuesta del asistente. Puedes enviar otra consulta.', false);
  } finally {
    setBusy(false);
  }
}

function resetSession() {
  stopHoldCountdown();
  state.sessionId = makeId('web_sess');
  state.pendingRetryPayload = null;
  state.selectedSlot = null;
  state.activeHold = null;
  state.lastRequestId = null;
  state.lastRequestNumber = null;
  state.lastRequestStatus = null;
  state.approvalEventId = null;
  state.pendingDraftIdemKey = null;
  state.pendingHoldTokenBySlot = {};
  state.pendingConfirmIdemKey = null;
  clearError();
  clearBookingFeedback();
  els.holdSummary.classList.add('hidden');
  els.holdSummary.classList.remove('confirmed');
  if (els.selectedSlotBanner) {
    els.selectedSlotBanner.classList.add('hidden');
    els.selectedSlotBanner.textContent = '';
  }
  for (const node of els.slotsList.querySelectorAll('.slot-btn')) {
    node.classList.remove('selected');
    node.setAttribute('aria-checked', 'false');
  }
  updateConfirmButtonVisibility();
  els.messages.textContent = '';
  appendMessage(
    'assistant',
    'Hola, soy el Asistente Virtual Mazda. Puedo ayudarte a ubicar distribuidores por estado o código postal, orientarte sobre el mantenimiento de tu Mazda o resolver dudas sobre síntomas antes de agendar.',
  );
}

/* Eventos */
async function selectBranchByCode(code) {
  els.dealerCode.value = code;
  state.selectedBranch = state.branches.find((b) => b.code === code) || null;
  renderSelectedBranchHint();
  await loadServicesForBranch(code);
  await loadAvailability();
}

const dealerMapController = initDealerMapController({
  branchesProvider: () => state.branches,
  selectedCodeProvider: () => els.dealerCode.value,
  onSelectBranch: (branch) => {
    if (branch && branch.code) {
      void selectBranchByCode(branch.code);
    }
  },
});

if (els.btnOpenMap) {
  els.btnOpenMap.addEventListener('click', () => {
    dealerMapController.open();
  });
}

els.dealerCode.addEventListener('change', async () => {
  await selectBranchByCode(els.dealerCode.value);
});

els.serviceCode.addEventListener('change', () => {
  const code = els.serviceCode.value;
  state.selectedService = state.services.find((s) => (s.service_code || s.code) === code) || null;
});

els.btnCheckAvail.addEventListener('click', () => {
  void loadAvailability();
});

els.btnReserveSlot.addEventListener('click', () => {
  void requestHoldForSlot(state.selectedSlot);
});

els.btnConfirmAppt.addEventListener('click', () => {
  void confirmAppointment();
});

/* Eventos Combobox Modelos Mazda */
els.vehModel.addEventListener('focus', openModelListbox);
els.vehModel.addEventListener('input', () => {
  state.comboActiveIndex = -1;
  openModelListbox();
});
els.vehModel.addEventListener('keydown', (ev) => {
  const isOpen = !els.vehModelListbox.classList.contains('hidden');
  if (ev.key === 'ArrowDown') {
    ev.preventDefault();
    if (!isOpen) openModelListbox();
    if (state.filteredModels.length > 0) {
      state.comboActiveIndex = (state.comboActiveIndex + 1) % state.filteredModels.length;
      renderModelOptions(els.vehModel.value);
    }
  } else if (ev.key === 'ArrowUp') {
    ev.preventDefault();
    if (isOpen && state.filteredModels.length > 0) {
      state.comboActiveIndex = state.comboActiveIndex <= 0
        ? state.filteredModels.length - 1
        : state.comboActiveIndex - 1;
      renderModelOptions(els.vehModel.value);
    }
  } else if (ev.key === 'Enter' && isOpen && state.comboActiveIndex >= 0) {
    ev.preventDefault();
    selectModelOption(state.filteredModels[state.comboActiveIndex]);
  } else if (ev.key === 'Escape') {
    closeModelListbox();
  }
});
els.vehModel.addEventListener('blur', () => {
  setTimeout(closeModelListbox, 120);
});
els.btnModelToggle.addEventListener('click', () => {
  if (els.vehModelListbox.classList.contains('hidden')) {
    els.vehModel.focus();
    openModelListbox();
  } else {
    closeModelListbox();
  }
});

/* Eventos Drawer Asistente */
els.btnToggleChat.addEventListener('click', () => openAssistantDrawer());
els.assistantCallout.addEventListener('click', () => openAssistantDrawer());
els.btnOpenAssistantTop.addEventListener('click', () => openAssistantDrawer());
els.btnOpenAssistantInline.addEventListener('click', () => openAssistantDrawer());
els.btnCloseChat.addEventListener('click', closeAssistantDrawer);

for (const chip of els.quickChips) {
  chip.addEventListener('click', () => {
    const prompt = chip.dataset.prompt || '';
    if (!prompt || state.isBusy) return;
    openAssistantDrawer();
    const payload = buildPayload(prompt);
    void sendChatPayload(payload, false);
  });
}

els.form.addEventListener('submit', (ev) => {
  ev.preventDefault();
  if (state.isBusy) return;
  const text = (els.input.value || '').trim();
  if (!text) return;
  els.input.value = '';
  const payload = buildPayload(text);
  void sendChatPayload(payload, false);
});

els.input.addEventListener('keydown', (ev) => {
  if (ev.key === 'Enter' && !ev.shiftKey) {
    ev.preventDefault();
    els.form.requestSubmit();
  }
});

els.btnRetry.addEventListener('click', () => {
  if (!state.pendingRetryPayload || state.isBusy) return;
  void sendChatPayload(state.pendingRetryPayload, true);
});

els.btnNewSession.addEventListener('click', resetSession);

els.availDate.min = todayLocalIso();
els.availDate.value = defaultTomorrowIso();
populateYearOptions();
resetSession();
void loadBranches();
