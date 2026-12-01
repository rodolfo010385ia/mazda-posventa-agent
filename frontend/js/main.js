import { loadPublicConfig, savePublicConfig } from './config.js';
import {
  AuthError,
  DEFAULT_IDLE_TIMEOUT_MS,
  clearSession,
  getActiveSession,
  getSessionEpoch,
  getValidAccessToken,
  signInWithPassword,
  signOut,
  startIdleMonitor
} from './auth.js';
import {
  ApiError,
  HISTORY_PAGE_SIZE,
  fetchAdvisorWorkspaceData,
  fetchRequestApprovalEvents,
  sendAdvisorDecision,
  triggerBookingOutboxWorker
} from './api.js';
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
let pendingConfirmCallback = null;
let isHandlingSessionEnd = false;

const dom = {
  globalAlert: document.getElementById('global-alert'),
  sessionBar: document.getElementById('session-bar'),
  advisorName: document.getElementById('advisor-name'),
  advisorRoleDealer: document.getElementById('advisor-role-dealer'),
  btnProcessOutbox: document.getElementById('btn-process-outbox'),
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
  detailWorkflowStepper: document.getElementById('detail-workflow-stepper'),
  detailSafetyBanner: document.getElementById('detail-safety-banner'),
  detailMeta: document.getElementById('detail-meta'),
  detailCustomerVehicle: document.getElementById('detail-customer-vehicle'),
  detailSymptoms: document.getElementById('detail-symptoms'),
  detailHoldBox: document.getElementById('detail-hold-box'),
  detailHold: document.getElementById('detail-hold'),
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
  confirmTitle: document.getElementById('confirm-title'),
  confirmMessage: document.getElementById('confirm-message'),
  btnConfirmCancel: document.getElementById('btn-confirm-cancel'),
  btnConfirmProceed: document.getElementById('btn-confirm-proceed')
};

function syncConfigInputs() {
  dom.cfgSupabaseUrl.value = config.supabaseUrl;
  dom.cfgAnonKey.value = config.supabaseAnonKey;
  dom.cfgWebhookUrl.value = config.n8nApprovalWebhookUrl;

  const detailsEl = document.getElementById('local-config-details');
  if (detailsEl && typeof window !== 'undefined') {
    const host = window.location.hostname || '';
    const isLocalHost = host === '127.0.0.1' || host === 'localhost';
    const hasDebugParam = new URLSearchParams(window.location.search).get('debug') === '1';
    if (!isLocalHost && !hasDebugParam) {
      detailsEl.classList.add('hidden');
    }
  }
}

function clearAdvisorUIState() {
  store.resetWorkspace();
  retryManager.clear();
  pendingConfirmCallback = null;
  dom.confirmModal.classList.add('hidden');
  dom.advisorName.textContent = '';
  dom.advisorRoleDealer.textContent = '';
  dom.decisionObservations.value = '';
  dom.filterFolio.value = '';
  dom.filterStatus.value = '';
  dom.filterPriority.value = '';
  dom.filterDate.value = '';
  dom.filterDealer.value = '';
  dom.inboxCount.textContent = '0';
  dom.inboxList.replaceChildren();
  dom.detailHistory.replaceChildren();
  dom.detailContent.classList.add('hidden');
  dom.detailEmpty.classList.remove('hidden');
  renderAlert(dom.decisionFeedback, '');
  renderAlert(dom.globalAlert, '');
}

function showLogin(expiredMessage = '') {
  clearSession();
  clearAdvisorUIState();
  dom.loginView.classList.remove('hidden');
  dom.panelView.classList.add('hidden');
  dom.sessionBar.classList.add('hidden');
  renderAlert(dom.loginError, expiredMessage, expiredMessage ? 'warning' : 'error');
}

function handleSessionTerminated(message) {
  if (isHandlingSessionEnd) return;
  isHandlingSessionEnd = true;
  try {
    showLogin(message);
  } finally {
    isHandlingSessionEnd = false;
  }
}

