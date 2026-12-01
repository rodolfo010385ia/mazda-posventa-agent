// Modelo del Tablero Operativo HOTL para asesores.
// Funciones puras: calculan KPI, cola de validación, respuestas quemadas y
// espacios disponibles a partir de los datos que el Panel ya lee con RLS.
// No escriben en ningún servicio; la autoridad de las decisiones sigue en el backend.

export const BURN_WARNING_HOURS = 24;
export const POST_CUTOFF_HOUR = 16;
export const SATURATION_THRESHOLD = 0.95;
export const UNDERUSE_THRESHOLD = 0.5;
export const LONG_DURATION_MINUTES = 120;
export const DEFAULT_TIMEZONE = 'America/Mexico_City';

// Estados que esperan una acción del asesor: si su horario pasa, la cita se quema.
export const ADVISOR_WAITING_STATUSES = new Set(['pending_parts_verification', 'pending_approval']);
// Estados abiertos que aparecen en la cola del tablero.
export const OPEN_STATUSES = new Set([
  'pending_parts_verification',
  'parts_unavailable',
  'pending_approval',
  'awaiting_customer_info'
]);

export const EXCEPTION_LABELS = {
  burned: 'Quemada · contactar cliente',
  about_to_burn: 'Por quemarse < 24 h',
  safety: 'Seguridad',
  safety_brakes: 'Seguridad · Frenos',
  long_duration: 'Duración > 2 h',
  saturation: 'Saturación > 95%',
  standard: 'Validación estándar'
};

export const QUEUE_FILTERS = [
  { id: 'open', label: 'Pendientes' },
  { id: 'burned', label: 'Quemadas' },
  { id: 'safety', label: 'Seguridad' },
  { id: 'exception', label: 'Con excepción' },
  { id: 'resolved_today', label: 'Resueltas hoy' }
];

const HOUR_MS = 60 * 60 * 1000;
const dateKeyFormatters = new Map();
const hourFormatters = new Map();

function safeTimeZone(timeZone) {
  const tz = String(timeZone || '').trim() || DEFAULT_TIMEZONE;
  try {
    new Intl.DateTimeFormat('en-CA', { timeZone: tz });
    return tz;
  } catch {
    return DEFAULT_TIMEZONE;
  }
}

