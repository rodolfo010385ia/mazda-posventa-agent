// Render del Tablero Operativo HOTL. Solo construye DOM con textContent (sin innerHTML
// de datos) y delega navegación y decisiones a los callbacks recibidos desde main.js.
import {
  EXCEPTION_LABELS,
  QUEUE_FILTERS,
  POST_CUTOFF_HOUR,
  filterQueue,
  formatHoursLeft
} from './dashboard.js';
import { STATUS_LABELS_ES, getAllowedActionsForRequest } from './validators.js';
import { el, formatCustomerSafe, formatDateTime, formatTimeOnly, getStatusBadgeClass } from './ui.js';

const QUICK_ACTIONS = ['escalate_safety', 'reject'];
const QUICK_ACTION_LABELS = {
  escalate_safety: { open: 'Escalar', confirm: 'Escalar con observaciones', variant: 'btn-warning' },
  reject: { open: 'Rechazar', confirm: 'Rechazar con observaciones', variant: 'btn-danger' }
};
const SERVICE_TYPE_LABELS = { preventive: 'Preventivo', corrective: 'Correctivo' };
const SLOT_STATE_LEGEND = [
  { state: 'free', label: 'Libre' },
  { state: 'partial', label: 'Parcialmente libre' },
  { state: 'held', label: 'Apartado sin confirmar' },
  { state: 'full', label: 'Lleno (confirmado)' },
  { state: 'past', label: 'Pasado' }
];

function slotStateText(c) {
  switch (c.state) {
    case 'past': return 'Pasado';
    case 'free': return `${c.free}/${c.capacity} libres`;
    case 'partial': return `${c.free}/${c.capacity} libres`;
    case 'held': return c.held === 1 ? '1 apartado' : `${c.held} apartados`;
    default: return 'Lleno';
  }
}
export const MIN_OBSERVATION_LENGTH = 10;
const AVAILABILITY_DAYS = [
  { offset: 0, label: 'Día elegido' },
  { offset: 1, label: '+1 día' },
  { offset: 2, label: '+2 días' }
];

function formatClock(iso, timeZone) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  try {
    return d.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone });
  } catch {
    return d.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  }
}

function formatDayLabel(dateKey) {
  const [y, m, d] = String(dateKey).split('-').map(Number);
  if (!y || !m || !d) return dateKey;
  return new Date(Date.UTC(y, m - 1, d, 12)).toLocaleDateString('es-MX', {
    weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC'
  });
}

function chipClassFor(reason) {
  if (reason === 'burned') return 'hotl-chip is-burned';
  if (reason === 'about_to_burn') return 'hotl-chip is-warning';
  if (reason === 'safety' || reason === 'safety_brakes') return 'hotl-chip is-safety';
  return 'hotl-chip is-exception';
}

function formatPercent(ratio) {
  if (ratio === null || ratio === undefined) return '—';
  return `${Math.round(ratio * 100)}%`;
}

function kpiCard({ label, value, sub, tone = '', pill = '' }) {
  const card = el('article', `hotl-kpi${tone ? ` is-${tone}` : ''}`);
  card.appendChild(el('h3', 'hotl-kpi-label', label));
  card.appendChild(el('p', 'hotl-kpi-value', value));
  if (sub) card.appendChild(el('p', 'hotl-kpi-sub', sub));
  if (pill) card.appendChild(el('span', 'hotl-kpi-pill', pill));
  return card;
}