function showPanel() {
  dom.loginView.classList.add('hidden');
  dom.panelView.classList.remove('hidden');
  dom.sessionBar.classList.remove('hidden');
  renderAlert(dom.loginError, '');
}

async function loadSelectedRequestHistory(requestId, { append = false } = {}) {
  if (!getActiveSession() || !requestId) return;
  const epoch = getSessionEpoch();
  const offset = append ? store.getHistoryState().nextOffset : 0;
  const token = store.beginHistoryPage(append);
  if (token === null) return;
  renderRequestDetail(dom, store, handleActionRequest);
  try {
    const accessToken = getValidAccessToken();
    const page = await fetchRequestApprovalEvents(config, accessToken, requestId, {
      pageSize: HISTORY_PAGE_SIZE,
      offset
    });
    if (epoch !== getSessionEpoch()) return;
    if (store.setHistoryPageLoaded(requestId, token, page)) {
      renderRequestDetail(dom, store, handleActionRequest);
    }
  } catch (err) {
    if (err instanceof AuthError && err.status === 401) {
      handleSessionTerminated(err.message);
      return;
    }
    if (epoch !== getSessionEpoch()) return;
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
  if (!getActiveSession()) return;
  const epoch = getSessionEpoch();
  renderInboxState(dom.inboxState, { loading: true });
  renderAlert(dom.globalAlert, '');
  try {
    const accessToken = getValidAccessToken();
    const data = await fetchAdvisorWorkspaceData(config, accessToken);
    if (epoch !== getSessionEpoch()) return;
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
      handleSessionTerminated(err.message);
      return;
    }
    if (epoch !== getSessionEpoch()) return;
    renderInboxState(dom.inboxState, { error: err.message || 'No se pudieron cargar las solicitudes.' });
  }
}

