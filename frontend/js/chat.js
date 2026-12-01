// Portal de Citas y Asistente Virtual Mazda Posventa.
// Consume sucursales, servicios y disponibilidad pública desde FastAPI
// y ejecuta apartados/citas/chat vía n8n sin exponer secretos en el navegador.

import { RUNTIME_CONFIG } from './runtime-config.js';
import { initDealerMapController, resolveStateFromPostalCode } from './dealer-map.js';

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
const CHECK_VIN_ENDPOINT = `${API_BASE}/api/v1/requests/check-vin`;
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
  'Mazda CX-90',
  'Mazda MX-5',
  'Mazda BT-50',
  'Mazda CX-9',
  'Mazda 6',
  'Mazda CX-7',
  'Mazda 5',
];

const MAINTENANCE_LEVELS = [
  { level: 'S1', km: 10000, months: 12, code: 'SRV-PREV-10K', price: 3050, synPrice: 3350, duration: 60, summary: 'Cambio de aceite y filtro, limpieza de filtro de aire, revisión de frenos y rotación de llantas.' },
  { level: 'S2', km: 20000, months: 24, code: 'SRV-PREV-20K', price: 4950, synPrice: 5350, duration: 90, summary: 'Todo S1 + reemplazo de filtro de aire y cabina; revisión de suspensión, combustible y bujías.' },
  { level: 'S3', km: 30000, months: 36, code: 'SRV-PREV-30K', price: 3050, synPrice: 3350, duration: 60, summary: 'Cambio de aceite y filtro, limpieza de filtro de aire, revisión de frenos y rotación de llantas.' },
  { level: 'S4', km: 40000, months: 48, code: 'SRV-PREV-40K', price: 5650, synPrice: 6100, duration: 120, summary: 'Todo S2 + cambio de líquido de frenos; revisión de enfriamiento, emisiones, bandas y dirección.' },
  { level: 'S5', km: 50000, months: 60, code: 'SRV-PREV-50K', price: 3050, synPrice: 3350, duration: 60, summary: 'Cambio de aceite y filtro, limpieza de filtro de aire, revisión de frenos y rotación de llantas.' },
  { level: 'S6', km: 60000, months: 72, code: 'SRV-PREV-60K', price: 4950, synPrice: 5350, duration: 90, summary: 'Todo S1 + reemplazo de filtro de aire y cabina; revisión integral de suspensión y bujías.' },
  { level: 'S7', km: 70000, months: 84, code: 'SRV-PREV-70K', price: 3050, synPrice: 3350, duration: 60, summary: 'Cambio de aceite y filtro, limpieza de filtro de aire, revisión de frenos y rotación de llantas.' },
  { level: 'S8', km: 80000, months: 96, code: 'SRV-PREV-80K', price: 5650, synPrice: 6100, duration: 120, summary: 'Todo S2 + cambio de líquido de frenos; revisión de enfriamiento, emisiones, bandas y dirección.' },
  { level: 'S9', km: 90000, months: 108, code: 'SRV-PREV-90K', price: 3050, synPrice: 3350, duration: 60, summary: 'Cambio de aceite y filtro, limpieza de filtro de aire, revisión de frenos y rotación de llantas.' },
  { level: 'S10', km: 100000, months: 120, code: 'SRV-PREV-100K', price: 4950, synPrice: 5350, duration: 90, summary: 'Todo S1 + reemplazo de filtro de aire y cabina; revisión de suspensión, combustible y bujías.' },
  { level: 'S11', km: 110000, months: 132, code: 'SRV-PREV-110K', price: 3050, synPrice: 3350, duration: 60, summary: 'Cambio de aceite y filtro, limpieza de filtro de aire, revisión de frenos y rotación de llantas.' },
  { level: 'S12', km: 120000, months: 144, code: 'SRV-PREV-120K', price: 5650, synPrice: 6100, duration: 120, summary: 'Todo S2 + cambio de líquido de frenos; revisión integral de enfriamiento, bandas y varillaje.' },
];

const SERVICE_PRICE_FALLBACK = {
  'SRV-PREV-EXPRESS': { price: 3050, modality: 'express', note: 'Servicio Express Mazda (45 min, con lavado de cortesía). El monto varía según el nivel S1–S12.' },
  'SRV-PREV-ACEITE': { price: 2150, modality: 'standard', note: 'Cambio de aceite y filtro a solicitud; referencia según motorización.' },
  'SRV-PREV-TOGO': { price: 3350, modality: 'standard', note: 'Incluye logística Mazda To Go dentro de 10 km del distribuidor.' },
  'SRV-CORR-ALIN': { price: 1450, modality: 'general', note: 'Precio orientativo; no incluye reemplazo de refacciones de suspensión.' },
  'SRV-CORR-FRENOS': { price: 2890, modality: 'general', note: 'Precio base orientativo sujeto a revisión presencial de balatas y discos.' },
  'SRV-CORR-DIAG': { price: 1250, modality: 'general', note: 'Valoración inicial con escáner; cualquier reparación requiere autorización previa.' },
  'SRV-CORR-AC': { price: 1190, modality: 'general', note: 'Limpieza e higiene de ductos; recarga de gas o filtro se cotizan aparte.' },
  'SRV-CORR-OTRO': { price: null, modality: 'general', note: 'Cotización sujeta a revisión presencial en taller con base en el problema descrito para el asesor.' },
};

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
  selectedCategory: 'preventive',
  selectedService: null,
  suggestedServiceCode: null,
  selectedSlot: null,
  activeHold: null,
  holdCountdownTimer: null,
  lastRequestId: null,
  lastRequestNumber: null,
  lastRequestStatus: null,
  lastDraftFingerprint: null,
  approvalEventId: null,
  pendingDraftIdemKey: null,
  pendingHoldTokenBySlot: {},
  pendingConfirmIdemKey: null,
  vinHasActiveBooking: false,
  vinActiveBookingFolio: '',
  lastCheckedVin: '',
  customerCpDigits: '',
  comboActiveIndex: -1,
  filteredModels: [...MAZDA_MODELS],
};