function renderKpis(container, model) {
  const k = model.kpis;
  container.replaceChildren();
  const share = k.confirmedTotal > 0 ? ` · ${Math.round((k.citasA / k.confirmedTotal) * 100)}% de ${k.confirmedTotal} confirmadas` : ' · sin citas confirmadas';
  container.appendChild(kpiCard({
    label: 'Citas preventivas confirmadas sin alerta crítica',
    value: String(k.citasA),
    sub: `Nivel 1 (HOTL)${share}`
  }));

  const exceptionPill = k.exceptionsBurned > 0
    ? 'Contactar quemadas primero'
    : (k.exceptionsSafety > 0 ? 'Atender seguridad primero' : '');
  container.appendChild(kpiCard({
    label: 'Excepciones pendientes HOTL',
    value: String(k.exceptions),
    sub: `${k.exceptionsBurned} quemadas · ${k.exceptionsSafety} de seguridad · ${k.exceptionsOther} por duración o saturación`,
    tone: k.exceptions > 0 ? 'alert' : '',
    pill: exceptionPill
  }));

  const occTone = k.occupancyAlert === 'saturation' ? 'saturation' : (k.occupancyAlert === 'underuse' ? 'underuse' : '');
  const occCard = kpiCard({
    label: 'Ocupación de bahías',
    value: formatPercent(k.occupancy),
    sub: k.occupancy === null
      ? 'Sin espacios publicados para el día'
      : k.occupancyAlert === 'saturation'
        ? 'Saturación: sobre 95%'
        : k.occupancyAlert === 'underuse' ? 'Subutilización: bajo 50%' : 'Dentro del rango 50%–95%',
    tone: occTone
  });
  const bar = el('div', 'hotl-meter');
  bar.setAttribute('role', 'meter');
  bar.setAttribute('aria-label', 'Ocupación de bahías');
  bar.setAttribute('aria-valuemin', '0');
  bar.setAttribute('aria-valuemax', '100');
  bar.setAttribute('aria-valuenow', String(k.occupancy === null ? 0 : Math.round(k.occupancy * 100)));
  const fill = el('span', 'hotl-meter-fill');
  fill.style.width = `${Math.min(100, Math.round((k.occupancy || 0) * 100))}%`;
  bar.appendChild(fill);
  bar.appendChild(el('span', 'hotl-meter-mark is-low'));
  bar.appendChild(el('span', 'hotl-meter-mark is-high'));
  occCard.appendChild(bar);
  container.appendChild(occCard);

  container.appendChild(kpiCard({
    label: `Rechazos post-${POST_CUTOFF_HOUR - 12} PM`,
    value: String(k.rejectsPostCutoff),
    sub: 'Meta: 0. Después de esa hora el cliente ya no puede reagendar el mismo día',
    tone: k.rejectsPostCutoff > 0 ? 'alert' : ''
  }));
}

function renderFilters(container, model, state, handlers) {
  container.replaceChildren();
  for (const f of QUEUE_FILTERS) {
    const count = filterQueue(model, f.id).length;
    const btn = el('button', `hotl-filter${state.filter === f.id ? ' is-active' : ''}`, `${f.label} (${count})`);
    btn.type = 'button';
    btn.setAttribute('aria-pressed', String(state.filter === f.id));
    btn.addEventListener('click', () => handlers.onFilter(f.id));
    container.appendChild(btn);
  }
}

function renderQuickActionForm(item, state, handlers) {
  const meta = QUICK_ACTION_LABELS[state.pendingAction];
  const form = el('div', 'hotl-quick-form');
  const id = `hotl-obs-${item.id}`;
  const label = el('label', '', `Observaciones obligatorias (mínimo ${MIN_OBSERVATION_LENGTH} caracteres)`);
  label.htmlFor = id;
  const textarea = el('textarea');
  textarea.id = id;
  textarea.rows = 3;
  textarea.maxLength = 500;
  textarea.placeholder = state.pendingAction === 'reject'
    ? 'Motivo del rechazo que verá el equipo y quedará en la auditoría...'
    : 'Motivo del escalamiento y qué debe revisar la persona responsable...';
  textarea.value = state.obsDraft || '';
  textarea.addEventListener('input', () => handlers.onDraft(textarea.value));
  form.appendChild(label);
  form.appendChild(textarea);
  if (state.error) {
    const err = el('div', 'alert alert-error', state.error);
    err.setAttribute('role', 'alert');
    form.appendChild(err);
  }
  const bar = el('div', 'actions-bar');
  const confirm = el('button', `btn ${meta.variant}`, meta.confirm);
  confirm.type = 'button';
  confirm.disabled = Boolean(state.busy);
  confirm.addEventListener('click', () => handlers.onSubmitQuick(item, state.pendingAction, textarea.value));
  const cancel = el('button', 'btn btn-secondary', 'Cancelar');
  cancel.type = 'button';
  cancel.addEventListener('click', () => handlers.onCancelQuick());
  bar.appendChild(confirm);
  bar.appendChild(cancel);
  form.appendChild(bar);
  queueMicrotask(() => {
    if (document.activeElement === document.body) textarea.focus();
  });
  return form;
}