async function executeDecision(action) {
  const req = store.getSelectedRequest();
  if (!req || !getActiveSession()) return;
  const epoch = getSessionEpoch();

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
  renderAlert(dom.decisionFeedback, `Enviando decisión V2.7${retryLabel}...`, 'warning');
  try {
    const accessToken = getValidAccessToken();
    const result = await sendAdvisorDecision(config, accessToken, payload);
    if (epoch !== getSessionEpoch()) return;
    retryManager.clear();
    const data = result.data || (result.response && result.response.data ? result.response.data : null);

    if (result.outcome === 'pending_confirmation' && data && data.decision_event_id) {
      const replayNote = result.idempotent_replay ? ' (replay idempotente)' : '';
      renderAlert(
        dom.decisionFeedback,
        `Autorización registrada (evento ${data.decision_event_id}${replayNote}). Confirmando cita y enviando notificación al cliente...`,
        'warning'
      );
      try {
        const outboxRes = await triggerBookingOutboxWorker(config, accessToken);
        if (epoch !== getSessionEpoch()) return;
        if (outboxRes && Number(outboxRes.processed || 0) >= 1) {
          renderAlert(
            dom.decisionFeedback,
            `✓ Autorización aplicada y cita confirmada exitosamente (${outboxRes.message_es || 'notificación enviada al cliente'}).`,
            'success'
          );
        } else {
          renderAlert(
            dom.decisionFeedback,
            `Autorización registrada (evento ${data.decision_event_id}${replayNote}). Puedes usar «Procesar cola» en la barra superior si aún está pendiente.`,
            'success'
          );
        }
      } catch {
        renderAlert(
          dom.decisionFeedback,
          `Autorización registrada (evento ${data.decision_event_id}${replayNote}). Haz clic en «Procesar cola» en la barra superior para completar la confirmación.`,
          'success'
        );
      }
    } else if (action.id === 'approve' && result.outcome === 'confirmed' && hasVerifiedAppointment(data)) {
      const replayNote = result.response && result.response.idempotent_replay ? ' (replay idempotente sin re-notificar)' : '';
      renderAlert(
        dom.decisionFeedback,
        `Cita confirmada: código ${data.confirmation_code}${replayNote}.`,
        'success'
      );
    } else {
      const slackNote = result.slack_notification === 'sent'
        ? ' Aviso enviado a Slack; continúa la aprobación allí.'
        : ['failed', 'skipped'].includes(result.slack_notification)
          ? ' El aviso no llegó a Slack. Requiere revisión de la integración; no repitas la decisión.'
          : '';
      renderAlert(
        dom.decisionFeedback,
        `Decisión registrada (${result.outcome}). La cita no fue confirmada automáticamente.${slackNote}`,
        ['failed', 'skipped'].includes(result.slack_notification) ? 'warning' : 'success'
      );
    }
    dom.decisionObservations.value = '';
    await loadWorkspace();
  } catch (err) {
    if (err instanceof AuthError && err.status === 401) {
      handleSessionTerminated(err.message);
      return;
    }
    if (epoch !== getSessionEpoch()) return;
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
    const isPositiveAuth = action.id === 'authorize' || action.id === 'approve';
    if (dom.confirmTitle) {
      dom.confirmTitle.textContent = isPositiveAuth ? 'Confirmar autorización de cita' : 'Confirmar acción';
    }
    dom.btnConfirmProceed.className = isPositiveAuth
      ? 'btn btn-approve'
      : (action.id === 'escalate_safety' ? 'btn btn-warning' : 'btn btn-danger');
    dom.btnConfirmProceed.textContent = isPositiveAuth
      ? 'Sí, autorizar cita'
      : (action.id === 'reject' ? 'Confirmar rechazo' : 'Confirmar acción');
    dom.confirmMessage.textContent = isPositiveAuth
      ? `¿Confirmas autorizar la cita del folio ${req.request_number}? Se confirmará el horario apartado por el cliente y se le enviará correo de confirmación.`
      : `¿Confirmas ejecutar "${action.label}" sobre el folio ${req.request_number}? Esta acción será validada y registrada por el backend.`;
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
    await signInWithPassword(config, dom.loginEmail.value, dom.loginPassword.value);
    dom.loginPassword.value = '';
    startIdleMonitor({
      timeoutMs: DEFAULT_IDLE_TIMEOUT_MS,
      onTimeout: () => {
        handleSessionTerminated('Tu sesión se cerró automáticamente tras 15 minutos de inactividad.');
      }
    });
    showPanel();
    await loadWorkspace();
  } catch (err) {
    renderAlert(dom.loginError, err.message || 'No se pudo iniciar sesión.', 'error');
  } finally {
    dom.btnLogin.disabled = false;
  }
});

if (dom.btnProcessOutbox) {
  dom.btnProcessOutbox.addEventListener('click', async () => {
    const prevLabel = dom.btnProcessOutbox.textContent;
    dom.btnProcessOutbox.disabled = true;
    dom.btnProcessOutbox.textContent = 'Procesando cola...';
    renderAlert(dom.globalAlert, '');
    try {
      const token = getValidAccessToken();
      const result = await triggerBookingOutboxWorker(config, token);
      await loadWorkspace();
      renderAlert(dom.globalAlert, result.message_es || 'Cola de confirmaciones procesada.', 'success');
    } catch (err) {
      if (err instanceof AuthError) {
        handleSessionTerminated(err.message);
      } else {
        renderAlert(dom.globalAlert, err.message || 'No fue posible procesar la cola.', 'error');
      }
    } finally {
      dom.btnProcessOutbox.disabled = false;
      dom.btnProcessOutbox.textContent = prevLabel;
    }
  });
}

dom.btnRefresh.addEventListener('click', () => loadWorkspace());

dom.btnHistoryLoadMore.addEventListener('click', () => {
  const req = store.getSelectedRequest();
  if (req) {
    loadSelectedRequestHistory(req.id, { append: true });
  }
});

dom.btnLogout.addEventListener('click', async () => {
  await signOut(config);
  handleSessionTerminated('');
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

function bootstrap() {
  syncConfigInputs();
  // Tras recargar la página no existe persistencia de sesión (mitigación B-03).
  showLogin();
}

bootstrap();
