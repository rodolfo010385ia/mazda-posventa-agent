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
import { buildDashboardModel, buildRouteHash, parseRoute, zonedDateKey } from './dashboard.js';
import { MIN_OBSERVATION_LENGTH, renderDashboard } from './dashboard-ui.js';
import {
  ACTION_CATALOG,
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
let currentView = 'dashboard';
let dashboardTimer = null;
let dashToastTimer = null;

function createDashState() {
  return {
    filter: 'open',
    modality: '',
    dateKey: '',
    availabilityOffset: 0,
    dealerId: null, // null = agencia del asesor; '' = todas las autorizadas (admin)
    expandedId: null,
    pendingAction: null,
    obsDraft: '',
    error: '',
    busy: false,
    decided: {}
  };
}
let dashState = createDashState();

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
  filterModality: document.getElementById('filter-modality'),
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
  btnConfirmProceed: document.getElementById('btn-confirm-proceed'),
  navDashboard: document.getElementById('nav-dashboard'),
  navInbox: document.getElementById('nav-inbox'),
  dashboardView: document.getElementById('dashboard-view'),
  dashDealerWrap: document.getElementById('dash-dealer-wrap'),
  dashDealer: document.getElementById('dash-dealer'),
  dashDate: document.getElementById('dash-date'),
  dashToast: document.getElementById('dash-toast'),
  dashWarnings: document.getElementById('dash-warnings'),
  dashDealerLabel: document.getElementById('dash-dealer-label'),
  dashTimezone: document.getElementById('dash-timezone'),
  dashKpis: document.getElementById('dash-kpis'),
  dashModality: document.getElementById('dash-modality'),
  dashFilters: document.getElementById('dash-filters'),
  dashQueue: document.getElementById('dash-queue'),
  dashQueueEmpty: document.getElementById('dash-queue-empty'),
  dashBurned: document.getElementById('dash-burned'),
  dashAvailability: document.getElementById('dash-availability')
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
  dom.filterModality.value = '';
  dom.dashModality.value = '';
  dom.detailCustomerVehicle.replaceChildren();
  dom.filterDate.value = '';
  dom.filterDealer.value = '';
  dom.inboxCount.textContent = '0';
  dom.inboxList.replaceChildren();
  dom.detailHistory.replaceChildren();
  dom.detailContent.classList.add('hidden');
  dom.detailEmpty.classList.remove('hidden');
  renderAlert(dom.decisionFeedback, '');
  renderAlert(dom.globalAlert, '');
  dashState = createDashState();
  if (dashToastTimer) clearTimeout(dashToastTimer);
  dashToastTimer = null;
  renderAlert(dom.dashToast, '');
  renderAlert(dom.dashWarnings, '');
  dom.dashKpis.replaceChildren();
  dom.dashQueue.replaceChildren();
  dom.dashBurned.replaceChildren();
  dom.dashAvailability.replaceChildren();
}

function showLogin(expiredMessage = '') {
  clearSession();
  clearAdvisorUIState();
  stopDashboardTimer();
  dom.loginView.classList.remove('hidden');
  dom.panelView.classList.add('hidden');
  dom.dashboardView.classList.add('hidden');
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
  dom.sessionBar.classList.remove('hidden');
  setView(parseRoute(window.location.hash).view);
  renderAlert(dom.loginError, '');
}

// --- Navegación entre Tablero HOTL y Bandeja (misma página: conserva la sesión en memoria) ---
function setView(view) {
  currentView = view === 'inbox' ? 'inbox' : 'dashboard';
  const isDashboard = currentView === 'dashboard';
  dom.dashboardView.classList.toggle('hidden', !isDashboard);
  dom.panelView.classList.toggle('hidden', isDashboard);
  dom.navDashboard.classList.toggle('is-active', isDashboard);
  dom.navInbox.classList.toggle('is-active', !isDashboard);
  if (isDashboard) {
    dom.navDashboard.setAttribute('aria-current', 'page');
    dom.navInbox.removeAttribute('aria-current');
  } else {
    dom.navInbox.setAttribute('aria-current', 'page');
    dom.navDashboard.removeAttribute('aria-current');
  }
}