function renderQueueItem(item, ctx) {
  const { state, handlers, advisorRole, store, decided } = ctx;
  const req = item.request;
  const isOpen = state.expandedId === item.id;
  const edge = item.burned ? 'is-burned' : item.critical ? 'is-critical' : item.hasException ? 'is-exception' : '';
  const li = el('li', `hotl-row ${edge}${isOpen ? ' is-open' : ''}`);

  const head = el('div', 'hotl-row-head');
  const titleBox = el('div', 'hotl-row-title');
  const folioBtn = el('button', 'hotl-folio-link folio-code', item.folio);
  folioBtn.type = 'button';
  folioBtn.title = 'Abrir el detalle en la bandeja';
  folioBtn.addEventListener('click', () => handlers.onOpenDetail(item.folio));
  titleBox.appendChild(folioBtn);
  titleBox.appendChild(el('span', getStatusBadgeClass(item.status), STATUS_LABELS_ES[item.status] || item.status));
  if (decided) titleBox.appendChild(el('span', 'badge badge-confirmed', decided));
  head.appendChild(titleBox);
  if (item.hoursLeft !== undefined) {
    head.appendChild(el('span', `hotl-time${item.burned ? ' is-burned' : item.aboutToBurn ? ' is-warning' : ''}`, formatHoursLeft(item.hoursLeft)));
  }
  li.appendChild(head);

  const vehicle = req.vehicles ? `${req.vehicles.model} (${req.vehicles.model_year})` : 'Vehículo sin detalle';
  const serviceName = item.service ? item.service.name : (SERVICE_TYPE_LABELS[item.serviceType] || 'Servicio');
  li.appendChild(el('div', 'inbox-item-meta', `${formatCustomerSafe(req.customers)} · ${vehicle} · ${serviceName} · ${req.channel || 'canal'}`));
  if (item.slotStart) {
    li.appendChild(el('div', 'inbox-item-meta', `Horario apartado: ${formatDateTime(item.slotStart)}${item.slotEnd ? ` – ${formatTimeOnly(item.slotEnd)}` : ''}`));
  }

  if (Array.isArray(item.reasons)) {
    const chips = el('div', 'hotl-chips');
    const reasons = item.aboutToBurn ? [...item.reasons, 'about_to_burn'] : item.reasons;
    if (reasons.length === 0) chips.appendChild(el('span', 'hotl-chip', EXCEPTION_LABELS.standard));
    for (const r of reasons) chips.appendChild(el('span', chipClassFor(r), EXCEPTION_LABELS[r] || r));
    li.appendChild(chips);
  }

  const actions = el('div', 'actions-bar');
  const detailBtn = el('button', 'btn btn-primary', item.burned ? 'Atender en el detalle' : 'Ver detalle');
  detailBtn.type = 'button';
  detailBtn.addEventListener('click', () => handlers.onOpenDetail(item.folio));
  actions.appendChild(detailBtn);

  if (item.reasons && !decided) {
    const hasAppt = Boolean(store.getConfirmedAppointmentForRequest(item.id));
    const allowed = getAllowedActionsForRequest(req, advisorRole, hasAppt).map((a) => a.id);
    for (const actionId of QUICK_ACTIONS) {
      if (!allowed.includes(actionId)) continue;
      const meta = QUICK_ACTION_LABELS[actionId];
      const active = isOpen && state.pendingAction === actionId;
      const btn = el('button', `btn ${active ? meta.variant : 'btn-secondary'}`, meta.open);
      btn.type = 'button';
      btn.setAttribute('aria-expanded', String(active));
      btn.addEventListener('click', () => handlers.onOpenQuick(item.id, actionId));
      actions.appendChild(btn);
    }
    if (req.is_safety_critical && advisorRole !== 'admin') {
      actions.appendChild(el('span', 'muted hotl-note', 'Caso crítico: solo un rol admin puede autorizarlo o rechazarlo.'));
    }
  }
  li.appendChild(actions);

  if (item.burned) {
    li.appendChild(el('p', 'hotl-note', 'El horario ya pasó sin decisión del asesor. Contacta al cliente para acordar otra fecha y registra el resultado en el detalle.'));
  }

  if (isOpen && state.pendingAction) {
    li.appendChild(renderQuickActionForm(item, state, handlers));
  }
  return li;
}

