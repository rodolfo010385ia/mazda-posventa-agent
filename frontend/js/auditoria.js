// Consola de auditoría (página propia, solo admin). Reutiliza la sesión en memoria del Panel
// (auth.js) y lee datos únicamente mediante RPC de Supabase protegidas por is_active_admin().
import { loadPublicConfig, savePublicConfig } from './config.js';
import {
  AuthError, DEFAULT_IDLE_TIMEOUT_MS, clearSession, getActiveSession, signInWithPassword, signOut, startIdleMonitor
} from './auth.js';
import {
  AuditApiError, fetchAgentRuns, fetchConversation, fetchConversationList, fetchEvent, fetchEvents, fetchFindings, fetchKpis,
  fetchProfile, fetchSummary, fetchTimeseries, fetchTrace, runFindingRules, setFindingStatus
} from './audit-api.js';
import { CHARTS, ORIGIN_LABELS, agentRunRows, bucketFor, chartModel, kpiSections } from './monitoring-model.js';
import {
  COMPONENTS, DIRECTION_LABELS, FINDING_STATUS_LABELS, PERIODS, SECTIONS, buildRange, componentLabel, componentTiles,
  conversationItems, findingCounts, findingEvidence, flowNodes, formatMs, geminiStats, parseSection, parseTraceQuery,
  prettyJson, stateLabel, traceRows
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
  for (const s of SECTIONS) {
    $(`view-${s}`).classList.toggle('hidden', s !== section);
    $(`nav-${s}`).classList.toggle('is-active', s === section);
    if (s === section) $(`nav-${s}`).setAttribute('aria-current', 'page');
    else $(`nav-${s}`).removeAttribute('aria-current');
  }
  if (!getActiveSession()) return;
  if (section === 'resumen') loadSummary();
  if (section === 'monitoreo') loadMonitoring();
  if (section === 'eventos') loadEvents();
  if (section === 'conversaciones') loadConversations();
  if (section === 'flujos') loadFlows();
  if (section === 'gemini') loadGemini();
  if (section === 'hallazgos') loadFindings();
}

// ---------------------------------------------------------------- hallazgos
async function loadFindings() {
  try {
    const [all, list] = await Promise.all([fetchFindings(config, null), fetchFindings(config, $('h-status').value || null)]);
    const c = findingCounts(all);
    const kpis = [['Abiertos', c.open, c.open > 0], ['Abiertos de severidad alta', c.high, c.high > 0], ['Revisados', c.reviewed, false], ['Total registrados', c.total, false]];
    $('h-kpis').replaceChildren(...kpis.map(([label, value, alert]) => {
      const card = el('div', `audit-kpi${alert ? ' is-error' : ''}`); card.append(el('strong', '', String(value)), el('span', '', label)); return card;
    }));
    if (!list.length) {
      $('h-list').replaceChildren(el('li', 'muted', 'Sin hallazgos en este estado.'));
      return;
    }
    $('h-list').replaceChildren(...list.map(renderFinding));
    renderAlert($('audit-alert'), '');
  } catch (err) { handleError(err); }
}

function renderFinding(f) {
  const li = el('li', `audit-finding sev-${f.severity}${f.status !== 'abierto' ? ' is-closed' : ''}`);
  const head = el('div', 'audit-finding-head');
  head.append(el('strong', '', f.title), el('span', `audit-sev sev-${f.severity}`, `${f.severity} · ${FINDING_STATUS_LABELS[f.status] || f.status}`));
  li.append(head);
  if (f.detail) li.append(el('span', 'mono audit-small', f.detail));
  const origin = f.origin === 'agente' ? 'agente' : 'regla';
  li.append(el('span', `audit-origin is-${origin}`, ORIGIN_LABELS[origin]));
  li.append(el('span', 'audit-small', `${f.occurrences} ocurrencia(s) en la ventana · primera ${formatDateTime(f.first_seen)} · última ${formatDateTime(f.last_seen)} · ${origin === 'agente' ? 'agente de monitoreo' : `regla ${f.rule_code}`}`));
  if (f.recommendation) li.append(el('p', '', `Mejora sugerida: ${f.recommendation}`));
  const links = findingEvidence(f);
  if (links.length) {
    const box = el('div', 'audit-links');
    links.forEach((l) => {
      const b = el('button', 'audit-link', l.label); b.type = 'button';
      b.addEventListener('click', () => openEvidence(l));
      box.append(b);
    });
    li.append(box);
  }
  if (f.status_note) li.append(el('span', 'audit-small muted', `Nota: ${f.status_note}`));
  const note = el('textarea'); note.rows = 2; note.maxLength = 500; note.placeholder = 'Nota de revisión (opcional): qué se hizo o por qué se descarta';
  note.setAttribute('aria-label', `Nota para ${f.title}`);
  const actions = el('div', 'actions-bar');
  const options = f.status === 'abierto' ? [['revisado', 'Marcar revisado'], ['descartado', 'Descartar']] : [['abierto', 'Reabrir']];
  options.forEach(([status, label]) => {
    const b = el('button', `btn ${status === 'descartado' ? 'btn-outline' : 'btn-secondary'}`, label); b.type = 'button';
    b.addEventListener('click', async () => {
      try {
        await setFindingStatus(config, f.id, status, note.value);
        renderAlert($('audit-alert'), `Hallazgo actualizado: ${FINDING_STATUS_LABELS[status]}.`, 'success');
        loadFindings();
      } catch (err) { handleError(err); }
    });
    actions.append(b);
  });
  li.append(note, actions);
  return li;
}

