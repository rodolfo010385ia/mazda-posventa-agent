import { loadPublicConfig, savePublicConfig } from './config.js';
import { AuthError, clearStoredSession, loadStoredSession, signInWithPassword, signOut, verifySession } from './auth.js';
import { ApiError, HISTORY_PAGE_SIZE, fetchAdvisorWorkspaceData, fetchRequestApprovalEvents, sendAdvisorDecision } from './api.js';
import { createRequestsStore } from './requests.js';
import {
  IRREVERSIBLE_ACTIONS,
  createRetryIdempotencyManager,
  hasVerifiedAppointment,
  validateDecisionInput
} from './validators.js';
import {
  renderAlert,
  renderDealerFilter,
  renderInboxList,
  renderInboxState,
  renderRequestDetail
} from './ui.js';

const store = createRequestsStore();
const retryManager = createRetryIdempotencyManager();
let config = loadPublicConfig();
let currentSession = null;
let pendingConfirmCallback = null;

const dom = {
  globalAlert: document.getElementById('global-alert'),
  sessionBar: document.getElementById('session-bar'),
  advisorName: document.getElementById('advisor-name'),
  advisorRoleDealer: document.getElementById('advisor-role-dealer'),
  btnRefresh: document.getElementById('btn-refresh'),
  btnLogout: document.getElementById('btn-logout'),
  loginView: document.getElementById('login-view'),
  loginForm: document.getElementById('login-form'),
  loginEmail: document.getElementById('login-email'),
  loginPassword: document.getElementById('login-password'),
  loginError: document.getElementById('login-error'),
  btnLogin: document.getElementById('btn-login'),
  cfgSupabaseUrl: document.getElementById('cfg-supabase-url'),
  cfgAnonKey: document.getElementById('cfg-anon-key'),
  cfgWebhookUrl: document.getElementById('cfg-webhook-url'),
  panelView: document.getElementById('panel-view'),
  filterFolio: document.getElementById('filter-folio'),
  filterStatus: document.getElementById('filter-status'),
  filterPriority: document.getElementById('filter-priority'),
  filterDate: document.getElementById('filter-date'),
  filterDealerWrap: document.getElementById('filter-dealer-wrap'),
  filterDealer: document.getElementById('filter-dealer'),
  inboxCount: document.getElementById('inbox-count'),
  inboxState: document.getElementById('inbox-state'),
  inboxList: document.getElementById('inbox-list'),
  detailEmpty: document.getElementById('detail-empty'),
  detailContent: document.getElementById('detail-content'),
  detailFolio: document.getElementById('detail-folio'),
  detailHeading: document.getElementById('detail-heading'),
  detailPriorityBadge: document.getElementById('detail-priority-badge'),
  detailStatusBadge: document.getElementById('detail-status-badge'),
  detailSafetyBanner: document.getElementById('detail-safety-banner'),
  detailMeta: document.getElementById('detail-meta'),
  detailCustomerVehicle: document.getElementById('detail-customer-vehicle'),
  detailSymptoms: document.getElementById('detail-symptoms'),
  detailAppointmentBox: document.getElementById('detail-appointment-box'),
  detailAppointment: document.getElementById('detail-appointment'),
  slotSelectWrap: document.getElementById('slot-select-wrap'),
  decisionSlot: document.getElementById('decision-slot'),
  decisionObservations: document.getElementById('decision-observations'),
  decisionFeedback: document.getElementById('decision-feedback'),
  actionButtons: document.getElementById('action-buttons'),
  detailHistoryState: document.getElementById('detail-history-state'),
  detailHistoryEmpty: document.getElementById('detail-history-empty'),
  detailHistory: document.getElementById('detail-history'),
  detailHistoryFooter: document.getElementById('detail-history-footer'),
  detailHistoryMeta: document.getElementById('detail-history-meta'),
  btnHistoryLoadMore: document.getElementById('btn-history-load-more'),
  confirmModal: document.getElementById('confirm-modal'),
  confirmMessage: document.getElementById('confirm-message'),
  btnConfirmCancel: document.getElementById('btn-confirm-cancel'),
  btnConfirmProceed: document.getElementById('btn-confirm-proceed')
};

function syncConfigInputs() {
  dom.cfgSupabaseUrl.value = config.supabaseUrl;
  dom.cfgAnonKey.value = config.supabaseAnonKey;
  dom.cfgWebhookUrl.value = config.n8nApprovalWebhookUrl;
}