function renderQueue(listEl, emptyEl, model, state, handlers, store, advisorRole) {
  listEl.replaceChildren();
  const items = filterQueue(model, state.filter, state.modality);
  emptyEl.classList.toggle('hidden', items.length > 0);
  emptyEl.textContent = state.filter === 'resolved_today'
    ? 'Sin solicitudes resueltas por un asesor en el día seleccionado.'
    : 'Sin solicitudes en esta vista.';
  for (const item of items) {
    const decided = state.decided[item.id] || '';
    listEl.appendChild(renderQueueItem(item, { state, handlers, advisorRole, store, decided }));
  }
}

function renderBurnedPanel(container, model, handlers) {
  container.replaceChildren();
  const stats = el('div', 'hotl-stats');
  const stat = (value, label, tone = '') => {
    const box = el('div', `hotl-stat${tone ? ` is-${tone}` : ''}`);
    box.appendChild(el('strong', '', String(value)));
    box.appendChild(el('span', '', label));
    return box;
  };
  stats.appendChild(stat(model.burned.length, 'Por contactar', model.burned.length > 0 ? 'burned' : ''));
  stats.appendChild(stat(model.aboutToBurn.length, 'Por quemarse (< 24 h)', model.aboutToBurn.length > 0 ? 'warning' : ''));
  const weekly = model.weekly || { available: false };
  stats.appendChild(stat(weekly.available ? weekly.burned : '—', 'Registradas · 7 días', weekly.burned > 0 ? 'burned' : ''));
  stats.appendChild(stat(
    weekly.available && weekly.rate !== null ? `${Math.round(weekly.rate * 100)}%` : '—',
    'Tasa semanal registrada',
    weekly.rate > 0 ? 'warning' : ''
  ));
  container.appendChild(stats);
  container.appendChild(el('p', 'muted hotl-note', weekly.available
    ? `Medido en BD: ${weekly.burned} quemada(s) de ${weekly.waiting} solicitud(es) que esperaron al asesor en 7 días.`
    : 'Sin eventos registrados disponibles (requiere la migración 026); se muestran solo las quemadas inferidas.'));

  const section = (title, items, emptyText) => {
    container.appendChild(el('h4', 'hotl-subtitle', title));
    if (items.length === 0) {
      container.appendChild(el('p', 'muted', emptyText));
      return;
    }
    const ul = el('ul', 'hotl-mini-list');
    for (const item of items) {
      const li = el('li', 'hotl-mini-item');
      const info = el('div');
      info.appendChild(el('span', 'folio-code', item.folio));
      info.appendChild(el('div', 'inbox-item-meta', `${formatCustomerSafe(item.request.customers)} · ${formatHoursLeft(item.hoursLeft)}`));
      li.appendChild(info);
      const btn = el('button', 'btn btn-secondary', 'Atender');
      btn.type = 'button';
      btn.addEventListener('click', () => handlers.onOpenDetail(item.folio));
      li.appendChild(btn);
      ul.appendChild(li);
    }
    container.appendChild(ul);
  };
  section('Quemadas sin resolver', model.burned, 'Sin respuestas quemadas pendientes.');
  section('Por quemarse · menos de 24 h', model.aboutToBurn, 'Ninguna solicitud vence en las próximas 24 h.');
}