function openEvidence(link) {
  if (link.type === 'traza') { $('trace-q').value = link.value; window.location.hash = '#traza'; runTrace(link.value); return; }
  if (link.type === 'evento') { window.location.hash = '#eventos'; selectEvent(link.value); return; }
  if (link.type === 'flujo') { $('f-search').value = ''; window.location.hash = '#flujos'; return; }
  window.location.hash = '#eventos';
}

// ---------------------------------------------------------------- listas simples reutilizables
function listButton(lines, onClick, level = 'info') {
  const li = el('li');
  const btn = el('button', `audit-event is-${level}`);
  btn.type = 'button';
  lines.forEach(([cls, text]) => btn.append(el('span', cls, text)));
  btn.addEventListener('click', () => {
    btn.closest('ul').querySelectorAll('.audit-event').forEach((b) => b.classList.remove('is-selected'));
    btn.classList.add('is-selected');
    onClick();
  });
  li.append(btn);
  return li;
}

function stepDetails(item) {
  const box = el('details', `audit-step c-${item.component}${item.level === 'error' ? ' is-error' : ''}`);
  const summary = el('summary', '', `${componentLabel(item.component)} · ${item.operation}` +
    (item.durationMs != null ? ` · ${formatMs(item.durationMs)}` : '') + (item.tokens ? ` · ${item.tokens} tokens` : ''));
  box.append(summary);
  if (item.payloadIn != null) { box.append(el('div', 'audit-small', 'Entrada')); const pre = el('pre', 'audit-pre'); pre.textContent = prettyJson(item.payloadIn); box.append(pre); }
  if (item.payloadOut != null) { box.append(el('div', 'audit-small', 'Salida')); const pre = el('pre', 'audit-pre'); pre.textContent = prettyJson(item.payloadOut); box.append(pre); }
  return box;
}

// ---------------------------------------------------------------- conversaciones
async function loadConversations() {
  try {
    const list = await fetchConversationList(config, buildRange(state.period));
    $('conv-count').textContent = `${list.length} conversaciones (Telegram y Web) · más recientes primero`;
    $('conv-list').replaceChildren(...list.map((c) => listButton([
      ['audit-event-head', `${formatDateTime(c.started_at)} · ${componentLabel(c.channel || 'web')}${c.request_number ? ' · ' + c.request_number : ''}`],
      ['audit-event-op', c.inbound_text || '(sin texto del cliente)'],
      ['audit-small mono', `${c.gemini_calls} llamadas a Gemini · ${c.tool_calls} herramientas · ${c.total_tokens || 0} tokens${c.errors ? ` · ${c.errors} errores` : ''}`]
    ], () => openConversation(c.correlation_id), c.errors > 0 ? 'error' : 'info')));
    renderAlert($('audit-alert'), '');
  } catch (err) { handleError(err); }
}

async function openConversation(correlationId) {
  try {
    const items = conversationItems(await fetchConversation(config, correlationId));
    $('conv-empty').classList.add('hidden');
    $('conv-detail').classList.remove('hidden');
    const folio = (items.find((i) => i.requestNumber) || {}).requestNumber;
    $('conv-head').textContent = `${correlationId}${folio ? ' · ' + folio : ''} · ${items.length} eventos`;
    $('conv-items').replaceChildren(...items.map((it) => {
      const li = el('li', `audit-chat-item is-${it.kind}`);
      if (it.kind === 'step') {
        li.append(stepDetails(it));
      } else {
        li.append(el('div', 'audit-bubble', it.text || '(sin texto)'));
        li.append(el('span', 'audit-small mono', `${formatDateTime(it.at)} · ${it.kind === 'client' ? 'cliente' : 'bot'} · ${componentLabel(it.component)}`));
      }
      return li;
    }));
  } catch (err) { handleError(err); }
}