function applyRoute() {
  if (!getActiveSession() || !store.getState().advisorProfile) return;
  const route = parseRoute(window.location.hash);
  setView(route.view);
  if (route.view === 'dashboard') {
    renderDashboardView();
    return;
  }
  if (!route.folio) {
    refreshInboxUI();
    return;
  }
  const req = store.getRequestByFolio(route.folio);
  if (!req) {
    renderAlert(dom.globalAlert, `No se encontró el folio ${route.folio} entre las solicitudes cargadas de tu agencia.`, 'warning');
    refreshInboxUI();
    return;
  }
  renderAlert(dom.globalAlert, '');
  if (store.getState().selectedRequestId !== req.id) {
    selectRequestInInbox(req.id);
  } else {
    refreshInboxUI();
  }
  window.scrollTo({ top: 0 });
}

function navigateTo(route) {
  const hash = buildRouteHash(route);
  if (window.location.hash === hash) {
    applyRoute();
  } else {
    window.location.hash = hash;
  }
}

// --- Tablero HOTL ---------------------------------------------------------------
function showDashToast(message, type = 'success') {
  if (dashToastTimer) clearTimeout(dashToastTimer);
  renderAlert(dom.dashToast, message, type);
  if (type === 'success') {
    dashToastTimer = setTimeout(() => renderAlert(dom.dashToast, ''), 10000);
  }
}

function resolveDashboardDealerId() {
  const st = store.getState();
  if (st.dealers.length === 1) return st.dealers[0].id;
  if (dashState.dealerId === '' && st.dealers.length > 1) return '';
  if (dashState.dealerId && st.dealers.some((d) => d.id === dashState.dealerId)) return dashState.dealerId;
  const own = st.advisorProfile && st.advisorProfile.dealer_id;
  return own && st.dealers.some((d) => d.id === own) ? own : '';
}

function renderDashboardDealerFilter() {
  const st = store.getState();
  dom.dashDealer.replaceChildren();
  if (st.dealers.length <= 1) {
    dom.dashDealerWrap.classList.add('hidden');
    return;
  }
  dom.dashDealerWrap.classList.remove('hidden');
  const all = document.createElement('option');
  all.value = '';
  all.textContent = 'Todas las autorizadas';
  dom.dashDealer.appendChild(all);
  for (const d of st.dealers) {
    const opt = document.createElement('option');
    opt.value = d.id;
    opt.textContent = `${d.code} — ${d.name}`;
    dom.dashDealer.appendChild(opt);
  }
  dom.dashDealer.value = resolveDashboardDealerId();
}

function renderDashboardView() {
  if (currentView !== 'dashboard' || !getActiveSession()) return;
  const st = store.getState();
  if (!st.advisorProfile) return;
  const dealerId = resolveDashboardDealerId();
  const dealer = st.dealers.find((d) => d.id === dealerId) || null;
  if (!dashState.dateKey) {
    dashState.dateKey = zonedDateKey(new Date(), dealer && dealer.timezone);
  }
  const model = buildDashboardModel({
    requests: st.requests,
    slots: st.slots,
    holds: st.holds,
    appointments: st.appointments,
    services: st.services,
    dealerServices: st.dealerServices,
    dealers: st.dealers,
    events: st.events,
    requestEvents: st.requestEvents,
    dealerId,
    dateKey: dashState.dateKey,
    availabilityOffset: dashState.availabilityOffset,
    now: new Date()
  });
  dom.dashDate.value = model.dateKey;
  const warnings = st.dashboardWarnings || [];
  renderAlert(dom.dashWarnings, warnings.join(' '), 'warning');
  renderDashboard(dom, model, dashState, dashboardHandlers, store);
}

function startDashboardTimer() {
  stopDashboardTimer();
  dashboardTimer = setInterval(() => {
    // No re-renderizar mientras el asesor escribe observaciones.
    if (!dashState.pendingAction) renderDashboardView();
  }, 60000);
}

function stopDashboardTimer() {
  if (dashboardTimer) clearInterval(dashboardTimer);
  dashboardTimer = null;
}