function renderAvailability(container, model, handlers) {
  container.replaceChildren();
  const days = el('div', 'hotl-filters');
  days.setAttribute('role', 'toolbar');
  days.setAttribute('aria-label', 'Día de disponibilidad');
  for (const opt of AVAILABILITY_DAYS) {
    const active = model.availabilityOffset === opt.offset;
    const btn = el('button', `hotl-filter${active ? ' is-active' : ''}`, opt.offset === 0 ? formatDayLabel(model.dateKey) : opt.label);
    btn.type = 'button';
    btn.setAttribute('aria-pressed', String(active));
    btn.addEventListener('click', () => handlers.onAvailabilityDay(opt.offset));
    days.appendChild(btn);
  }
  container.appendChild(days);
  container.appendChild(el('p', 'muted hotl-note', `Mostrando ${formatDayLabel(model.availabilityDateKey)} · libres = capacidad − confirmados − apartados.`));
  const legend = el('ul', 'hotl-legend');
  legend.setAttribute('aria-label', 'Significado de colores');
  for (const item of SLOT_STATE_LEGEND) {
    const li = el('li', '');
    li.appendChild(el('span', `hotl-swatch is-${item.state}`));
    li.appendChild(el('span', '', item.label));
    legend.appendChild(li);
  }
  container.appendChild(legend);
  for (const group of model.availability) {
    const box = el('div', 'hotl-avail-group');
    const head = el('div', 'hotl-avail-head');
    head.appendChild(el('h4', 'hotl-subtitle', SERVICE_TYPE_LABELS[group.serviceType] || group.serviceType));
    head.appendChild(el('span', 'count-pill', `${group.totalFree} libres`));
    box.appendChild(head);
    if (group.cells.length === 0) {
      box.appendChild(el('p', 'muted', 'Sin espacios publicados para este día.'));
    } else {
      const grid = el('ul', 'hotl-avail-grid');
      for (const c of group.cells) {
        const cell = el('li', `hotl-slot is-${c.state}`);
        const clock = formatClock(c.startsAt, model.timeZone);
        const detail = `${clock} · capacidad ${c.capacity} · confirmados ${c.reserved} · apartados ${c.held} · libres ${c.free}`;
        cell.title = detail;
        cell.setAttribute('aria-label', `${detail}. ${SLOT_STATE_LEGEND.find((l) => l.state === c.state)?.label || ''}`);
        cell.appendChild(el('strong', '', clock));
        cell.appendChild(el('span', '', slotStateText(c)));
        grid.appendChild(cell);
      }
      box.appendChild(grid);
      box.appendChild(el('p', 'muted hotl-note', group.firstFree
        ? `Primer espacio libre: ${formatClock(group.firstFree.startsAt, model.timeZone)}`
        : 'Sin espacios libres restantes en el día.'));
    }
    container.appendChild(box);
  }
}

export function renderDashboard(dom, model, state, handlers, store) {
  const advisorRole = store.getState().advisorProfile?.role || 'advisor';
  const dealerLabel = model.dealer ? `${model.dealer.code} — ${model.dealer.name}` : 'Todas las agencias autorizadas';
  dom.dashDealerLabel.textContent = dealerLabel;
  dom.dashTimezone.textContent = `Zona horaria ${model.timeZone}${model.isToday ? ' · hoy' : ''}`;
  renderKpis(dom.dashKpis, model);
  renderFilters(dom.dashFilters, model, state, handlers);
  renderQueue(dom.dashQueue, dom.dashQueueEmpty, model, state, handlers, store, advisorRole);
  renderBurnedPanel(dom.dashBurned, model, handlers);
  renderAvailability(dom.dashAvailability, model, handlers);
}