// ---------------------------------------------------------------- flujos n8n
async function loadFlows() {
  try {
    const list = await fetchEvents(config, buildRange(state.period), { component: 'n8n', search: 'flujo:' });
    $('flow-count').textContent = `${list.length} ejecuciones · más recientes primero`;
    $('flow-list').replaceChildren(...list.map((e) => listButton([
      ['audit-event-head', `${formatDateTime(e.occurred_at)} · ejecución #${e.n8n_execution_id || '—'}${e.request_number ? ' · ' + e.request_number : ''}`],
      ['audit-event-op mono', e.operation.replace('flujo: ', '')],
      ['audit-small mono', `${formatMs(e.duration_ms)}${e.level === 'error' ? ' · con error' : ''}`]
    ], () => openFlow(e.id), e.level)));
  } catch (err) { handleError(err); }
}

async function openFlow(id) {
  try {
    const ev = await fetchEvent(config, id);
    const nodes = flowNodes(ev);
    $('flow-empty').classList.add('hidden');
    $('flow-detail').classList.remove('hidden');
    $('flow-head').textContent = `#${ev.n8n_execution_id} · ${ev.operation.replace('flujo: ', '')} · ${formatMs(ev.duration_ms)} · ${nodes.length} nodos`;
    $('flow-nodes').replaceChildren(...nodes.map((n) => {
      const li = el('li', `audit-node${n.state === 'error' ? ' is-error' : ''}`);
      const name = el('span', '', `${n.name}${n.run ? ` (#${n.run + 1})` : ''}`);
      if (n.error) name.append(el('span', 'audit-small mono', ` — ${n.error}`));
      const bar = el('span', 'audit-node-bar'); const fill = el('span'); fill.style.width = `${n.pct}%`; bar.append(fill);
      li.append(name, bar, el('span', 'mono num', formatMs(n.ms)));
      return li;
    }));
  } catch (err) { handleError(err); }
}

// ---------------------------------------------------------------- Gemini
async function loadGemini() {
  try {
    const range = buildRange(state.period);
    const [convs, summary, calls] = await Promise.all([
      fetchConversationList(config, range, 300), fetchSummary(config, range),
      fetchEvents(config, range, { component: 'gemini', search: 'gemini.generate' })
    ]);
    const st = geminiStats(convs);
    const comp = (summary.components || []).find((c) => c.component === 'gemini') || {};
    const kpis = [['Llamadas a Gemini', st.calls], ['Herramientas usadas', st.tools], ['Tokens', st.tokens.toLocaleString('es-MX')],
      ['p95 por llamada', formatMs(comp.p95_ms)], ['Conversaciones con error', st.withErrors]];
    $('gemini-kpis').replaceChildren(...kpis.map(([label, value]) => {
      const card = el('div', 'audit-kpi'); card.append(el('strong', '', String(value)), el('span', '', label)); return card;
    }));
    $('gemini-count').textContent = `${calls.length} llamadas · más recientes primero`;
    $('gemini-list').replaceChildren(...calls.map((e) => listButton([
      ['audit-event-head', `${formatDateTime(e.occurred_at)} · ejecución #${e.n8n_execution_id || '—'}`],
      ['audit-event-op mono', e.operation],
      ['audit-small mono', `${formatMs(e.duration_ms)}${e.correlation_id ? ' · ' + e.correlation_id : ''}`]
    ], () => openGemini(e.id), e.level)));
  } catch (err) { handleError(err); }
}

async function openGemini(id) {
  try {
    const ev = await fetchEvent(config, id);
    const m = ev.metadata || {};
    $('gemini-empty').classList.add('hidden');
    $('gemini-detail').classList.remove('hidden');
    $('gemini-head').textContent = `${m.modelo || 'modelo'} · llamada ${m.llamada || 1} · ${formatMs(ev.duration_ms)} · tokens ${m.prompt_tokens ?? '—'} entrada / ${m.completion_tokens ?? '—'} salida`;
    const msgs = ev.payload_in && Array.isArray(ev.payload_in.messages) ? ev.payload_in.messages.join('\n\n────────\n\n') : prettyJson(ev.payload_in);
    $('gemini-in').textContent = msgs;
    $('gemini-out').textContent = prettyJson(ev.payload_out);
  } catch (err) { handleError(err); }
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
    try {
      const fc = findingCounts(await fetchFindings(config, 'abierto'));
      kpis.push(['Hallazgos abiertos', fc.open, `${fc.high} de severidad alta`]);
    } catch { /* la sección de hallazgos informa sus propios errores */ }
    $('audit-kpis').replaceChildren(...kpis.map(([label, value, sub]) => {
      const card = el('div', `audit-kpi${(label === 'Errores' || label === 'Hallazgos abiertos') && value > 0 ? ' is-error' : ''}`);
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

// ---------------------------------------------------------------- monitoreo y KPI
const SVG_NS = 'http://www.w3.org/2000/svg';

function renderChart(def, series) {
  const model = chartModel(series, def.keys, { width: 600, height: 120 });
  const box = el('figure', 'm-chart');
  const head = el('figcaption', 'm-chart-head');
  head.append(el('strong', '', def.title), el('span', 'audit-small muted', `máximo ${def.format(model.max)} por intervalo`));
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${model.width} ${model.height}`);
  svg.setAttribute('class', 'm-chart-svg');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', `${def.title}: ${model.buckets} intervalos, máximo ${def.format(model.max)}`);
  for (const b of model.bars) {
    const rect = document.createElementNS(SVG_NS, 'rect');
    rect.setAttribute('x', b.x); rect.setAttribute('y', b.y); rect.setAttribute('width', b.w); rect.setAttribute('height', b.h);
    rect.setAttribute('class', `m-bar m-bar-${def.id}-${b.series}`);
    const tip = document.createElementNS(SVG_NS, 'title');
    tip.textContent = `${formatDateTime(b.at)} · ${def.labels[b.series]}: ${def.format(b.value)}`;
    rect.append(tip);
    svg.append(rect);
  }
  const legend = el('div', 'm-legend');
  def.labels.forEach((label, i) => { const item = el('span', `m-legend-item m-bar-${def.id}-${i}`, label); legend.append(item); });
  box.append(head, svg, legend);
  if (!model.bars.length) box.append(el('span', 'audit-small muted', 'Sin datos en el periodo.'));
  return box;
}

async function loadMonitoring() {
  try {
    const range = buildRange(state.period);
    const bucket = bucketFor(state.period);
    const [kpis, series, runs] = await Promise.all([
      fetchKpis(config, range), fetchTimeseries(config, range, bucket), fetchAgentRuns(config, 20)
    ]);
    $('m-sections').replaceChildren(...kpiSections(kpis).map((sec) => {
      const wrap = el('div', 'card m-section');
      wrap.append(el('h3', 'audit-subtitle', sec.title), el('p', 'muted audit-small', sec.help));
      const grid = el('div', 'audit-kpis');
      grid.append(...sec.cards.map((c) => {
        const k = el('div', `audit-kpi${c.alert ? ' is-error' : ''}`);
        k.append(el('strong', '', c.value), el('span', '', c.label), el('small', '', c.sub));
        return k;
      }));
      wrap.append(grid);
      return wrap;
    }));
    const list = Array.isArray(series) ? series : [];
    $('m-trend-note').textContent = `${list.length} intervalos por ${bucket === 'hour' ? 'hora' : 'día'}${list.length ? ` · desde ${formatDateTime(list[0].desde)}` : ''}`;
    $('m-charts').replaceChildren(...CHARTS.map((def) => renderChart(def, list)));
    const rows = agentRunRows(runs).map((r) => {
      const tr = el('tr');
      tr.append(el('td', 'mono', formatDateTime(r.at)), el('td', `audit-run is-${r.status}`, r.statusLabel), el('td', 'mono', r.model),
        el('td', 'mono num', r.findings), el('td', 'mono num', r.tokens), el('td', 'audit-small', r.error));
      return tr;
    });
    if (!rows.length) {
      const tr = el('tr'); const td = el('td', 'muted', 'Sin ejecuciones todavía. Se activa con MONITORING_AGENT_ENABLED=1 y GEMINI_API_KEY en la configuración del worker.');
      td.colSpan = 6; tr.append(td); rows.push(tr);
    }
    $('m-runs').replaceChildren(...rows);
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
  $('h-status').addEventListener('change', () => loadFindings());
  $('h-run').addEventListener('click', async () => {
    try {
      const n = await runFindingRules(config, 24);
      renderAlert($('audit-alert'), `Reglas ejecutadas: ${n} hallazgo(s) actualizados en las últimas 24 h.`, 'success');
      loadFindings();
    } catch (err) { handleError(err); }
  });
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