function showLogin(expiredMessage = '') {
  currentSession = null;
  retryManager.clear();
  dom.loginView.classList.remove('hidden');
  dom.panelView.classList.add('hidden');
  dom.sessionBar.classList.add('hidden');
  renderAlert(dom.loginError, expiredMessage, expiredMessage ? 'warning' : 'error');
}

function showPanel() {
  dom.loginView.classList.add('hidden');
  dom.panelView.classList.remove('hidden');
  dom.sessionBar.classList.remove('hidden');
  renderAlert(dom.loginError, '');
}

async function loadSelectedRequestHistory(requestId, { append = false } = {}) {
  if (!currentSession || !requestId) return;
  const offset = append ? store.getHistoryState().nextOffset : 0;
  const token = store.beginHistoryPage(append);
  if (token === null) return;
  renderRequestDetail(dom, store, handleActionRequest);
  try {
    const page = await fetchRequestApprovalEvents(config, currentSession.access_token, requestId, {
      pageSize: HISTORY_PAGE_SIZE,
      offset
    });
    if (store.setHistoryPageLoaded(requestId, token, page)) {
      renderRequestDetail(dom, store, handleActionRequest);
    }
  } catch (err) {
    if (err instanceof AuthError && err.status === 401) {
      clearStoredSession();
      showLogin(err.message);
      return;
    }
    if (store.setHistoryPageError(requestId, token, err.message || 'No se pudo cargar el historial de decisiones.')) {
      renderRequestDetail(dom, store, handleActionRequest);
    }
  }
}

function refreshInboxUI() {
  const filtered = store.getFilteredRequests();
  renderInboxState(dom.inboxState, { empty: filtered.length === 0 });
  renderInboxList(dom.inboxList, dom.inboxCount, filtered, store, (id) => {
    retryManager.clear();
    store.selectRequest(id);
    renderAlert(dom.decisionFeedback, '');
    dom.decisionObservations.value = '';
    refreshInboxUI();
    loadSelectedRequestHistory(id);
  });
  renderRequestDetail(dom, store, handleActionRequest);
}

async function loadWorkspace() {
  if (!currentSession) return;
  renderInboxState(dom.inboxState, { loading: true });
  renderAlert(dom.globalAlert, '');
  try {
    const data = await fetchAdvisorWorkspaceData(config, currentSession.access_token);
    store.setWorkspaceData(data);
    const dealer = store.getDealerById(data.advisorProfile.dealer_id);
    dom.advisorName.textContent = data.advisorProfile.display_name;
    dom.advisorRoleDealer.textContent = `${data.advisorProfile.role} · ${dealer ? dealer.code : 'Sin agencia'}`;
    renderDealerFilter(dom.filterDealerWrap, dom.filterDealer, data.dealers);
    refreshInboxUI();
    const selectedId = store.getState().selectedRequestId;
    if (selectedId) {
      await loadSelectedRequestHistory(selectedId);
    }
  } catch (err) {
    if (err instanceof AuthError && err.status === 401) {
      clearStoredSession();
      showLogin(err.message);
      return;
    }
    renderInboxState(dom.inboxState, { error: err.message || 'No se pudieron cargar las solicitudes.' });
  }
}

async function executeDecision(action) {
  const req = store.getSelectedRequest();
  if (!req || !currentSession) return;

  const validation = validateDecisionInput({
    requestId: req.id,
    action: action.id,
    observations: dom.decisionObservations.value,
    slotId: dom.decisionSlot.value
  });
  if (!validation.ok) {
    renderAlert(dom.decisionFeedback, validation.message, 'error');
    return;
  }

  const trace = retryManager.beginOrReuse({
    requestId: req.id,
    action: action.id,
    observations: validation.observations,
    slotId: action.id === 'approve' ? dom.decisionSlot.value : '',
    expectedStatus: req.status
  });
  const payload = {
    request_id: req.id,
    action: action.id,
    correlation_id: trace.correlation_id,
    idempotency_key: trace.idempotency_key,
    expected_status: req.status
  };
  if (validation.observations) payload.observations = validation.observations;
  if (action.id === 'approve') payload.slot_id = dom.decisionSlot.value;

  const retryLabel = trace.isRetry ? ' (reintento con misma clave de idempotencia)' : '';
  renderAlert(dom.decisionFeedback, `Enviando decisión al Workflow 02${retryLabel}...`, 'warning');
  try {
    const result = await sendAdvisorDecision(config, currentSession.access_token, payload);
    retryManager.clear();
    const data = result.response && result.response.data ? result.response.data : null;

    if (action.id === 'approve' && result.outcome === 'confirmed' && hasVerifiedAppointment(data)) {
      const replayNote = result.response.idempotent_replay ? ' (replay idempotente sin re-notificar)' : '';
      renderAlert(
        dom.decisionFeedback,
        `Cita confirmada: código ${data.confirmation_code}${replayNote}.`,
        'success'
      );
    } else {
      renderAlert(
        dom.decisionFeedback,
        `Decisión registrada (${result.outcome}). La cita no fue confirmada automáticamente.`,
        'success'
      );
    }
    dom.decisionObservations.value = '';
    await loadWorkspace();
  } catch (err) {
    if (err instanceof AuthError && err.status === 401) {
      retryManager.clear();
      clearStoredSession();
      showLogin(err.message);
      return;
    }
    const isRetryable = err instanceof ApiError && (err.retryable || err.status >= 500 || err.status === 0 || err.status === 429);
    if (isRetryable) {
      retryManager.markRetryableFailure();
    } else {
      retryManager.clear();
    }
    const retryHint = isRetryable ? ' Puedes reintentar conservando la misma clave de idempotencia.' : '';
    const msg = err instanceof ApiError
      ? `${err.message} (${err.code}).${retryHint}`
      : 'Error inesperado al enviar la decisión.';
    renderAlert(dom.decisionFeedback, msg, 'error');
  }
}

