// Consola de auditoría (página propia, solo admin). Reutiliza la sesión en memoria del Panel
// (auth.js) y lee datos únicamente mediante RPC de Supabase protegidas por is_active_admin().
import { loadPublicConfig, savePublicConfig } from './config.js';
import {
  AuthError, DEFAULT_IDLE_TIMEOUT_MS, clearSession, getActiveSession, signInWithPassword, signOut, startIdleMonitor
} from './auth.js';
import { AuditApiError, fetchEvent, fetchEvents, fetchProfile, fetchSummary, fetchTrace } from './audit-api.js';
import {
  COMPONENTS, DIRECTION_LABELS, PERIODS, buildRange, componentLabel, componentTiles, formatMs,
  parseSection, parseTraceQuery, prettyJson, stateLabel, traceRows
} from './audit-model.js';
import { el, formatDateTime, renderAlert } from './ui.js';

let config = loadPublicConfig();
const $ = (id) => document.getElementById(id);
const state = { period: '24h', component: '', level: '', search: '', selected: null, tab: 'payload_in', lastTraceKey: '' };

function handleError(err) {
  if (err instanceof AuthError) {
    showLogin(err.message);
    return;
  }
  renderAlert($('audit-alert'), err.message || 'Error inesperado en la consola.', 'error');
}

function showLogin(message = '') {
  clearSession();
  $('audit-app').classList.add('hidden');
  $('audit-session').classList.add('hidden');
  $('audit-login').classList.remove('hidden');
  renderAlert($('audit-login-error'), message, message ? 'warning' : 'error');
}

function showApp(profile) {
  $('audit-login').classList.add('hidden');
  $('audit-app').classList.remove('hidden');
  $('audit-session').classList.remove('hidden');
  $('audit-user').textContent = profile.display_name || 'Administrador';
}

// ---------------------------------------------------------------- navegación
function showSection() {
  const section = parseSection(window.location.hash);
  for (const s of ['resumen', 'eventos', 'traza']) {
    $(`view-${s}`).classList.toggle('hidden', s !== section);
    $(`nav-${s}`).classList.toggle('is-active', s === section);
    if (s === section) $(`nav-${s}`).setAttribute('aria-current', 'page');
    else $(`nav-${s}`).removeAttribute('aria-current');
  }
  if (!getActiveSession()) return;
  if (section === 'resumen') loadSummary();
  if (section === 'eventos') loadEvents();
}

// ---------------------------------------------------------------- resumen
async function loadSummary() {
  try {
    const summary = await fetchSummary(config, buildRange(state.period));
    const kpis = [
      ['Eventos', summary.total, 'entradas y salidas'],
      ['Errores', summary.errors, 'nivel error'],
      ['Advertencias', summary.warnings, '4xx y omitidos'],
      ['Solicitudes trazadas', summary.requests_traced, 'con folio'],
      ['Turnos de IA', summary.conversation_turns, 'conversation_turn_logs']
    ];
    $('audit-kpis').replaceChildren(...kpis.map(([label, value, sub]) => {
      const card = el('div', `audit-kpi${label === 'Errores' && value > 0 ? ' is-error' : ''}`);
      card.append(el('strong', '', String(value ?? 0)), el('span', '', label), el('small', '', sub));
      return card;
    }));
    $('audit-tiles').replaceChildren(...componentTiles(summary).map((t) => {
      const btn = el('button', `audit-tile is-${t.state}`);
      btn.type = 'button';
      btn.append(
        el('strong', '', t.label),
        el('span', 'audit-tile-state', stateLabel(t.state)),
        el('span', 'audit-small', t.total ? `${t.total} eventos · ${t.errors} errores · p95 ${formatMs(t.p95)}` : 'sin eventos en el periodo')
      );
      btn.addEventListener('click', () => {
        state.component = t.id;
        $('f-component').value = t.id;
        window.location.hash = '#eventos';
      });
      return btn;
    }));
    const rows = (summary.top_errors || []).map((e) => {
      const tr = el('tr');
      tr.append(el('td', '', componentLabel(e.component)), el('td', 'mono', e.operation), el('td', 'mono', e.http_status ?? '—'),
        el('td', 'mono num', e.n), el('td', 'mono', formatDateTime(e.last_at)));
      tr.addEventListener('click', () => {
        state.component = e.component; state.level = 'error'; state.search = e.operation;
        $('f-component').value = e.component; $('f-level').value = 'error'; $('f-search').value = e.operation;
        window.location.hash = '#eventos';
      });
      return tr;
    });
    if (rows.length === 0) {
      const tr = el('tr'); const td = el('td', 'muted', 'Sin errores en el periodo.'); td.colSpan = 5; tr.append(td); rows.push(tr);
    }
    $('audit-top-errors').replaceChildren(...rows);
    renderAlert($('audit-alert'), '');
  } catch (err) { handleError(err); }
}