const els = {
  customerCp: document.getElementById('customer-cp'),
  btnClearCp: document.getElementById('btn-clear-cp'),
  cpFilterHint: document.getElementById('cp-filter-hint'),
  dealerState: document.getElementById('dealer-state'),
  dealerCode: document.getElementById('dealer-code'),
  btnOpenMap: document.getElementById('btn-open-map'),
  branchAddressHint: document.getElementById('branch-address-hint'),
  categoryRadios: Array.from(document.querySelectorAll('input[name="service-category"]')),
  serviceCode: document.getElementById('service-code'),
  otherProblemWrap: document.getElementById('other-problem-wrap'),
  customProblemDesc: document.getElementById('custom-problem-desc'),
  otherProblemHint: document.getElementById('other-problem-hint'),
  serviceSuggestedBadge: document.getElementById('service-suggested-badge'),
  serviceEstimateCard: document.getElementById('service-estimate-card'),
  estimateModalityBadge: document.getElementById('estimate-modality-badge'),
  estimateServiceTitle: document.getElementById('estimate-service-title'),
  estimatePriceValue: document.getElementById('estimate-price-value'),
  estimateServiceDesc: document.getElementById('estimate-service-desc'),
  estimatePriceDisclaimer: document.getElementById('estimate-price-disclaimer'),
  kmSuggestionBanner: document.getElementById('km-suggestion-banner'),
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
  email: document.getElementById('cust-email'),
  emailFieldHint: document.getElementById('email-field-hint'),
  phone: document.getElementById('cust-phone'),
  phoneFieldHint: document.getElementById('phone-field-hint'),
  vehModel: document.getElementById('veh-model'),
  btnModelToggle: document.getElementById('btn-model-toggle'),
  vehModelListbox: document.getElementById('veh-model-listbox'),
  vehVin: document.getElementById('veh-vin'),
  vinStatusHint: document.getElementById('vin-status-hint'),
  btnVinReschedule: document.getElementById('btn-vin-reschedule'),
  vehPlate: document.getElementById('veh-plate'),
  vehYear: document.getElementById('veh-year'),
  vehKm: document.getElementById('veh-km'),
  privacyAccepted: document.getElementById('privacy-accepted'),
  stepChips: Array.from(document.querySelectorAll('.hero-steps .step-chip')),
  stepBadges: {
    1: document.getElementById('step-badge-1'),
    2: document.getElementById('step-badge-2'),
    3: document.getElementById('step-badge-3'),
  },
  stepSections: {
    1: document.getElementById('step-section-1'),
    2: document.getElementById('step-section-2'),
    3: document.getElementById('step-section-3'),
  },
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

function compactDealerDisplayName(rawName, fallbackCode = '') {
  const txt = String(rawName || fallbackCode || '').trim();
  const synMatch = txt.match(/Concesionaria\s+ficticia\s+(\d+)/i);
  if (synMatch) {
    return `Concesionaria ${synMatch[1]} (Demo)`;
  }
  return txt.replace(/\s*—\s*NO\s+REAL\s*/gi, ' (Demo)').trim();
}

function formatBranchOptionLabel(branch, isClosestToCp = false) {
  const city = String(branch.city || '').trim();
  const compact = compactDealerDisplayName(branch.name, branch.code);
  const cpPart = branch.postal_code ? ` · C.P. ${branch.postal_code}` : '';
  const closestTag = isClosestToCp ? ' ★ Cercana a tu C.P.' : '';
  return city ? `${city} · ${compact}${cpPart}${closestTag}` : `${compact}${cpPart}${closestTag}`;
}

const DEFAULT_CP_HINT_TEXT =
  'No necesitas conocer el C.P. de la agencia: ingresa el tuyo para seleccionar tu estado y ordenar las concesionarias más cercanas.';

function validateEmailOrPhoneField(kind, forceShow = false) {
  if (kind === 'email' && els.email) {
    const val = els.email.value.trim();
    const ok = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(val);
    if (!val && !forceShow) {
      els.email.classList.remove('is-invalid');
      if (els.emailFieldHint) {
        els.emailFieldHint.textContent = '';
        els.emailFieldHint.classList.add('hidden');
      }
      return false;
    }
    els.email.classList.toggle('is-invalid', !ok);
    if (els.emailFieldHint) {
      els.emailFieldHint.textContent = ok ? '' : '⚠ Ingresa un correo electrónico válido (ej. nombre@dominio.com).';
      els.emailFieldHint.classList.toggle('hidden', ok);
    }
    return ok;
  }

  if (kind === 'phone' && els.phone) {
    const norm = normalizePhone(els.phone.value);
    const digits = norm.replace(/\D/g, '');
    const ok = Boolean(norm && digits.length >= 10 && digits.length <= 15);
    if (!els.phone.value.trim() && !forceShow) {
      els.phone.classList.remove('is-invalid');
      if (els.phoneFieldHint) {
        els.phoneFieldHint.textContent = '';
        els.phoneFieldHint.classList.add('hidden');
      }
      return false;
    }
    els.phone.classList.toggle('is-invalid', !ok);
    if (els.phoneFieldHint) {
      els.phoneFieldHint.textContent = ok ? '' : '⚠ Ingresa un teléfono válido de 10 dígitos (ej. 5512345678).';
      els.phoneFieldHint.classList.toggle('hidden', ok);
    }
    return ok;
  }
  return true;
}

function updateHeroStepProgress() {
  const emailOk = els.email && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(els.email.value.trim());
  const phoneDigits = els.phone ? normalizePhone(els.phone.value).replace(/\D/g, '') : '';
  const phoneOk = phoneDigits.length >= 10 && phoneDigits.length <= 15;
  const vinVal = els.vehVin ? els.vehVin.value.trim().toUpperCase() : '';
  const vinOk = /^[A-Z0-9]{17}$/.test(vinVal) && !state.vinHasActiveBooking;

  const step1Done = Boolean(
    els.firstName && els.firstName.value.trim() &&
    els.lastName && els.lastName.value.trim() &&
    emailOk &&
    phoneOk &&
    els.vehModel && els.vehModel.value.trim() &&
    vinOk &&
    els.vehYear && els.vehYear.value &&
    els.vehKm && els.vehKm.value,
  );

  const isOther = els.serviceCode && els.serviceCode.value === 'SRV-CORR-OTRO';
  const otherOk = !isOther || (els.customProblemDesc && els.customProblemDesc.value.trim().length >= 5);
  const step2Done = Boolean(
    els.dealerCode && els.dealerCode.value &&
    els.serviceCode && els.serviceCode.value &&
    otherOk,
  );

  const step3Done = Boolean(state.activeHold);
  const currentStep = !step1Done ? 1 : (!step2Done ? 2 : 3);
  const doneMap = { 1: step1Done, 2: step2Done, 3: step3Done };

  for (const chip of els.stepChips) {
    const n = Number(chip.dataset.step);
    const isDone = Boolean(doneMap[n]);
    const isCurrent = !isDone && n === currentStep;
    chip.classList.toggle('is-complete', isDone);
    chip.classList.toggle('is-current', isCurrent);
    const numEl = chip.querySelector('.step-num');
    if (numEl) {
      numEl.textContent = isDone ? '✓' : String(n);
    }
  }

  for (const [stepKey, badgeEl] of Object.entries(els.stepBadges)) {
    if (!badgeEl) continue;
    const n = Number(stepKey);
    const isDone = Boolean(doneMap[n]);
    badgeEl.classList.toggle('is-complete', isDone);
    badgeEl.textContent = isDone ? `Paso ${n} ✓` : `Paso ${n}`;
  }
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
  updateHeroStepProgress();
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

function unwrapEmbeddedError(status, body) {
  let effBody = body && typeof body === 'object' ? body : {};
  let rawMsg = String(effBody.message_es || effBody.message || (effBody.error && effBody.error.message_es) || '');
  if (rawMsg && (rawMsg.includes('{') || /^\d{3}\s*-/.test(rawMsg))) {
    const subMatch = rawMsg.match(/^(?:\d{3}\s*-\s*)?(.+)$/s);
    if (subMatch) {
      const candidate = subMatch[1].trim();
      try {
        const p1 = JSON.parse(candidate);
        const parsed = typeof p1 === 'string' ? JSON.parse(p1) : p1;
        if (parsed && typeof parsed === 'object') {
          effBody = { ...effBody, ...parsed };
          rawMsg = String(parsed.message_es || parsed.message || '');
        }
      } catch {
        const braceIdx = candidate.indexOf('{');
        if (braceIdx >= 0) {
          try {
            const parsed = JSON.parse(candidate.slice(braceIdx));
            if (parsed && typeof parsed === 'object') {
              effBody = { ...effBody, ...parsed };
              rawMsg = String(parsed.message_es || parsed.message || '');
            }
          } catch {
            // conservar rawMsg limpio abajo
          }
        }
      }
    }
  }
  const errCode = String(effBody.error_code || (effBody.error && effBody.error.code) || '');
  return { errCode, rawMsg };
}

function translateApiError(status, body, fallbackMsg) {
  const { errCode, rawMsg } = unwrapEmbeddedError(status, body);
  if (status === 401) return 'No pudimos validar la autorización de esta consulta. Intenta recargar la página.';
  if (status === 403) return 'No tienes permiso para consultar la información solicitada.';
  if (status === 404) return rawMsg || 'No encontramos la sucursal o servicio seleccionado.';
  if (status === 409 || errCode === 'AVAILABILITY_CONFLICT' || errCode === 'VIN_ACTIVE_BOOKING') {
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

function formatMxn(amount) {
  if (amount === null || amount === undefined || Number.isNaN(Number(amount))) return 'Por confirmar';
  return new Intl.NumberFormat('es-MX', {
    style: 'currency',
    currency: 'MXN',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(amount));
}

function getMaintenanceLevelForKm(kmValue) {
  const km = Number(kmValue);
  if (!km || Number.isNaN(km) || km <= 0) return null;
  // Tolerancia ±1,000 km sobre tramos de 10,000 km (S1..S12)
  const clamped = Math.min(120000, Math.max(10000, Math.round(km / 10000) * 10000));
  return MAINTENANCE_LEVELS.find((lvl) => lvl.km === clamped) || MAINTENANCE_LEVELS[0];
}

function updateKmSuggestionUI() {
  if (!els.kmSuggestionBanner) return;
  const kmVal = Number.parseInt(els.vehKm ? els.vehKm.value : '', 10);
  const lvl = getMaintenanceLevelForKm(kmVal);
  if (!lvl) {
    state.suggestedServiceCode = null;
    els.kmSuggestionBanner.classList.add('hidden');
    els.kmSuggestionBanner.textContent = '';
    if (els.serviceSuggestedBadge) els.serviceSuggestedBadge.classList.add('hidden');
    return;
  }

  state.suggestedServiceCode = lvl.code;
  els.kmSuggestionBanner.textContent =
    `Sugerencia Mazda (${lvl.level} · ${lvl.km.toLocaleString('es-MX')} km / ${lvl.months} meses): ` +
    `tarifa referencial desde ${formatMxn(lvl.price)} (aceite sintético aprox. ${formatMxn(lvl.synPrice)}). ${lvl.summary}`;
  els.kmSuggestionBanner.classList.remove('hidden');

  if (state.selectedCategory === 'preventive' && state.services.length > 0) {
    applySuggestedServiceSelection();
  }
}

function renderServiceEstimateCard(svc) {
  if (!els.serviceEstimateCard) return;
  if (!svc) {
    els.serviceEstimateCard.classList.add('hidden');
    return;
  }

  const svcCode = svc.service_code || svc.code || '';
  const lvlMeta = MAINTENANCE_LEVELS.find((l) => l.code === svcCode);
  const fbMeta = SERVICE_PRICE_FALLBACK[svcCode];
  const durMin = svc.effective_duration_minutes ?? svc.default_duration_minutes ?? (lvlMeta && lvlMeta.duration) ?? 60;
  const estPrice = svc.estimated_price_mxn ?? (lvlMeta && lvlMeta.price) ?? (fbMeta && fbMeta.price) ?? null;
  const modality = svc.service_modality || (fbMeta && fbMeta.modality) || (svc.service_category === 'corrective' ? 'general' : 'standard');

  let modLabel = `Preventivo · ${durMin} min`;
  if (modality === 'express') modLabel = `Express · ${durMin} min`;
  else if (modality === 'general' || svc.service_category === 'corrective') modLabel = `General / Correctivo · ${durMin} min`;

  els.estimateModalityBadge.textContent = modLabel;
  els.estimateServiceTitle.textContent = cleanServiceName(svc.service_name || svc.name || svcCode);
  els.estimatePriceValue.textContent = formatMxn(estPrice);
  els.estimateServiceDesc.textContent = svc.description || (lvlMeta && lvlMeta.summary) || 'Revisión y atención conforme a pauta técnica Mazda.';
  const rawNote = svc.price_notes || (fbMeta && fbMeta.note) || 'Precio informativo de referencia (MXN).';
  const hasWarrantyDisclaimer = /piezas de desgaste|iva/i.test(rawNote);
  els.estimatePriceDisclaimer.textContent = hasWarrantyDisclaimer
    ? (rawNote.includes('distribuidor') ? rawNote : `${rawNote} El costo definitivo se confirma en distribuidor.`)
    : `${rawNote} No incluye piezas de desgaste ni variación de IVA fronterizo; el monto final se confirma en distribuidor.`;
  els.serviceEstimateCard.classList.remove('hidden');
}

function isCurrentServicePreventive() {
  if (state.selectedService && state.selectedService.service_category) {
    return state.selectedService.service_category !== 'corrective';
  }
  return state.selectedCategory !== 'corrective';
}

function updateReserveButtonLabel() {
  if (!els.btnReserveSlot || state.isReserving) return;
  els.btnReserveSlot.textContent = isCurrentServicePreventive()
    ? 'Reservar espacio (1 hora para confirmar por correo)'
    : 'Apartar horario y enviar a revisión de asesor';
}

function updateCategoryRadioUI() {
  for (const radio of els.categoryRadios) {
    const card = radio.closest('.category-radio-card');
    if (radio.checked) {
      state.selectedCategory = radio.value;
      if (card) card.classList.add('active');
    } else if (card) {
      card.classList.remove('active');
    }
  }
  updateReserveButtonLabel();
}

function findBestPreventiveMatch(preventiveServices, targetCode) {
  if (!targetCode || preventiveServices.length === 0) return null;
  const exact = preventiveServices.find((s) => (s.service_code || s.code) === targetCode);
  if (exact) return exact;
  const targetLvl = MAINTENANCE_LEVELS.find((l) => l.code === targetCode);
  if (!targetLvl) return null;
  // Si el distribuidor aún no tiene todos los S1..S12 en BD, busca por paridad de nivel (mayor/intermedio/básico)
  const desiredNum = Number.parseInt(targetLvl.level.slice(1), 10);
  const fallbackOrder = desiredNum % 4 === 0
    ? ['SRV-PREV-40K', 'SRV-PREV-20K', 'SRV-PREV-10K']
    : desiredNum % 2 === 0
      ? ['SRV-PREV-20K', 'SRV-PREV-40K', 'SRV-PREV-10K']
      : ['SRV-PREV-10K', 'SRV-PREV-20K', 'SRV-PREV-40K'];
  for (const code of fallbackOrder) {
    const found = preventiveServices.find((s) => (s.service_code || s.code) === code);
    if (found) return found;
  }
  return null;
}

function applySuggestedServiceSelection() {
  if (state.selectedCategory !== 'preventive' || !state.suggestedServiceCode) {
    if (els.serviceSuggestedBadge) els.serviceSuggestedBadge.classList.add('hidden');
    return;
  }
  const preventiveList = state.services.filter((s) => s.service_category === 'preventive');
  const match = findBestPreventiveMatch(preventiveList, state.suggestedServiceCode);
  if (match) {
    const matchCode = match.service_code || match.code;
    els.serviceCode.value = matchCode;
    state.selectedService = match;
    if (els.serviceSuggestedBadge) els.serviceSuggestedBadge.classList.remove('hidden');
    renderServiceEstimateCard(match);
  }
}

function updateOtherProblemVisibility() {
  if (!els.otherProblemWrap) return;
  const isOther = state.selectedCategory === 'corrective' && els.serviceCode && els.serviceCode.value === 'SRV-CORR-OTRO';
  els.otherProblemWrap.classList.toggle('hidden', !isOther);
}

function renderServiceOptionsForCategory(preferredServiceCode = null) {
  let filtered = state.services.filter((s) => s.service_category === state.selectedCategory);
  if (state.selectedCategory === 'corrective' && filtered.length > 0) {
    if (!filtered.some((s) => (s.service_code || s.code) === 'SRV-CORR-OTRO')) {
      filtered = [
        ...filtered,
        {
          service_code: 'SRV-CORR-OTRO',
          service_name: 'Otro (especificar falla o síntoma)',
          service_category: 'corrective',
          service_modality: 'general',
          description: 'Revisión personalizada de otro síntoma, ruido, testigo o requerimiento mecánico/eléctrico descrito por el cliente.',
          effective_duration_minutes: 60,
          estimated_price_mxn: null,
          price_notes: 'Cotización sujeta a revisión presencial en taller con base en el problema descrito para el asesor.',
        },
      ];
    }
    filtered = [...filtered].sort((a, b) => {
      const ca = a.service_code || a.code || '';
      const cb = b.service_code || b.code || '';
      if (ca === 'SRV-CORR-OTRO' && cb !== 'SRV-CORR-OTRO') return 1;
      if (cb === 'SRV-CORR-OTRO' && ca !== 'SRV-CORR-OTRO') return -1;
      return 0;
    });
  }
  els.serviceCode.textContent = '';

  const placeholderOpt = document.createElement('option');
  placeholderOpt.value = '';
  placeholderOpt.textContent = 'Seleccione el servicio';
  els.serviceCode.appendChild(placeholderOpt);

  if (filtered.length === 0) {
    state.selectedService = null;
    if (els.serviceSuggestedBadge) els.serviceSuggestedBadge.classList.add('hidden');
    renderServiceEstimateCard(null);
    updateOtherProblemVisibility();
    return;
  }

  for (const svc of filtered) {
    const opt = document.createElement('option');
    const svcCode = svc.service_code || svc.code || '';
    const svcName = cleanServiceName(svc.service_name || svc.name || svcCode);
    const durMin = svc.effective_duration_minutes ?? svc.default_duration_minutes ?? svc.duration_minutes;
    const lvlMeta = MAINTENANCE_LEVELS.find((l) => l.code === svcCode);
    const fbMeta = SERVICE_PRICE_FALLBACK[svcCode];
    const price = svc.estimated_price_mxn ?? (lvlMeta && lvlMeta.price) ?? (fbMeta && fbMeta.price);
    opt.value = svcCode;
    const durTxt = durMin ? `${durMin} min` : '';
    const priceTxt = price ? ` · ~${formatMxn(price)}` : (svcCode === 'SRV-CORR-OTRO' ? ' · Cotización en taller' : '');
    opt.textContent = durTxt ? `${svcName} (${durTxt}${priceTxt})` : `${svcName}${priceTxt ? ` (${priceTxt.slice(3)})` : ''}`;
    els.serviceCode.appendChild(opt);
  }

  let selected = null;
  if (preferredServiceCode) {
    selected = filtered.find((s) => (s.service_code || s.code) === preferredServiceCode) || null;
  }
  if (!selected && state.selectedCategory === 'preventive' && state.suggestedServiceCode) {
    selected = findBestPreventiveMatch(filtered, state.suggestedServiceCode);
  }

  if (!selected) {
    els.serviceCode.value = '';
    state.selectedService = null;
    if (els.serviceSuggestedBadge) els.serviceSuggestedBadge.classList.add('hidden');
    renderServiceEstimateCard(null);
    updateOtherProblemVisibility();
    return;
  }

  els.serviceCode.value = selected.service_code || selected.code;
  state.selectedService = selected;
  const isSuggested = Boolean(
    state.selectedCategory === 'preventive' &&
    state.suggestedServiceCode &&
    (selected.service_code || selected.code) === (findBestPreventiveMatch(filtered, state.suggestedServiceCode)?.service_code),
  );
  if (els.serviceSuggestedBadge) els.serviceSuggestedBadge.classList.toggle('hidden', !isSuggested);
  renderServiceEstimateCard(selected);
  updateOtherProblemVisibility();
}

function populateStatesSelector(branches) {
  if (!els.dealerState) return;
  const states = Array.from(new Set(branches.map((b) => b.state).filter(Boolean))).sort((a, b) =>
    a.localeCompare(b, 'es'),
  );
  els.dealerState.textContent = '';
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = 'Seleccione el estado';
  els.dealerState.appendChild(placeholder);
  for (const stName of states) {
    const count = branches.filter((b) => b.state === stName).length;
    const opt = document.createElement('option');
    opt.value = stName;
    opt.textContent = `${stName} (${count})`;
    els.dealerState.appendChild(opt);
  }
  els.dealerState.value = '';
}

function resetServiceSelectorPlaceholder() {
  state.services = [];
  state.selectedService = null;
  els.serviceCode.textContent = '';
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = 'Seleccione el servicio';
  els.serviceCode.appendChild(placeholder);
  els.serviceCode.value = '';
  if (els.serviceSuggestedBadge) els.serviceSuggestedBadge.classList.add('hidden');
  renderServiceEstimateCard(null);
  updateOtherProblemVisibility();
}

function populateDealersForState(stateName, preferredCode = null, customerCp = '') {
  els.dealerCode.textContent = '';
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = 'Seleccione el distribuidor';
  els.dealerCode.appendChild(placeholder);

  if (!stateName && !preferredCode) {
    els.dealerCode.value = '';
    state.selectedBranch = null;
    renderSelectedBranchHint();
    resetServiceSelectorPlaceholder();
    updateHeroStepProgress();
    return null;
  }

  let list = stateName ? state.branches.filter((b) => b.state === stateName) : [...state.branches];
  const cpDigits = String(customerCp || state.customerCpDigits || '').replace(/\D/g, '');
  const hasFullCp = cpDigits.length === 5;
  if (hasFullCp && list.length > 1) {
    const targetNum = Number.parseInt(cpDigits, 10);
    list = [...list].sort((a, b) => {
      const da = Math.abs(Number.parseInt(a.postal_code || '99999', 10) - targetNum);
      const db = Math.abs(Number.parseInt(b.postal_code || '99999', 10) - targetNum);
      return da - db;
    });
  }

  list.forEach((branch, idx) => {
    const opt = document.createElement('option');
    opt.value = branch.code;
    opt.textContent = formatBranchOptionLabel(branch, hasFullCp && idx === 0);
    els.dealerCode.appendChild(opt);
  });

  const chosen = preferredCode ? (list.find((b) => b.code === preferredCode) || null) : null;
  if (chosen) {
    els.dealerCode.value = chosen.code;
    state.selectedBranch = chosen;
    renderSelectedBranchHint();
  } else {
    els.dealerCode.value = '';
    state.selectedBranch = null;
    renderSelectedBranchHint();
    resetServiceSelectorPlaceholder();
  }
  updateHeroStepProgress();
  return chosen;
}

async function applyCustomerPostalCodeFilter(rawCp) {
  const digits = String(rawCp || '').replace(/\D/g, '').slice(0, 5);
  if (els.customerCp && els.customerCp.value !== digits) {
    els.customerCp.value = digits;
  }
  state.customerCpDigits = digits;
  if (els.btnClearCp) {
    els.btnClearCp.classList.toggle('hidden', digits.length === 0);
  }

  if (digits.length === 0) {
    if (els.cpFilterHint) {
      els.cpFilterHint.textContent = DEFAULT_CP_HINT_TEXT;
      els.cpFilterHint.style.color = '';
    }
    if (els.dealerState && els.dealerState.value) {
      populateDealersForState(els.dealerState.value, els.dealerCode.value || null, '');
    }
    return;
  }

  if (digits.length < 5) {
    if (els.cpFilterHint) {
      els.cpFilterHint.textContent = `Ingresa los 5 dígitos de tu código postal (${digits.length}/5)...`;
      els.cpFilterHint.style.color = '';
    }
    return;
  }

  const matchedState = resolveStateFromPostalCode(digits);
  const stateBranches = matchedState ? state.branches.filter((b) => b.state === matchedState) : [];
  if (!matchedState || stateBranches.length === 0) {
    if (els.cpFilterHint) {
      els.cpFilterHint.textContent = `No ubicamos agencias registradas para el C.P. ${digits}. Puedes seleccionar tu estado manualmente abajo.`;
      els.cpFilterHint.style.color = '#78350f';
    }
    return;
  }

  const targetNum = Number.parseInt(digits, 10);
  const sortedByProximity = [...stateBranches].sort((a, b) => {
    const da = Math.abs(Number.parseInt(a.postal_code || '99999', 10) - targetNum);
    const db = Math.abs(Number.parseInt(b.postal_code || '99999', 10) - targetNum);
    return da - db;
  });
  const closest = sortedByProximity[0];

  if (els.dealerState) {
    els.dealerState.value = matchedState;
  }
  populateDealersForState(matchedState, closest ? closest.code : null, digits);
  invalidateDraftIfContextChanged();

  if (els.cpFilterHint) {
    els.cpFilterHint.textContent = closest
      ? `✓ Tu C.P. ${digits} corresponde a ${matchedState}. Ordenamos ${stateBranches.length} agencia(s) por cercanía y preseleccionamos ${closest.city} (puedes cambiarla si prefieres otra).`
      : `✓ Tu C.P. ${digits} corresponde a ${matchedState}.`;
    els.cpFilterHint.style.color = '#1e3a5f';
  }

  if (closest) {
    await loadServicesForBranch(closest.code);
    await loadAvailability();
  }
  updateHeroStepProgress();
}

async function loadBranches() {
  try {
    const res = await fetch(`${BRANCHES_ENDPOINT}?limit=100`, { headers: { Accept: 'application/json' } });
    const body = await res.json().catch(() => null);
    if (!res.ok || !Array.isArray(body)) {
      els.availStatus.textContent = translateApiError(res.status, body, 'No fue posible cargar los distribuidores.');
      return;
    }

    state.branches = body;
    populateStatesSelector(body);
    populateDealersForState('');
    resetServiceSelectorPlaceholder();
  } catch {
    els.availStatus.textContent = 'No pudimos conectar con el catálogo de sucursales.';
  }
}

async function loadServicesForBranch(branchCode, preferredServiceCode = null) {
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
      renderServiceEstimateCard(null);
      els.availStatus.textContent = translateApiError(res.status, body, 'No fue posible cargar los servicios.');
      return;
    }

    state.services = body;
    renderServiceOptionsForCategory(preferredServiceCode);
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
  if (serviceCode) {
    params.set('service_code', serviceCode);
  } else if (state.selectedCategory) {
    params.set('service_type', state.selectedCategory);
  }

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
      els.availStatus.textContent = dateVal === todayLocalIso()
        ? 'Por la hora actual ya no quedan horarios disponibles para el día de hoy. Selecciona mañana u otra fecha próxima.'
        : 'No encontramos horarios disponibles para esta fecha. Prueba con otro día.';
      return;
    }

    const branchLabel = state.selectedBranch
      ? `${state.selectedBranch.city} · ${compactDealerDisplayName(state.selectedBranch.name, branchCode)}`
      : branchCode;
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
    els.selectedSlotBanner.textContent = `✓ Horario elegido: ${slot.local_date} de ${startLabel} a ${endLabel} hrs. Acepta el aviso de privacidad y confirma tu apartado.`;
    els.selectedSlotBanner.classList.remove('hidden');
  }
  updateHeroStepProgress();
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

function describeHoldEmail(isPreventive, deliveryStatus, emailTo) {
  if (deliveryStatus === 'sent') {
    const recipient = emailTo ? ` a ${emailTo}` : '';
    return isPreventive
      ? `Enviamos un correo${recipient} con el enlace para confirmar la cita. Recuerda que solo dispones de 1 hora.`
      : `Enviamos un correo${recipient} con el acuse de recepción de tu solicitud.`;
  }
  if (deliveryStatus === 'failed' || deliveryStatus === 'skipped') {
    return isPreventive
      ? 'No se envió el correo con el enlace. El apartado vence al cabo de una hora.'
      : 'No se envió el correo de acuse.';
  }
  return isPreventive
    ? 'El estado del correo con el enlace aún no está confirmado. El apartado vence al cabo de una hora.'
    : '';
}

function renderFriendlyHoldCard({ slotDate, startTime, expiresAt, requestNumber, isPreventive = true, emailDeliveryStatus, emailTo }) {
  if (!els.holdSummary) return;
  stopHoldCountdown();

  const expTime = formatTimeOnly(expiresAt);
  els.holdSummary.classList.remove('hidden', 'confirmed');
  els.holdSummary.textContent = '';

  const title = document.createElement('span');
  title.className = 'hold-summary-title';
  title.textContent = isPreventive
    ? 'Espacio reservado — Vigencia de 1 hora'
    : 'Solicitud recibida — Horario apartado en espera de confirmación de asesor';
  els.holdSummary.appendChild(title);

  const desc = document.createElement('div');
  const slotInfo = slotDate && startTime ? `${slotDate} a las ${startTime} hrs` : 'el horario seleccionado';
  const folioTxt = requestNumber ? ` Folio de seguimiento: ${requestNumber}.` : '';
  const holdDescription = isPreventive
    ? `Reservamos ${slotInfo} hasta las ${expTime}.${folioTxt}`
    : `Hemos apartado ${slotInfo} mientras un asesor de Servicio Mazda evalúa y confirma tu caso.${folioTxt}`;
  desc.textContent = [holdDescription, describeHoldEmail(isPreventive, emailDeliveryStatus, emailTo)]
    .filter(Boolean).join(' ');
  els.holdSummary.appendChild(desc);

  if (isPreventive && expiresAt) {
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

async function verifyVinInRealTime() {
  if (!els.vehVin) return true;
  const raw = els.vehVin.value.trim().toUpperCase().replace(/\s+/g, '');
  els.vehVin.value = raw;

  if (!raw) {
    state.vinHasActiveBooking = false;
    state.vinActiveBookingFolio = '';
    state.lastCheckedVin = '';
    els.vehVin.classList.remove('is-invalid');
    if (els.btnVinReschedule) els.btnVinReschedule.classList.add('hidden');
    if (els.vinStatusHint) {
      els.vinStatusHint.textContent = 'Obligatorio (17 caracteres alfanuméricos); verifica que tu auto no tenga otra cita activa.';
      els.vinStatusHint.style.color = '';
    }
    updateHeroStepProgress();
    return false;
  }

  if (!/^[A-Z0-9]{17}$/.test(raw)) {
    state.vinHasActiveBooking = false;
    state.vinActiveBookingFolio = '';
    els.vehVin.classList.add('is-invalid');
    if (els.btnVinReschedule) els.btnVinReschedule.classList.add('hidden');
    if (els.vinStatusHint) {
      els.vinStatusHint.textContent = `⚠ Faltan caracteres o formato inválido (${raw.length}/17 alfanuméricos).`;
      els.vinStatusHint.style.color = '#991b1b';
    }
    updateHeroStepProgress();
    return false;
  }

  els.vehVin.classList.remove('is-invalid');
  if (state.lastCheckedVin === raw) {
    updateHeroStepProgress();
    return !state.vinHasActiveBooking;
  }

  try {
    const res = await fetch(`${CHECK_VIN_ENDPOINT}/${encodeURIComponent(raw)}`, {
      headers: { Accept: 'application/json' },
    });
    const body = await res.json().catch(() => null);
    state.lastCheckedVin = raw;
    if (res.ok && body && body.has_active_booking) {
      state.vinHasActiveBooking = true;
      state.vinActiveBookingFolio = body.request_number || '';
      if (els.vinStatusHint) {
        els.vinStatusHint.textContent = `⚠ ${body.message_es || `Este VIN ya tiene una cita o apartado activo (${body.request_number || ''}).`}`;
        els.vinStatusHint.style.color = '#92400e';
      }
      if (els.btnVinReschedule) {
        els.btnVinReschedule.classList.remove('hidden');
      }
      updateHeroStepProgress();
      return false;
    }
    state.vinHasActiveBooking = false;
    state.vinActiveBookingFolio = '';
    if (els.btnVinReschedule) els.btnVinReschedule.classList.add('hidden');
    if (els.vinStatusHint) {
      els.vinStatusHint.textContent = `✓ VIN válido (${raw}) · Sin citas duplicadas registradas.`;
      els.vinStatusHint.style.color = '#065f46';
    }
    updateHeroStepProgress();
    return true;
  } catch {
    state.vinHasActiveBooking = false;
    state.vinActiveBookingFolio = '';
    if (els.btnVinReschedule) els.btnVinReschedule.classList.add('hidden');
    updateHeroStepProgress();
    return true;
  }
}

function computeDraftFingerprint() {
  const dealer = (els.dealerCode && els.dealerCode.value) || '';
  const category = state.selectedCategory || (isCurrentServicePreventive() ? 'preventive' : 'corrective');
  const svc = (els.serviceCode && els.serviceCode.value) || '';
  const vin = (els.vehVin && els.vehVin.value ? els.vehVin.value.trim().toUpperCase() : '');
  const problem = (svc === 'SRV-CORR-OTRO' && els.customProblemDesc) ? els.customProblemDesc.value.trim() : '';
  return `${dealer}|${category}|${svc}|${vin}|${problem}`;
}

function invalidateDraftIfContextChanged() {
  if (state.lastRequestStatus === 'confirmed') return;
  const currentFp = computeDraftFingerprint();
  if (state.lastDraftFingerprint && state.lastDraftFingerprint === currentFp) return;
  if (!state.lastRequestId && !state.pendingDraftIdemKey && !state.activeHold) return;

  stopHoldCountdown();
  state.lastRequestId = null;
  state.lastRequestNumber = null;
  state.lastRequestStatus = null;
  state.lastDraftFingerprint = null;
  state.activeHold = null;
  state.approvalEventId = null;
  state.pendingDraftIdemKey = null;
  state.pendingHoldTokenBySlot = {};
  state.pendingConfirmIdemKey = null;
  if (els.holdSummary) {
    els.holdSummary.classList.add('hidden');
    els.holdSummary.classList.remove('confirmed');
  }
  updateConfirmButtonVisibility();
}

async function ensureDraftRequest() {
  const currentFp = computeDraftFingerprint();
  if (state.lastRequestId && state.lastDraftFingerprint !== currentFp) {
    invalidateDraftIfContextChanged();
  }

  const firstName = (els.firstName.value || '').trim();
  const lastName = (els.lastName.value || '').trim();
  const email = (els.email ? els.email.value : '').trim();
  const phone = normalizePhone(els.phone.value);
  const model = (els.vehModel.value || '').trim();
  const vin = (els.vehVin ? els.vehVin.value : '').trim().toUpperCase();
  const plate = (els.vehPlate ? els.vehPlate.value : '').trim().toUpperCase();
  const yearNum = Number.parseInt(els.vehYear.value, 10);
  const kmNum = Number.parseInt(els.vehKm.value, 10);
  const privacyAccepted = Boolean(els.privacyAccepted.checked);

  const isOtherCorrective = els.serviceCode.value === 'SRV-CORR-OTRO';
  const customProblem = (isOtherCorrective && els.customProblemDesc) ? els.customProblemDesc.value.trim() : '';

  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  const phoneDigits = phone.replace(/\D/g, '');
  const missing = [];
  let firstInvalidEl = null;
  const noteMissing = (label, targetEl) => {
    missing.push(label);
    if (!firstInvalidEl && targetEl) firstInvalidEl = targetEl;
  };

  if (!firstName) noteMissing('tu nombre', els.firstName);
  if (!lastName) noteMissing('tu apellido', els.lastName);
  if (!email || !emailRegex.test(email)) {
    validateEmailOrPhoneField('email', true);
    noteMissing('un correo electrónico válido', els.email);
  }
  if (!phone || phoneDigits.length < 10 || phoneDigits.length > 15) {
    validateEmailOrPhoneField('phone', true);
    noteMissing('un teléfono válido de 10 dígitos (ej. 5512345678)', els.phone);
  }
  if (!model) noteMissing('el modelo de tu Mazda', els.vehModel);
  if (!/^[A-Z0-9]{17}$/.test(vin)) noteMissing('el VIN de 17 caracteres alfanuméricos', els.vehVin);
  if (Number.isNaN(yearNum)) noteMissing('el año de tu vehículo', els.vehYear);
  if (Number.isNaN(kmNum)) noteMissing('el rango de kilometraje', els.vehKm);
  if (!els.dealerCode.value) noteMissing('el distribuidor autorizado', els.dealerState && !els.dealerState.value ? els.dealerState : els.dealerCode);
  if (!els.serviceCode.value) noteMissing('el servicio requerido', els.serviceCode);
  if (isOtherCorrective && customProblem.length < 5) {
    noteMissing('describir brevemente el problema o síntoma de tu vehículo', els.customProblemDesc);
  }
  if (!privacyAccepted) noteMissing('aceptar el aviso de privacidad', els.privacyAccepted);

  if (missing.length > 0) {
    showBookingFeedback(`Para apartar tu horario, por favor completa: ${missing.join(', ')}.`);
    if (firstInvalidEl && typeof firstInvalidEl.focus === 'function') {
      if (typeof firstInvalidEl.scrollIntoView === 'function') {
        firstInvalidEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
      firstInvalidEl.focus({ preventScroll: true });
    }
    return null;
  }

  if (state.lastRequestId && state.lastDraftFingerprint === currentFp) {
    return state.lastRequestId;
  }

  const vinOk = await verifyVinInRealTime();
  if (!vinOk && state.vinHasActiveBooking) {
    showBookingFeedback((els.vinStatusHint && els.vinStatusHint.textContent) || 'Este VIN ya tiene una cita activa.');
    return null;
  }

  if (!state.pendingDraftIdemKey) {
    state.pendingDraftIdemKey = makeId('draft').slice(0, 96);
  }

  const correctiveDefaultNote = (!isCurrentServicePreventive() && state.selectedService)
    ? `Solicitud web: ${cleanServiceName(state.selectedService.service_name || state.selectedService.name || els.serviceCode.value)}`
    : '';
  const effectiveDraftMessage = customProblem || correctiveDefaultNote;

  const draftPayload = {
    idempotency_key: state.pendingDraftIdemKey,
    correlation_id: `corr_${state.sessionId}`.slice(0, 64),
    dealer_code: els.dealerCode.value,
    service_code: els.serviceCode.value || null,
    channel: 'web',
    ...(effectiveDraftMessage ? { message: effectiveDraftMessage } : {}),
    privacy_notice_accepted: true,
    privacy_notice_version: 'v2.5-syn',
    customer: {
      first_name: firstName,
      email,
      phone,
      ...(lastName ? { last_name: lastName } : {}),
    },
    vehicle: {
      model,
      model_year: yearNum,
      odometer_km: kmNum,
      vin,
      ...(plate ? { plate } : {}),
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
    state.lastDraftFingerprint = currentFp;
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
    showBookingFeedback('Primero elige un horario disponible en el Paso 3.');
    return;
  }

  const isPreventive = isCurrentServicePreventive();
  const expectedSlotType = isPreventive ? 'preventive' : 'corrective';
  if (slot.service_type && slot.service_type !== expectedSlotType) {
    await loadAvailability();
    showBookingFeedback('Actualizamos los horarios disponibles para el servicio seleccionado. Por favor elige el horario deseado y confírmalo.');
    return;
  }
  const ttlMinutes = isPreventive ? 60 : 15;
  state.isReserving = true;
  els.btnReserveSlot.disabled = true;
  els.btnReserveSlot.textContent = 'Reservando horario...';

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
      ttl_minutes: ttlMinutes,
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

    const emailTo = els.email ? els.email.value.trim() : '';
    state.activeHold = body;
    renderFriendlyHoldCard({
      slotDate: slot.local_date,
      startTime: String(slot.local_starts_at).slice(0, 5),
      expiresAt: body.expires_at,
      requestNumber: state.lastRequestNumber,
      isPreventive,
      emailDeliveryStatus: body.email_delivery_status,
      emailTo,
    });

    const slotDescription = isPreventive
      ? `Reservamos tu espacio del ${slot.local_date} a las ${String(slot.local_starts_at).slice(0, 5)} hrs` +
        `${state.lastRequestNumber ? ` (Folio ${state.lastRequestNumber})` : ''}.`
      : `Tu horario del ${slot.local_date} a las ${String(slot.local_starts_at).slice(0, 5)} hrs quedó apartado` +
        `${state.lastRequestNumber ? ` (Folio ${state.lastRequestNumber})` : ''} en espera de evaluación y confirmación por un asesor Mazda.`;
    const chatNote = [slotDescription, describeHoldEmail(isPreventive, body.email_delivery_status, emailTo)]
      .filter(Boolean).join(' ');
    appendMessage('assistant', chatNote);
    updateConfirmButtonVisibility();
    updateHeroStepProgress();
  } catch {
    showBookingFeedback('No pudimos completar el apartado en este momento. Intenta nuevamente.');
  } finally {
    state.isReserving = false;
    els.btnReserveSlot.disabled = false;
    updateReserveButtonLabel();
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
  const email = (els.email ? els.email.value : '').trim();
  const phone = normalizePhone(els.phone.value);
  const model = (els.vehModel.value || '').trim();
  const vin = (els.vehVin ? els.vehVin.value : '').trim().toUpperCase();
  const plate = (els.vehPlate ? els.vehPlate.value : '').trim().toUpperCase();
  const yearNum = Number.parseInt(els.vehYear.value, 10);
  const kmNum = Number.parseInt(els.vehKm.value, 10);

  const customer = {
    first_name: firstName,
    preferred_contact_channel: 'web',
    privacy_notice_accepted: Boolean(els.privacyAccepted.checked),
  };
  if (lastName) customer.last_name = lastName;
  if (email && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) customer.email = email;
  if (phone && phone.replace(/\D/g, '').length >= 10) customer.phone = phone;

  const payload = {
    channel: 'web',
    channel_user_id: state.sessionId,
    session_id: state.sessionId,
    message_id: msgId,
    message_text: messageText,
    received_at: new Date().toISOString(),
    correlation_id: `corr_${msgId}`.slice(0, 64),
    ...(els.dealerCode.value ? { dealer_code: els.dealerCode.value } : {}),
    ...(state.selectedBranch && state.selectedBranch.name ? { dealer_name: state.selectedBranch.name } : {}),
    ...(state.selectedBranch && state.selectedBranch.state ? { dealer_state: state.selectedBranch.state } : {}),
    ...(els.serviceCode && els.serviceCode.value ? { service_code: els.serviceCode.value } : {}),
    ...(els.serviceCode && els.serviceCode.value === 'SRV-CORR-OTRO' && els.customProblemDesc && els.customProblemDesc.value.trim()
      ? { custom_problem_description: els.customProblemDesc.value.trim() }
      : {}),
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

  if (model || vin || plate || !Number.isNaN(yearNum) || !Number.isNaN(kmNum)) {
    payload.vehicle = { make: 'Mazda' };
    if (model) payload.vehicle.model = model;
    if (vin) payload.vehicle.vin_demo = vin;
    if (plate) payload.vehicle.plate_demo = plate;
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
        selectBranchByCode(extCtx.dealer_code, extCtx.service_code || null);
      } else if (extCtx.service_code && els.serviceCode) {
        const svcMatch = state.services.find((s) => (s.service_code || s.code) === extCtx.service_code);
        if (svcMatch) {
          const catRadio = els.categoryRadios.find((r) => r.value === svcMatch.service_category);
          if (catRadio && !catRadio.checked) {
            catRadio.checked = true;
            updateCategoryRadioUI();
          }
          renderServiceOptionsForCategory(extCtx.service_code);
        }
      }
      const c = extCtx.customer || {};
      if (c.first_name && els.firstName && (!els.firstName.value.trim() || els.firstName.value.trim().toLowerCase() === 'cliente')) {
        els.firstName.value = c.first_name;
      }
      if (c.last_name && els.lastName && !els.lastName.value.trim()) els.lastName.value = c.last_name;
      if (c.email && els.email && !els.email.value.trim()) els.email.value = c.email;
      if (c.phone && els.phone && !els.phone.value.trim()) els.phone.value = c.phone;
      if (extCtx.privacy_notice_accepted === true && els.privacyAccepted && !els.privacyAccepted.checked) {
        els.privacyAccepted.checked = true;
      }
      const v = extCtx.vehicle || {};
      if (v.model && els.vehModel && !els.vehModel.value.trim()) els.vehModel.value = v.model;
      if ((v.vin || v.vin_demo) && els.vehVin && !els.vehVin.value.trim()) {
        els.vehVin.value = String(v.vin || v.vin_demo).trim().toUpperCase();
      }
      if ((v.plate || v.plate_demo) && els.vehPlate && !els.vehPlate.value.trim()) {
        els.vehPlate.value = String(v.plate || v.plate_demo).trim().toUpperCase();
      }
      if (v.model_year && els.vehYear && !els.vehYear.value) els.vehYear.value = String(v.model_year);
      if (v.odometer_km !== undefined && v.odometer_km !== null && els.vehKm && !els.vehKm.value) {
        const kmNum = Number(v.odometer_km);
        const kmRanges = [10000, 20000, 30000, 40000, 50000, 60000, 70000, 80000, 90000, 100000, 110000, 120000];
        const closestKm = kmRanges.reduce((best, cur) => (Math.abs(cur - kmNum) < Math.abs(best - kmNum) ? cur : best), kmRanges[0]);
        const hasKmOpt = Array.from(els.vehKm.options || []).some((o) => o.value === String(closestKm));
        if (hasKmOpt) {
          els.vehKm.value = String(closestKm);
          updateKmSuggestionUI();
        }
      }
    }

    const hasExistingHold = Boolean(state.activeHold && state.activeHold.hold_id && state.lastRequestId);
    if (body.request_id && (!hasExistingHold || body.request_id === state.lastRequestId || (body.hold_id && body.hold_token))) {
      state.lastRequestId = body.request_id;
      if (body.request_number) state.lastRequestNumber = body.request_number;
      state.lastDraftFingerprint = computeDraftFingerprint();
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
      const isPreventiveHold = Boolean(
        body.confirmation_window_minutes === 60 ||
        (!body.safety_alert && body.intent !== 'corrective_triage' && isCurrentServicePreventive()),
      );
      const holdEmail = (extCtx && extCtx.customer && extCtx.customer.email) || (els.email ? els.email.value.trim() : '');
      renderFriendlyHoldCard({
        slotDate: cardDate,
        startTime: cardTime,
        expiresAt: body.expires_at,
        requestNumber: state.lastRequestNumber || body.request_number || null,
        isPreventive: isPreventiveHold,
        emailDeliveryStatus: body.email_delivery_status,
        emailTo: holdEmail,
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
  state.lastDraftFingerprint = null;
  state.approvalEventId = null;
  state.pendingDraftIdemKey = null;
  state.pendingHoldTokenBySlot = {};
  state.pendingConfirmIdemKey = null;
  if (els.customProblemDesc) {
    els.customProblemDesc.value = '';
  }
  state.vinHasActiveBooking = false;
  state.vinActiveBookingFolio = '';
  if (els.btnVinReschedule) els.btnVinReschedule.classList.add('hidden');
  updateOtherProblemVisibility();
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
  updateHeroStepProgress();
  els.messages.textContent = '';
  appendMessage(
    'assistant',
    'Hola, soy el Asistente Virtual Mazda. Puedo ayudarte a ubicar distribuidores por estado o código postal, orientarte sobre el mantenimiento de tu Mazda o resolver dudas sobre síntomas antes de agendar.',
  );
}

/* Eventos */
async function selectBranchByCode(code, preferredServiceCode = null) {
  const branch = state.branches.find((b) => b.code === code) || null;
  if (branch && els.dealerState && els.dealerState.value !== branch.state) {
    els.dealerState.value = branch.state;
    populateDealersForState(branch.state, code);
  }
  els.dealerCode.value = code;
  state.selectedBranch = branch;
  renderSelectedBranchHint();
  await loadServicesForBranch(code, preferredServiceCode);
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

if (els.customerCp) {
  els.customerCp.addEventListener('input', () => {
    void applyCustomerPostalCodeFilter(els.customerCp.value);
  });
}

if (els.btnClearCp) {
  els.btnClearCp.addEventListener('click', () => {
    void applyCustomerPostalCodeFilter('');
    if (els.customerCp) els.customerCp.focus();
  });
}

for (const chip of els.stepChips) {
  chip.addEventListener('click', () => {
    const n = Number(chip.dataset.step);
    const sec = els.stepSections[n];
    if (sec && typeof sec.scrollIntoView === 'function') {
      sec.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  });
}

if (els.email) {
  els.email.addEventListener('blur', () => {
    validateEmailOrPhoneField('email', false);
    updateHeroStepProgress();
  });
  els.email.addEventListener('input', () => {
    if (els.email.classList.contains('is-invalid')) {
      validateEmailOrPhoneField('email', false);
    }
    updateHeroStepProgress();
  });
}

if (els.phone) {
  els.phone.addEventListener('blur', () => {
    validateEmailOrPhoneField('phone', false);
    updateHeroStepProgress();
  });
  els.phone.addEventListener('input', () => {
    if (els.phone.classList.contains('is-invalid')) {
      validateEmailOrPhoneField('phone', false);
    }
    updateHeroStepProgress();
  });
}

for (const stepField of [els.firstName, els.lastName, els.vehModel, els.vehYear, els.privacyAccepted]) {
  if (!stepField) continue;
  stepField.addEventListener('input', updateHeroStepProgress);
  stepField.addEventListener('change', updateHeroStepProgress);
}

if (els.btnVinReschedule) {
  els.btnVinReschedule.addEventListener('click', () => {
    const vinTxt = els.vehVin ? els.vehVin.value.trim().toUpperCase() : '';
    const folioPart = state.vinActiveBookingFolio ? ` con folio ${state.vinActiveBookingFolio}` : '';
    openAssistantDrawer(`Quiero consultar o reagendar mi cita activa${folioPart} del vehículo con VIN ${vinTxt}.`);
  });
}

if (els.dealerState) {
  els.dealerState.addEventListener('change', async () => {
    populateDealersForState(els.dealerState.value, null, state.customerCpDigits);
    invalidateDraftIfContextChanged();
    els.slotsList.textContent = '';
    state.selectedSlot = null;
    if (els.selectedSlotBanner) els.selectedSlotBanner.classList.add('hidden');
    els.availStatus.textContent = els.dealerState.value
      ? 'Elige un distribuidor autorizado para consultar sus servicios y horarios.'
      : 'Elige un estado y un distribuidor para consultar disponibilidad.';
    updateHeroStepProgress();
  });
}

els.dealerCode.addEventListener('change', async () => {
  invalidateDraftIfContextChanged();
  if (!els.dealerCode.value) {
    state.selectedBranch = null;
    renderSelectedBranchHint();
    resetServiceSelectorPlaceholder();
    return;
  }
  await selectBranchByCode(els.dealerCode.value);
});

for (const radio of els.categoryRadios) {
  radio.addEventListener('change', () => {
    updateCategoryRadioUI();
    renderServiceOptionsForCategory();
    invalidateDraftIfContextChanged();
    state.selectedSlot = null;
    if (els.selectedSlotBanner) els.selectedSlotBanner.classList.add('hidden');
    if (els.dealerCode.value) {
      void loadAvailability();
    } else {
      els.slotsList.textContent = '';
    }
  });
}

els.serviceCode.addEventListener('change', () => {
  const code = els.serviceCode.value;
  state.selectedService = state.services.find((s) => (s.service_code || s.code) === code) || null;
  if (els.serviceSuggestedBadge) {
    const match = state.selectedCategory === 'preventive' && state.suggestedServiceCode
      ? findBestPreventiveMatch(state.services.filter((s) => s.service_category === 'preventive'), state.suggestedServiceCode)
      : null;
    els.serviceSuggestedBadge.classList.toggle('hidden', !(match && (match.service_code || match.code) === code));
  }
  renderServiceEstimateCard(state.selectedService);
  updateOtherProblemVisibility();
  updateReserveButtonLabel();
  invalidateDraftIfContextChanged();
  updateHeroStepProgress();
  if (code === 'SRV-CORR-OTRO' && els.customProblemDesc) {
    els.customProblemDesc.focus();
  }
  if (els.dealerCode.value && code) {
    void loadAvailability();
  }
});

if (els.customProblemDesc) {
  els.customProblemDesc.addEventListener('input', () => {
    invalidateDraftIfContextChanged();
    updateHeroStepProgress();
    if (!els.otherProblemHint) return;
    const val = els.customProblemDesc.value.trim();
    const dangerRe = /(sin frenos|no frena|pedal esponjoso|pedal al fondo|falla de frenos|volante trabado|sin direcci[oó]n|humo|fuego|incendio|olor a gasolina|olor a quemado|fuga de gasolina|fuga de combustible|fuga de l[ií]quido)/i;
    if (dangerRe.test(val)) {
      els.otherProblemHint.textContent = '⚠ Precaución de seguridad: por los síntomas que describes, te recomendamos no conducir el vehículo y comunicarte de inmediato con asistencia vial o directamente con tu distribuidor.';
      els.otherProblemHint.style.color = '#991b1b';
    } else {
      els.otherProblemHint.textContent = 'Esta descripción llegará directamente al asesor de servicio para valorar tu solicitud antes de confirmar la cita.';
      els.otherProblemHint.style.color = '';
    }
  });
}

if (els.vehKm) {
  els.vehKm.addEventListener('change', () => {
    updateKmSuggestionUI();
    updateHeroStepProgress();
  });
}

if (els.vehVin) {
  els.vehVin.addEventListener('input', () => {
    const cleaned = els.vehVin.value.toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (els.vehVin.value !== cleaned) els.vehVin.value = cleaned;
    if (cleaned.length === 17) {
      void verifyVinInRealTime();
    } else {
      state.vinHasActiveBooking = false;
      state.vinActiveBookingFolio = '';
      state.lastCheckedVin = '';
      els.vehVin.classList.remove('is-invalid');
      if (els.btnVinReschedule) els.btnVinReschedule.classList.add('hidden');
      if (els.vinStatusHint) {
        els.vinStatusHint.textContent = cleaned.length > 0
          ? `VIN (${cleaned.length}/17 caracteres alfanuméricos)`
          : 'Obligatorio (17 caracteres alfanuméricos); verifica que tu auto no tenga otra cita activa.';
        els.vinStatusHint.style.color = '';
      }
      updateHeroStepProgress();
    }
  });
  els.vehVin.addEventListener('blur', () => {
    if (els.vehVin.value.trim()) void verifyVinInRealTime();
  });
}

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