function handleActionRequest(action) {
  const req = store.getSelectedRequest();
  if (!req) return;

  const validation = validateDecisionInput({
    requestId: req.id,
    action: action.id,
    observations: dom.decisionObservations.value,
    slotId: dom.decisionSlot.value
  });
  if (!validation.ok) {
    renderAlert(dom.decisionFeedback, validation.message, 'error');
    return;
  }

  if (IRREVERSIBLE_ACTIONS.has(action.id)) {
    dom.confirmMessage.textContent = `¿Confirmas ejecutar "${action.label}" sobre el folio ${req.request_number}? Esta acción será validada y registrada por el backend.`;
    dom.confirmModal.classList.remove('hidden');
    pendingConfirmCallback = () => executeDecision(action);
    return;
  }

  executeDecision(action);
}

dom.btnConfirmCancel.addEventListener('click', () => {
  pendingConfirmCallback = null;
  dom.confirmModal.classList.add('hidden');
});

dom.btnConfirmProceed.addEventListener('click', () => {
  const cb = pendingConfirmCallback;
  pendingConfirmCallback = null;
  dom.confirmModal.classList.add('hidden');
  if (cb) cb();
});

dom.loginForm.addEventListener('submit', async (ev) => {
  ev.preventDefault();
  config = savePublicConfig({
    supabaseUrl: dom.cfgSupabaseUrl.value,
    supabaseAnonKey: dom.cfgAnonKey.value,
    n8nApprovalWebhookUrl: dom.cfgWebhookUrl.value
  });
  dom.btnLogin.disabled = true;
  renderAlert(dom.loginError, '');
  try {
    currentSession = await signInWithPassword(config, dom.loginEmail.value, dom.loginPassword.value);
    dom.loginPassword.value = '';
    showPanel();
    await loadWorkspace();
  } catch (err) {
    renderAlert(dom.loginError, err.message || 'No se pudo iniciar sesión.', 'error');
  } finally {
    dom.btnLogin.disabled = false;
  }
});

dom.btnRefresh.addEventListener('click', () => loadWorkspace());

dom.btnHistoryLoadMore.addEventListener('click', () => {
  const req = store.getSelectedRequest();
  if (req) {
    loadSelectedRequestHistory(req.id, { append: true });
  }
});

dom.btnLogout.addEventListener('click', async () => {
  const tok = currentSession ? currentSession.access_token : null;
  await signOut(config, tok);
  showLogin();
});

for (const [el, key] of [
  [dom.filterFolio, 'folio'],
  [dom.filterStatus, 'status'],
  [dom.filterPriority, 'priority'],
  [dom.filterDate, 'date'],
  [dom.filterDealer, 'dealerId']
]) {
  const eventName = el.tagName === 'INPUT' && el.type === 'search' ? 'input' : 'change';
  el.addEventListener(eventName, () => {
    store.setFilters({ [key]: el.value });
    refreshInboxUI();
  });
}

async function bootstrap() {
  syncConfigInputs();
  const stored = loadStoredSession();
  if (!stored) {
    showLogin();
    return;
  }
  if (stored.expired) {
    showLogin('Tu sesión expiró. Inicia sesión nuevamente.');
    return;
  }
  try {
    await verifySession(config, stored.access_token);
    currentSession = stored;
    showPanel();
    await loadWorkspace();
  } catch (err) {
    showLogin(err.message || 'Sesión expirada.');
  }
}

bootstrap();