function toDate(value) {
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

// Fecha local (YYYY-MM-DD) del instante en la zona horaria de la agencia.
export function zonedDateKey(value, timeZone) {
  const d = toDate(value);
  if (!d) return '';
  const tz = safeTimeZone(timeZone);
  if (!dateKeyFormatters.has(tz)) {
    dateKeyFormatters.set(tz, new Intl.DateTimeFormat('en-CA', {
      timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit'
    }));
  }
  return dateKeyFormatters.get(tz).format(d);
}

// Hora local (0-23) del instante en la zona horaria de la agencia.
export function zonedHour(value, timeZone) {
  const d = toDate(value);
  if (!d) return null;
  const tz = safeTimeZone(timeZone);
  if (!hourFormatters.has(tz)) {
    hourFormatters.set(tz, new Intl.DateTimeFormat('en-US', {
      timeZone: tz, hour: '2-digit', hourCycle: 'h23'
    }));
  }
  const h = Number(hourFormatters.get(tz).format(d));
  return Number.isFinite(h) ? h % 24 : null;
}

export function shiftDateKey(dateKey, days) {
  const [y, m, d] = String(dateKey).split('-').map(Number);
  if (!y || !m || !d) return '';
  const base = new Date(Date.UTC(y, m - 1, d + Number(days || 0)));
  return base.toISOString().slice(0, 10);
}

// Rutas hash del Panel: #/tablero, #/bandeja y #/solicitud/<folio>.
export function parseRoute(hash) {
  const raw = String(hash || '').replace(/^#\/?/, '');
  const [section, ...rest] = raw.split('/');
  if (section === 'bandeja') return { view: 'inbox', folio: '' };
  if (section === 'solicitud') {
    let folio = '';
    try {
      folio = decodeURIComponent(rest.join('/')).trim();
    } catch {
      folio = '';
    }
    if (/^[A-Za-z0-9_-]{4,64}$/.test(folio)) return { view: 'inbox', folio };
    return { view: 'inbox', folio: '' };
  }
  return { view: 'dashboard', folio: '' };
}

export function buildRouteHash(route) {
  if (!route || route.view === 'dashboard') return '#/tablero';
  if (route.folio) return `#/solicitud/${encodeURIComponent(route.folio)}`;
  return '#/bandeja';
}

function freeSeats(slot) {
  return Math.max(0, Number(slot.capacity || 0) - Number(slot.reserved_count || 0) - Number(slot.held_count || 0));
}

// Estado visual de un espacio: pasado, libre, parcial, apartado sin confirmar o lleno.
export function slotState({ capacity, reserved, held, free, isPast }) {
  if (isPast) return 'past';
  if (Number(capacity) <= 0) return 'full';
  if (free >= capacity) return 'free';
  if (free > 0) return 'partial';
  return Number(held) > 0 ? 'held' : 'full';
}

function occupancyRatio(slots) {
  let capacity = 0;
  let reserved = 0;
  for (const s of slots) {
    capacity += Number(s.capacity || 0);
    reserved += Number(s.reserved_count || 0);
  }
  return capacity > 0 ? reserved / capacity : null;
}

function mentionsBrakes(req, service) {
  if (service && service.code === 'SRV-CORR-FRENOS') return true;
  const texts = [
    req.customer_description,
    req.ai_triage && req.ai_triage.summary,
    service && service.name
  ];
  return texts.some((t) => /fren/i.test(String(t || '')));
}

export function buildDashboardModel(input) {
  const {
    requests = [],
    slots = [],
    holds = [],
    appointments = [],
    services = [],
    dealerServices = [],
    dealers = [],
    events = [],
    requestEvents = null,
    dealerId = '',
    dateKey = '',
    availabilityOffset = 0,
    now = new Date()
  } = input || {};

  const nowDate = toDate(now) || new Date();
  const nowMs = nowDate.getTime();
  const dealer = dealers.find((d) => d.id === dealerId) || null;
  const tz = safeTimeZone(dealer && dealer.timezone);
  const day = dateKey || zonedDateKey(nowDate, tz);
  const todayKey = zonedDateKey(nowDate, tz);

  const inDealer = (dId) => !dealerId || dId === dealerId;
  const slotById = new Map(slots.map((s) => [s.id, s]));
  const serviceById = new Map(services.map((s) => [s.id, s]));
  const requestById = new Map(requests.map((r) => [r.id, r]));
  const activeHoldByRequest = new Map();
  for (const h of holds) {
    if (h.status === 'active' && !activeHoldByRequest.has(h.request_id)) activeHoldByRequest.set(h.request_id, h);
  }
  const overrideKey = (dId, sId) => `${dId}:${sId}`;
  const overrides = new Map(
    dealerServices
      .filter((ds) => ds && ds.duration_minutes_override != null)
      .map((ds) => [overrideKey(ds.dealer_id, ds.service_id), Number(ds.duration_minutes_override)])
  );

  const dealerSlots = slots.filter((s) => inDealer(s.dealer_id) && s.is_active !== false);
  const slotsOfDay = (key, serviceType) => dealerSlots.filter((s) =>
    zonedDateKey(s.starts_at, tz) === key && (!serviceType || s.service_type === serviceType)
  );

  // --- Cola de validación ---------------------------------------------------
  const queue = [];
  for (const req of requests) {
    if (!inDealer(req.dealer_id) || !OPEN_STATUSES.has(req.status)) continue;
    const service = serviceById.get(req.service_id) || null;
    const hold = activeHoldByRequest.get(req.id) || null;
    const holdSlot = hold ? slotById.get(hold.slot_id) || null : null;
    const slotStart = toDate((holdSlot && holdSlot.starts_at) || req.preferred_slot_start);
    const hoursLeft = slotStart ? (slotStart.getTime() - nowMs) / HOUR_MS : null;
    const waitingAdvisor = ADVISOR_WAITING_STATUSES.has(req.status);

    const reasons = [];
    const burned = waitingAdvisor && hoursLeft !== null && hoursLeft <= 0;
    const aboutToBurn = waitingAdvisor && hoursLeft !== null && hoursLeft > 0 && hoursLeft < BURN_WARNING_HOURS;
    if (burned) reasons.push('burned');
    if (req.is_safety_critical) reasons.push(mentionsBrakes(req, service) ? 'safety_brakes' : 'safety');

    const duration = service
      ? (overrides.get(overrideKey(req.dealer_id, service.id)) ?? Number(service.default_duration_minutes || 0))
      : 0;
    if (duration > LONG_DURATION_MINUTES) reasons.push('long_duration');

    let dayOccupancy = null;
    if (slotStart) {
      const slotType = (holdSlot && holdSlot.service_type) || req.service_type;
      dayOccupancy = occupancyRatio(slotsOfDay(zonedDateKey(slotStart, tz), slotType));
      if (dayOccupancy !== null && dayOccupancy > SATURATION_THRESHOLD) reasons.push('saturation');
    }

    queue.push({
      id: req.id,
      folio: req.request_number,
      status: req.status,
      serviceType: req.service_type,
      service,
      request: req,
      slotStart: slotStart ? slotStart.toISOString() : null,
      slotEnd: (holdSlot && holdSlot.ends_at) || req.preferred_slot_end || null,
      hoursLeft,
      waitingAdvisor,
      burned,
      aboutToBurn,
      critical: Boolean(req.is_safety_critical) || burned,
      durationMinutes: duration || null,
      dayOccupancy,
      reasons,
      hasException: reasons.length > 0
    });
  }

  queue.sort((a, b) => {
    if (a.burned !== b.burned) return a.burned ? -1 : 1;
    if (a.critical !== b.critical) return a.critical ? -1 : 1;
    const ha = a.hoursLeft === null ? Number.POSITIVE_INFINITY : a.hoursLeft;
    const hb = b.hoursLeft === null ? Number.POSITIVE_INFINITY : b.hoursLeft;
    if (ha !== hb) return ha - hb;
    return String(a.folio).localeCompare(String(b.folio));
  });

  // --- Eventos del día ------------------------------------------------------
  const dayEvents = events.filter((ev) => {
    const req = requestById.get(ev.request_id);
    if (!req || !inDealer(req.dealer_id)) return false;
    return zonedDateKey(ev.created_at, tz) === day;
  });
  const rejectsPostCutoff = dayEvents.filter((ev) =>
    ev.action === 'reject' && (zonedHour(ev.created_at, tz) ?? -1) >= POST_CUTOFF_HOUR
  );
  const resolvedTodayIds = new Set(
    dayEvents
      .filter((ev) => ev.actor_type === 'advisor')
      .map((ev) => ev.request_id)
      .filter((id) => {
        const req = requestById.get(id);
        return req && !OPEN_STATUSES.has(req.status);
      })
  );
  const resolvedToday = requests
    .filter((r) => resolvedTodayIds.has(r.id))
    .map((r) => ({ id: r.id, folio: r.request_number, status: r.status, request: r }));

  // --- KPI ------------------------------------------------------------------
  const daySlotIds = new Set(slotsOfDay(day).map((s) => s.id));
  const dayAppointments = appointments.filter((a) => a.status === 'confirmed' && daySlotIds.has(a.slot_id));
  const citasA = dayAppointments.filter((a) => {
    const req = requestById.get(a.request_id);
    return req && req.service_type === 'preventive' && !req.is_safety_critical;
  });
  const occupancy = occupancyRatio(slotsOfDay(day));
  let occupancyAlert = 'none';
  if (occupancy !== null && occupancy > SATURATION_THRESHOLD) occupancyAlert = 'saturation';
  else if (occupancy !== null && occupancy < UNDERUSE_THRESHOLD) occupancyAlert = 'underuse';

  const exceptionItems = queue.filter((q) => q.hasException);
  const burnedItems = queue.filter((q) => q.burned);
  const aboutToBurnItems = queue.filter((q) => q.aboutToBurn).sort((a, b) => a.hoursLeft - b.hoursLeft);
  const safetyItems = queue.filter((q) => q.reasons.includes('safety') || q.reasons.includes('safety_brakes'));

  const kpis = {
    citasA: citasA.length,
    confirmedTotal: dayAppointments.length,
    exceptions: exceptionItems.length,
    exceptionsBurned: burnedItems.length,
    exceptionsSafety: safetyItems.length,
    exceptionsOther: exceptionItems.filter((q) => !q.burned && !safetyItems.includes(q)).length,
    occupancy,
    occupancyAlert,
    rejectsPostCutoff: rejectsPostCutoff.length
  };

  // --- Espacios disponibles por tipo de servicio -----------------------------
  const offset = Math.min(Math.max(Number(availabilityOffset) || 0, 0), 6);
  const availabilityDateKey = shiftDateKey(day, offset) || day;
  const availability = ['preventive', 'corrective'].map((type) => {
    const list = slotsOfDay(availabilityDateKey, type).slice().sort((a, b) => String(a.starts_at).localeCompare(String(b.starts_at)));
    const cells = list.map((s) => {
      const cell = {
        id: s.id,
        startsAt: s.starts_at,
        capacity: Number(s.capacity || 0),
        reserved: Number(s.reserved_count || 0),
        held: Number(s.held_count || 0),
        free: freeSeats(s),
        isPast: (toDate(s.starts_at)?.getTime() ?? 0) <= nowMs
      };
      cell.state = slotState(cell);
      return cell;
    });
    const firstFree = cells.find((c) => c.free > 0 && !c.isPast) || null;
    return {
      serviceType: type,
      cells,
      totalFree: cells.filter((c) => !c.isPast).reduce((acc, c) => acc + c.free, 0),
      firstFree
    };
  });

  // --- Quemadas medidas en BD (últimos 7 días) ------------------------------
  const weekly = buildWeeklyBurnedStats(requestEvents, { dealerId, now: nowDate });

  return {
    dealer,
    timeZone: tz,
    weekly,
    dateKey: day,
    isToday: day === todayKey,
    kpis,
    queue,
    burned: burnedItems,
    aboutToBurn: aboutToBurnItems,
    resolvedToday,
    availabilityOffset: offset,
    availabilityDateKey,
    availability
  };
}

// Tasa semanal medida: solicitudes con evento burned_detected ÷ solicitudes que esperaron
// al asesor (status_changed hacia pending_*) en los últimos 7 días. null = sin datos de BD.
export function buildWeeklyBurnedStats(requestEvents, { dealerId = '', now = new Date(), days = 7 } = {}) {
  if (!Array.isArray(requestEvents)) {
    return { available: false, burned: 0, waiting: 0, rate: null };
  }
  const since = (toDate(now) || new Date()).getTime() - days * 24 * HOUR_MS;
  const burned = new Set();
  const waiting = new Set();
  for (const ev of requestEvents) {
    if (!ev || (dealerId && ev.dealer_id !== dealerId)) continue;
    const at = toDate(ev.occurred_at);
    if (!at || at.getTime() < since) continue;
    if (ev.event_type === 'burned_detected') {
      burned.add(ev.request_id);
      waiting.add(ev.request_id);
    } else if (ev.event_type === 'status_changed') {
      const to = ev.metadata_sanitized && ev.metadata_sanitized.to;
      if (ADVISOR_WAITING_STATUSES.has(to)) waiting.add(ev.request_id);
    }
  }
  return {
    available: true,
    burned: burned.size,
    waiting: waiting.size,
    rate: waiting.size > 0 ? burned.size / waiting.size : null
  };
}

export function filterQueue(model, filterId, modality = '') {
  if (!model) return [];
  const items = filterId === 'resolved_today' ? model.resolvedToday : model.queue;
  const matching = modality ? items.filter(({ request }) => request.service_type === modality) : items;
  switch (filterId) {
    case 'burned':
      return matching.filter((q) => q.burned);
    case 'safety':
      return matching.filter((q) => q.reasons.includes('safety') || q.reasons.includes('safety_brakes'));
    case 'exception':
      return matching.filter((q) => q.hasException);
    default:
      return matching;
  }
}

export function formatHoursLeft(hoursLeft) {
  if (hoursLeft === null || hoursLeft === undefined || !Number.isFinite(hoursLeft)) return 'Sin horario apartado';
  const abs = Math.abs(hoursLeft);
  const text = abs < 1
    ? `${Math.max(1, Math.round(abs * 60))} min`
    : abs < 48 ? `${Math.round(abs)} h` : `${Math.round(abs / 24)} días`;
  return hoursLeft <= 0 ? `Venció hace ${text}` : `Faltan ${text} para el horario`;
}