// ---------------------------------------------------------------- eventos
async function loadEvents() {
  try {
    const list = await fetchEvents(config, buildRange(state.period), { component: state.component, level: state.level, search: state.search });
    $('audit-count').textContent = `${list.length} eventos · más recientes primero${list.length >= 200 ? ' (máximo 200; afina los filtros)' : ''}`;
    $('audit-events').replaceChildren(...list.map((e) => {
      const li = el('li');
      const btn = el('button', `audit-event is-${e.level}${state.selected === e.id ? ' is-selected' : ''}`);
      btn.type = 'button';
      const head = el('span', 'audit-event-head');
      head.append(el('span', 'mono', formatDateTime(e.occurred_at)), el('span', `audit-chip c-${e.component}`, `${componentLabel(e.component)} · ${DIRECTION_LABELS[e.direction] || e.direction}`));
      if (e.http_status) head.append(el('span', `audit-http h-${String(e.http_status)[0]}`, e.http_status));
      btn.append(head, el('span', 'audit-event-op mono', e.operation),
        el('span', 'audit-small mono', [e.request_number, e.correlation_id, e.duration_ms != null ? formatMs(e.duration_ms) : null].filter(Boolean).join(' · ')));
      btn.addEventListener('click', () => selectEvent(e.id));
      li.append(btn);
      return li;
    }));
    renderAlert($('audit-alert'), '');
  } catch (err) { handleError(err); }
}

async function selectEvent(id) {
  state.selected = id;
  try {
    const ev = await fetchEvent(config, id);
    if (!ev) return;
    state.current = ev;
    $('audit-detail-empty').classList.add('hidden');
    $('audit-detail').classList.remove('hidden');
    $('d-kicker').textContent = `${componentLabel(ev.component)} · ${DIRECTION_LABELS[ev.direction] || ev.direction} · ${ev.level}`;
    $('d-title').textContent = ev.operation;
    const meta = [
      ['Fecha', formatDateTime(ev.occurred_at)], ['HTTP', ev.http_status ?? '—'], ['Duración', formatMs(ev.duration_ms)],
      ['Folio', ev.request_number || '—'], ['correlation_id', ev.correlation_id || '—'], ['Ejecución n8n', ev.n8n_execution_id || '—'],
      ['Actor', ev.actor || '—'], ['Contenido', `${ev.payload_mode}${ev.truncated ? ' · recortado a 64 KB' : ''}`]
    ];
    $('d-meta').replaceChildren(...meta.flatMap(([k, v]) => [el('dt', '', k), el('dd', 'mono', v)]));
    renderTab();
    document.querySelectorAll('.audit-event').forEach((b) => b.classList.remove('is-selected'));
  } catch (err) { handleError(err); }
}

function renderTab() {
  const ev = state.current;
  document.querySelectorAll('.audit-tab').forEach((b) => {
    const active = b.dataset.tab === state.tab;
    b.classList.toggle('is-active', active);
    b.setAttribute('aria-selected', String(active));
  });
  $('d-body').textContent = ev ? prettyJson(ev[state.tab]) : '';
}