function submitQuickAction(item, actionId, text) {
  dashState.obsDraft = String(text || '');
  const observations = dashState.obsDraft.trim();
  if (observations.length < MIN_OBSERVATION_LENGTH) {
    dashState.error = `Las observaciones son obligatorias para escalar o rechazar (mínimo ${MIN_OBSERVATION_LENGTH} caracteres).`;
    renderDashboardView();
    return;
  }
  const req = store.getState().requests.find((r) => r.id === item.id);
  const action = ACTION_CATALOG.find((a) => a.id === actionId);
  if (!req || !action) {
    dashState.error = 'La solicitud ya no está disponible; actualiza el tablero.';
    renderDashboardView();
    return;
  }
  dashState.error = '';
  handleActionRequest(action, {
    req,
    observations,
    slotId: '',
    report: (message, type) => showDashToast(`${req.request_number}: ${message}`, type),
    onStart: () => {
      dashState.busy = true;
      renderDashboardView();
    },
    onFinish: () => {
      dashState.busy = false;
    },
    onSuccess: () => {
      dashState.decided[req.id] = actionId === 'reject' ? 'Rechazada' : 'Escalada';
      dashState.expandedId = null;
      dashState.pendingAction = null;
      dashState.obsDraft = '';
    },
    onError: (message) => {
      dashState.error = message;
      renderDashboardView();
    }
  });
}

const dashboardHandlers = {
  onFilter(filterId) {
    dashState.filter = filterId;
    renderDashboardView();
  },
  onOpenDetail(folio) {
    navigateTo({ view: 'inbox', folio });
  },
  onOpenQuick(requestId, actionId) {
    const isSame = dashState.expandedId === requestId && dashState.pendingAction === actionId;
    dashState.expandedId = isSame ? null : requestId;
    dashState.pendingAction = isSame ? null : actionId;
    dashState.obsDraft = '';
    dashState.error = '';
    renderDashboardView();
  },
  onCancelQuick() {
    dashState.expandedId = null;
    dashState.pendingAction = null;
    dashState.obsDraft = '';
    dashState.error = '';
    renderDashboardView();
  },
  onDraft(text) {
    dashState.obsDraft = text;
  },
  onAvailabilityDay(offset) {
    dashState.availabilityOffset = offset;
    renderDashboardView();
  },
  onSubmitQuick: submitQuickAction
};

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

function selectRequestInInbox(id) {
  retryManager.clear();
  store.selectRequest(id);
  renderAlert(dom.decisionFeedback, '');
  dom.decisionObservations.value = '';
  refreshInboxUI();
  loadSelectedRequestHistory(id);
}

function refreshInboxUI() {
  const filtered = store.getFilteredRequests();
  renderInboxState(dom.inboxState, { empty: filtered.length === 0 });
  renderInboxList(dom.inboxList, dom.inboxCount, filtered, store, (id) => {
    selectRequestInInbox(id);
    const req = store.getSelectedRequest();
    if (req && typeof history !== 'undefined') {
      history.replaceState(null, '', buildRouteHash({ view: 'inbox', folio: req.request_number }));
    }
  });
  renderRequestDetail(dom, store, (action) => handleActionRequest(action));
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
    renderDashboardDealerFilter();
    refreshInboxUI();
    renderDashboardView();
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

// Contexto de decisión del detalle de la bandeja. El tablero construye el suyo con la
// misma forma para reutilizar validación, idempotencia, confirmación y envío.
function panelDecisionContext() {
  return {
    req: store.getSelectedRequest(),
    observations: dom.decisionObservations.value,
    slotId: dom.decisionSlot.value,
    report: (message, type) => renderAlert(dom.decisionFeedback, message, type),
    onSuccess: () => {
      dom.decisionObservations.value = '';
    }
  };
}

async function executeDecision(action, ctx) {
  const { req } = ctx;
  if (!req || !getActiveSession()) return;
  const epoch = getSessionEpoch();
  const report = ctx.report;

  const validation = validateDecisionInput({
    requestId: req.id,
    action: action.id,
    observations: ctx.observations,
    slotId: ctx.slotId
  });
  if (!validation.ok) {
    report(validation.message, 'error');
    if (ctx.onError) ctx.onError(validation.message);
    return;
  }

  const trace = retryManager.beginOrReuse({
    requestId: req.id,
    action: action.id,
    observations: validation.observations,
    slotId: action.id === 'approve' ? ctx.slotId : '',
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
  if (action.id === 'approve') payload.slot_id = ctx.slotId;

  const retryLabel = trace.isRetry ? ' (reintento con misma clave de idempotencia)' : '';
  report(`Enviando decisión V2.7${retryLabel}...`, 'warning');
  if (ctx.onStart) ctx.onStart();
  try {
    const accessToken = getValidAccessToken();
    const result = await sendAdvisorDecision(config, accessToken, payload);
    if (epoch !== getSessionEpoch()) return;
    retryManager.clear();
    const data = result.data || (result.response && result.response.data ? result.response.data : null);

    if (result.outcome === 'pending_confirmation' && data && data.decision_event_id) {
      const replayNote = result.idempotent_replay ? ' (replay idempotente)' : '';
      report(
        `Autorización registrada (evento ${data.decision_event_id}${replayNote}). Confirmando cita y enviando notificación al cliente...`,
        'warning'
      );
      try {
        const outboxRes = await triggerBookingOutboxWorker(config, accessToken);
        if (epoch !== getSessionEpoch()) return;
        if (outboxRes && Number(outboxRes.processed || 0) >= 1) {
          report(
            `✓ Autorización aplicada y cita confirmada exitosamente (${outboxRes.message_es || 'notificación enviada al cliente'}).`,
            'success'
          );
        } else {
          report(
            `Autorización registrada (evento ${data.decision_event_id}${replayNote}). Puedes usar «Procesar cola» en la barra superior si aún está pendiente.`,
            'success'
          );
        }
      } catch {
        report(
          `Autorización registrada (evento ${data.decision_event_id}${replayNote}). Haz clic en «Procesar cola» en la barra superior para completar la confirmación.`,
          'success'
        );
      }
    } else if (action.id === 'approve' && result.outcome === 'confirmed' && hasVerifiedAppointment(data)) {
      const replayNote = result.response && result.response.idempotent_replay ? ' (replay idempotente sin re-notificar)' : '';
      report(
        `Cita confirmada: código ${data.confirmation_code}${replayNote}.`,
        'success'
      );
    } else {
      const slackNote = result.slack_notification === 'sent'
        ? ' Aviso enviado a Slack; continúa la aprobación allí.'
        : ['failed', 'skipped'].includes(result.slack_notification)
          ? ' El aviso no llegó a Slack. Requiere revisión de la integración; no repitas la decisión.'
          : '';
      report(
        `Decisión registrada (${result.outcome}). La cita no fue confirmada automáticamente.${slackNote}`,
        ['failed', 'skipped'].includes(result.slack_notification) ? 'warning' : 'success'
      );
    }
    if (ctx.onSuccess) ctx.onSuccess();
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
    report(msg, 'error');
    if (ctx.onError) ctx.onError(msg);
  } finally {
    if (ctx.onFinish) ctx.onFinish();
  }
}

function handleActionRequest(action, ctx = panelDecisionContext()) {
  const req = ctx.req;
  if (!req) return;

  const validation = validateDecisionInput({
    requestId: req.id,
    action: action.id,
    observations: ctx.observations,
    slotId: ctx.slotId
  });
  if (!validation.ok) {
    ctx.report(validation.message, 'error');
    if (ctx.onError) ctx.onError(validation.message);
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
    pendingConfirmCallback = () => executeDecision(action, ctx);
    return;
  }

  executeDecision(action, ctx);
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
    applyRoute();
    startDashboardTimer();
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
  history.replaceState(null, '', `${window.location.pathname}${window.location.search}`);
});

window.addEventListener('hashchange', () => applyRoute());

dom.dashDate.addEventListener('change', () => {
  dashState.dateKey = dom.dashDate.value;
  renderDashboardView();
});

dom.dashDealer.addEventListener('change', () => {
  dashState.dealerId = dom.dashDealer.value;
  dashState.dateKey = '';
  renderDashboardView();
});

dom.dashModality.addEventListener('change', () => {
  dashState.modality = dom.dashModality.value;
  renderDashboardView();
});

for (const [el, key] of [
  [dom.filterFolio, 'folio'],
  [dom.filterStatus, 'status'],
  [dom.filterPriority, 'priority'],
  [dom.filterModality, 'modality'],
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