// ---------------------------------------------------------------- traza
async function runTrace(query) {
  const q = parseTraceQuery(query);
  if (!q) {
    renderAlert($('audit-alert'), 'Escribe un folio (REQ-…) o un correlation_id válido.', 'warning');
    return;
  }
  try {
    const trace = await fetchTrace(config, q);
    $('trace-result').classList.remove('hidden');
    if (!trace || !trace.found) {
      $('trace-head').textContent = `Sin resultados para «${query}». Revisa el folio o el correlation_id.`;
      $('trace-list').replaceChildren();
      return;
    }
    const rows = traceRows(trace);
    $('trace-head').textContent = `${trace.request_number || 'Sin folio'} · ${rows.length} eventos · correlation_id: ${(trace.correlation_ids || []).join(', ') || '—'}`;
    $('trace-list').replaceChildren(...rows.map((r) => {
      const li = el('li', `audit-trace-item is-${r.level}`);
      const head = el('div', 'audit-event-head');
      head.append(el('span', 'mono', formatDateTime(r.at)), el('span', `audit-chip c-${r.componentId}`, `${r.component} · ${r.direction}`), el('span', 'audit-small', r.source));
      li.append(head, el('strong', 'mono', r.title));
      if (r.detail) li.append(el('span', 'audit-small mono', r.detail));
      if (r.isAudit) {
        const open = el('button', 'btn btn-secondary audit-mini', 'Ver entrada y salida');
        open.type = 'button';
        open.addEventListener('click', () => { window.location.hash = '#eventos'; selectEvent(r.refId); });
        li.append(open);
      }
      return li;
    }));
    renderAlert($('audit-alert'), '');
  } catch (err) { handleError(err); }
}

// ---------------------------------------------------------------- arranque
function setupControls() {
  $('audit-period').replaceChildren(...PERIODS.map((p) => { const o = el('option', '', p.label); o.value = p.id; return o; }));
  $('audit-period').value = state.period;
  $('f-component').replaceChildren(el('option', '', 'Todos'), ...COMPONENTS.map((c) => { const o = el('option', '', c.label); o.value = c.id; return o; }));
  $('f-component').firstChild.value = '';
  $('audit-period').addEventListener('change', (e) => { state.period = e.target.value; showSection(); });
  $('audit-filters').addEventListener('submit', (e) => {
    e.preventDefault();
    state.component = $('f-component').value; state.level = $('f-level').value; state.search = $('f-search').value;
    loadEvents();
  });
  document.querySelectorAll('.audit-tab').forEach((b) => b.addEventListener('click', () => { state.tab = b.dataset.tab; renderTab(); }));
  $('d-trace').addEventListener('click', () => {
    const ev = state.current;
    const key = (ev && (ev.request_number || ev.correlation_id)) || '';
    $('trace-q').value = key;
    window.location.hash = '#traza';
    if (key) runTrace(key);
  });
  $('d-copy').addEventListener('click', async () => {
    const text = $('d-body').textContent;
    try { await navigator.clipboard.writeText(text); renderAlert($('audit-alert'), 'Contenido copiado.', 'success'); }
    catch { window.getSelection().selectAllChildren($('d-body')); }
  });
  $('trace-form').addEventListener('submit', (e) => { e.preventDefault(); runTrace($('trace-q').value); });
  $('audit-refresh').addEventListener('click', () => showSection());
  $('audit-logout').addEventListener('click', async () => { await signOut(config); showLogin(''); });
  window.addEventListener('hashchange', showSection);

  $('audit-cfg-url').value = config.supabaseUrl;
  $('audit-cfg-anon').value = config.supabaseAnonKey;
  const host = window.location.hostname;
  if (host !== '127.0.0.1' && host !== 'localhost') $('audit-config').classList.add('hidden');
  if (!config.supabaseAnonKey) $('audit-config').open = true;

  $('audit-login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    config = savePublicConfig({ ...config, supabaseUrl: $('audit-cfg-url').value, supabaseAnonKey: $('audit-cfg-anon').value });
    $('audit-login-btn').disabled = true;
    renderAlert($('audit-login-error'), '');
    try {
      await signInWithPassword(config, $('audit-email').value, $('audit-password').value);
      $('audit-password').value = '';
      const profile = await fetchProfile(config);
      if (!profile || !profile.is_active || profile.role !== 'admin') {
        await signOut(config);
        throw new AuditApiError('Tu cuenta no tiene rol admin activo. Pide acceso a un administrador.', 403, 'ADMIN_REQUIRED');
      }
      startIdleMonitor({ timeoutMs: DEFAULT_IDLE_TIMEOUT_MS, onTimeout: () => showLogin('Sesión cerrada tras 15 minutos de inactividad.') });
      showApp(profile);
      showSection();
    } catch (err) {
      showLogin(err.message || 'No se pudo iniciar sesión.');
    } finally {
      $('audit-login-btn').disabled = false;
    }
  });
}

setupControls();
showLogin('');
