// Pruebas deterministas del modelo del Tablero HOTL (datos sintéticos, sin red).
// Ejecutar: node --test tests/qa/test_dashboard_model.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

const {
  buildDashboardModel,
  buildRouteHash,
  filterQueue,
  formatHoursLeft,
  parseRoute,
  shiftDateKey,
  zonedDateKey,
  zonedHour
} = await import('../../frontend/js/dashboard.js');
const { buildDashboardEventsQuery } = await import('../../frontend/js/api.js');
const { createRequestsStore, filterRequests } = await import('../../frontend/js/requests.js');

const TZ = 'America/Mexico_City'; // UTC-6 sin horario de verano
const DEALER = '00000000-0000-4000-8000-000000000064';
const OTHER_DEALER = '00000000-0000-4000-8000-000000000043';
// "Ahora": lunes 30 nov 2026, 17:42 hora local = 23:42 UTC.
const NOW = new Date('2026-11-30T23:42:00Z');

const uid = (n) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
const services = [
  { id: uid(901), code: 'SRV-PREV-10K', name: 'Servicio 10,000 km', default_duration_minutes: 90 },
  { id: uid(902), code: 'SRV-CORR-FRENOS', name: 'Revisión de frenos', default_duration_minutes: 90 },
  { id: uid(903), code: 'SRV-CORR-DIAG', name: 'Diagnóstico general', default_duration_minutes: 60 }
];

function slot(n, startsAtUtc, { type = 'preventive', capacity = 2, reserved = 0, held = 0, dealer = DEALER } = {}) {
  const ends = new Date(new Date(startsAtUtc).getTime() + 3600_000).toISOString();
  return { id: uid(n), dealer_id: dealer, service_type: type, starts_at: startsAtUtc, ends_at: ends, capacity, reserved_count: reserved, held_count: held, is_active: true };
}

function request(n, overrides = {}) {
  return {
    id: uid(n),
    request_number: `REQ-DRF-${String(n).padStart(8, '0')}`,
    dealer_id: DEALER,
    service_id: services[2].id,
    service_type: 'corrective',
    status: 'pending_approval',
    channel: 'web',
    is_safety_critical: false,
    customer_description: 'Ruido al girar',
    customers: { first_name: 'Cliente', last_name: 'Sintetico' },
    vehicles: { model: 'Mazda 3', model_year: 2021 },
    created_at: '2026-11-29T15:00:00Z',
    ...overrides
  };
}

function buildFixture() {
  const slots = [
    // Hoy 30 nov (local): 09:00 y 15:00 ya pasaron.
    slot(101, '2026-11-30T15:00:00Z', { type: 'corrective', capacity: 2, reserved: 1 }),
    slot(102, '2026-11-30T21:00:00Z', { type: 'preventive', capacity: 2, reserved: 2 }),
    // Mañana 1 dic (local): 08:00, 10:00 y 12:00.
    slot(103, '2026-12-01T14:00:00Z', { type: 'corrective', capacity: 1, reserved: 1 }),
    slot(104, '2026-12-01T16:00:00Z', { type: 'preventive', capacity: 3, reserved: 0, held: 1 }),
    slot(105, '2026-12-03T16:00:00Z', { type: 'corrective', capacity: 2, reserved: 0 }),
    // Otra agencia: no debe contar.
    slot(106, '2026-11-30T21:00:00Z', { type: 'preventive', capacity: 10, reserved: 0, dealer: OTHER_DEALER })
  ];
  const requests = [
    // Quemada: horario apartado hoy 09:00 sin decisión.
    request(1, { status: 'pending_parts_verification' }),
    // Por quemarse: mañana 08:00 (faltan ~14 h), crítica de frenos.
    request(2, { service_id: services[1].id, is_safety_critical: true, customer_description: 'Pedal de freno se va al fondo' }),
    // Estándar dentro de 3 días.
    request(3),
    // Esperando información del cliente: no se quema aunque el horario pase.
    request(4, { status: 'awaiting_customer_info', preferred_slot_start: '2026-11-30T15:00:00Z' }),
    // Confirmada preventiva (Cita A) y rechazada hoy.
    request(5, { status: 'confirmed', service_type: 'preventive', service_id: services[0].id }),
    request(6, { status: 'rejected' }),
    // Otra agencia.
    request(7, { dealer_id: OTHER_DEALER, status: 'pending_parts_verification', preferred_slot_start: '2026-11-29T15:00:00Z' })
  ];
  const holds = [
    { id: uid(201), request_id: uid(1), slot_id: uid(101), status: 'active' },
    { id: uid(202), request_id: uid(2), slot_id: uid(103), status: 'active' },
    { id: uid(203), request_id: uid(3), slot_id: uid(105), status: 'active' }
  ];
  const appointments = [
    { id: uid(301), request_id: uid(5), slot_id: uid(102), status: 'confirmed' }
  ];
  const events = [
    // Rechazo a las 16:30 local (22:30 UTC) → cuenta como post-4 PM.
    { id: uid(401), request_id: uid(6), actor_type: 'advisor', action: 'reject', created_at: '2026-11-30T22:30:00Z' },
    // Rechazo a las 15:59 local → no cuenta.
    { id: uid(402), request_id: uid(6), actor_type: 'advisor', action: 'reject', created_at: '2026-11-30T21:59:00Z' },
    // Rechazo a las 17:00 local de ayer → no cuenta para hoy.
    { id: uid(403), request_id: uid(6), actor_type: 'advisor', action: 'reject', created_at: '2026-11-29T23:00:00Z' }
  ];
  const dealers = [
    { id: DEALER, code: 'SYN-064', name: 'Agencia Sintética 064', timezone: TZ },
    { id: OTHER_DEALER, code: 'SYN-043', name: 'Agencia Sintética 043', timezone: TZ }
  ];
  return { requests, slots, holds, appointments, services, dealers, events, dealerServices: [] };
}

test('zona horaria: fecha y hora local de la agencia', () => {
  assert.equal(zonedDateKey('2026-12-01T03:00:00Z', TZ), '2026-11-30');
  assert.equal(zonedHour('2026-11-30T22:30:00Z', TZ), 16);
  assert.equal(zonedDateKey('no-fecha', TZ), '');
  assert.equal(zonedDateKey('2026-12-01T03:00:00Z', 'Zona/Invalida'), '2026-11-30');
  assert.equal(shiftDateKey('2026-11-30', 1), '2026-12-01');
});

test('rutas hash del panel', () => {
  assert.deepEqual(parseRoute(''), { view: 'dashboard', folio: '' });
  assert.deepEqual(parseRoute('#/tablero'), { view: 'dashboard', folio: '' });
  assert.deepEqual(parseRoute('#/bandeja'), { view: 'inbox', folio: '' });
  assert.deepEqual(parseRoute('#/solicitud/REQ-DRF-4E19B7A2'), { view: 'inbox', folio: 'REQ-DRF-4E19B7A2' });
  // Folio con caracteres no permitidos: se ignora (no se inyecta en filtros ni DOM).
  assert.deepEqual(parseRoute('#/solicitud/%3Cscript%3E'), { view: 'inbox', folio: '' });
  assert.deepEqual(parseRoute('#/solicitud/%E0%A4%A'), { view: 'inbox', folio: '' });
  assert.equal(buildRouteHash({ view: 'inbox', folio: 'REQ-DRF-1' }), '#/solicitud/REQ-DRF-1');
  assert.equal(buildRouteHash({ view: 'dashboard' }), '#/tablero');
  assert.equal(buildRouteHash({ view: 'inbox' }), '#/bandeja');
});

test('cola: quemadas primero, luego críticas y por tiempo restante; solo la agencia elegida', () => {
  const model = buildDashboardModel({ ...buildFixture(), dealerId: DEALER, now: NOW });
  assert.deepEqual(model.queue.map((q) => q.folio), [
    'REQ-DRF-00000001',
    'REQ-DRF-00000002',
    'REQ-DRF-00000004',
    'REQ-DRF-00000003'
  ]);
  const [burned, brakes, awaiting, standard] = model.queue;
  assert.equal(burned.burned, true);
  assert.ok(burned.reasons.includes('burned'));
  assert.equal(brakes.burned, false);
  assert.equal(brakes.aboutToBurn, true);
  assert.ok(brakes.reasons.includes('safety_brakes'));
  // Saturación: el día del apartado (1 dic, correctivo) tiene 1/1 reservado = 100%.
  assert.ok(brakes.reasons.includes('saturation'));
  assert.equal(awaiting.burned, false, 'awaiting_customer_info no se quema');
  assert.deepEqual(standard.reasons, []);
  assert.equal(model.burned.length, 1);
  assert.deepEqual(model.aboutToBurn.map((q) => q.folio), ['REQ-DRF-00000002']);
});

test('KPI: Citas A, excepciones, ocupación y rechazos post-4 PM', () => {
  const model = buildDashboardModel({ ...buildFixture(), dealerId: DEALER, now: NOW });
  assert.equal(model.dateKey, '2026-11-30');
  assert.equal(model.isToday, true);
  assert.equal(model.kpis.citasA, 1);
  assert.equal(model.kpis.confirmedTotal, 1);
  assert.equal(model.kpis.exceptions, 2);
  assert.equal(model.kpis.exceptionsBurned, 1);
  assert.equal(model.kpis.exceptionsSafety, 1);
  assert.equal(model.kpis.exceptionsOther, 0);
  // Hoy: (1 + 2) reservados / (2 + 2) capacidad = 75 %.
  assert.equal(model.kpis.occupancy, 0.75);
  assert.equal(model.kpis.occupancyAlert, 'none');
  assert.equal(model.kpis.rejectsPostCutoff, 1);
  assert.deepEqual(model.resolvedToday.map((r) => r.folio), ['REQ-DRF-00000006']);
});

test('ocupación: alerta de saturación sobre 95% y subutilización bajo 50%', () => {
  const fx = buildFixture();
  const saturated = buildDashboardModel({ ...fx, dealerId: DEALER, dateKey: '2026-12-01', now: NOW });
  // 1 dic: (1 + 0) / (1 + 3) = 25 % → subutilización.
  assert.equal(saturated.kpis.occupancyAlert, 'underuse');
  fx.slots[3].reserved_count = 3;
  const full = buildDashboardModel({ ...fx, dealerId: DEALER, dateKey: '2026-12-01', now: NOW });
  assert.equal(full.kpis.occupancy, 1);
  assert.equal(full.kpis.occupancyAlert, 'saturation');
  const empty = buildDashboardModel({ ...fx, dealerId: DEALER, dateKey: '2026-12-10', now: NOW });
  assert.equal(empty.kpis.occupancy, null);
  assert.equal(empty.kpis.occupancyAlert, 'none');
});

test('duración > 2 h usa la duración por agencia cuando existe', () => {
  const fx = buildFixture();
  fx.dealerServices = [{ dealer_id: DEALER, service_id: services[2].id, duration_minutes_override: 150 }];
  const model = buildDashboardModel({ ...fx, dealerId: DEALER, now: NOW });
  const standard = model.queue.find((q) => q.folio === 'REQ-DRF-00000003');
  assert.ok(standard.reasons.includes('long_duration'));
  assert.equal(standard.durationMinutes, 150);
});

test('espacios disponibles por tipo de servicio descuentan apartados y marcan pasados', () => {
  const model = buildDashboardModel({ ...buildFixture(), dealerId: DEALER, dateKey: '2026-12-01', now: NOW });
  const prev = model.availability.find((g) => g.serviceType === 'preventive');
  const corr = model.availability.find((g) => g.serviceType === 'corrective');
  assert.equal(prev.cells.length, 1);
  assert.equal(prev.cells[0].free, 2, 'capacidad 3 - 0 reservados - 1 apartado');
  assert.equal(prev.totalFree, 2);
  assert.equal(corr.cells[0].free, 0);
  assert.equal(corr.firstFree, null);
  const today = buildDashboardModel({ ...buildFixture(), dealerId: DEALER, now: NOW });
  assert.ok(today.availability.every((g) => g.cells.every((c) => c.isPast)));
  assert.equal(today.availability.find((g) => g.serviceType === 'corrective').totalFree, 0);
});

test('filtros de la cola', () => {
  const model = buildDashboardModel({ ...buildFixture(), dealerId: DEALER, now: NOW });
  assert.equal(filterQueue(model, 'open').length, 4);
  assert.equal(filterQueue(model, 'burned').length, 1);
  assert.equal(filterQueue(model, 'safety').length, 1);
  assert.equal(filterQueue(model, 'exception').length, 2);
  assert.equal(filterQueue(model, 'resolved_today').length, 1);
  assert.deepEqual(filterQueue(null, 'open'), []);
});

test('modalidad se combina con estado, agencia y filtros de la cola', () => {
  const fixture = buildFixture();
  const model = buildDashboardModel({ ...fixture, dealerId: DEALER, now: NOW });
  assert.equal(filterQueue(model, 'safety', 'corrective').length, 1);
  assert.equal(filterQueue(model, 'safety', 'preventive').length, 0);
  assert.equal(filterQueue(model, 'resolved_today', 'corrective').length, 1);
  assert.equal(filterQueue(model, 'resolved_today', 'preventive').length, 0);

  const filters = { dealerId: DEALER, status: 'confirmed' };
  assert.deepEqual(filterRequests(fixture.requests, { ...filters, modality: 'preventive' }).map((r) => r.id), [uid(5)]);
  assert.deepEqual(filterRequests(fixture.requests, { ...filters, modality: 'corrective' }), []);
  assert.equal(filterRequests(fixture.requests, { modality: '' }).length, fixture.requests.length);

  const store = createRequestsStore();
  store.setFilters({ modality: 'corrective' });
  store.resetWorkspace();
  assert.equal(store.getState().filters.modality, '');
});

test('sin agencia elegida (admin «todas») incluye ambas agencias', () => {
  const model = buildDashboardModel({ ...buildFixture(), dealerId: '', now: NOW });
  assert.equal(model.queue.length, 5);
  assert.ok(model.queue.find((q) => q.folio === 'REQ-DRF-00000007').burned);
});

test('texto de tiempo restante', () => {
  assert.equal(formatHoursLeft(null), 'Sin horario apartado');
  assert.equal(formatHoursLeft(-2.6), 'Venció hace 3 h');
  assert.equal(formatHoursLeft(0.25), 'Faltan 15 min para el horario');
  assert.equal(formatHoursLeft(72), 'Faltan 3 días para el horario');
});

test('consulta de eventos del tablero: ventana acotada y solo columnas necesarias', () => {
  const q = buildDashboardEventsQuery(NOW);
  assert.ok(q.startsWith('approval_events?select=id,request_id,actor_type,action,created_at&'));
  assert.ok(q.includes(`created_at=gte.${encodeURIComponent('2026-11-22T23:42:00.000Z')}`));
  assert.ok(q.endsWith('&limit=1000'));
  assert.ok(!q.includes('observations'), 'no lee observaciones en la vista agregada');
});

test('store: guarda datos del tablero y busca por folio sin distinguir mayúsculas', () => {
  const store = createRequestsStore();
  const fx = buildFixture();
  store.setWorkspaceData({ advisorProfile: { role: 'advisor', dealer_id: DEALER }, ...fx, dashboardWarnings: ['aviso'] });
  assert.equal(store.getState().events.length, 3);
  assert.deepEqual(store.getState().dashboardWarnings, ['aviso']);
  assert.equal(store.getRequestByFolio('req-drf-00000002').id, uid(2));
  assert.equal(store.getRequestByFolio(''), null);
  store.resetWorkspace();
  assert.equal(store.getState().events.length, 0);
  assert.equal(store.getState().dealerServices.length, 0);
});

test('disponibilidad puede mirar días siguientes sin cambiar los KPI del día', () => {
  const model = buildDashboardModel({ ...buildFixture(), dealerId: DEALER, availabilityOffset: 1, now: NOW });
  assert.equal(model.dateKey, '2026-11-30');
  assert.equal(model.availabilityDateKey, '2026-12-01');
  assert.equal(model.kpis.occupancy, 0.75, 'KPI siguen en el día elegido');
  assert.equal(model.availability.find((g) => g.serviceType === 'preventive').totalFree, 2);
  const clamped = buildDashboardModel({ ...buildFixture(), dealerId: DEALER, availabilityOffset: 99, now: NOW });
  assert.equal(clamped.availabilityOffset, 6);
});

test('estado visual de espacios: libre, parcial, apartado sin confirmar, lleno y pasado', async () => {
  const { slotState } = await import('../../frontend/js/dashboard.js');
  assert.equal(slotState({ capacity: 2, reserved: 0, held: 0, free: 2, isPast: false }), 'free');
  assert.equal(slotState({ capacity: 3, reserved: 1, held: 0, free: 2, isPast: false }), 'partial');
  assert.equal(slotState({ capacity: 1, reserved: 0, held: 1, free: 0, isPast: false }), 'held');
  assert.equal(slotState({ capacity: 2, reserved: 1, held: 1, free: 0, isPast: false }), 'held');
  assert.equal(slotState({ capacity: 2, reserved: 2, held: 0, free: 0, isPast: false }), 'full');
  assert.equal(slotState({ capacity: 0, reserved: 0, held: 0, free: 0, isPast: false }), 'full');
  assert.equal(slotState({ capacity: 2, reserved: 0, held: 0, free: 2, isPast: true }), 'past');
  const model = buildDashboardModel({ ...buildFixture(), dealerId: DEALER, dateKey: '2026-12-01', now: NOW });
  const prev = model.availability.find((g) => g.serviceType === 'preventive');
  assert.equal(prev.cells[0].state, 'partial', 'capacidad 3 con 1 apartado');
  assert.equal(model.availability.find((g) => g.serviceType === 'corrective').cells[0].state, 'full');
});

test('tasa semanal de quemadas medida con eventos de BD (migración 026)', async () => {
  const { buildWeeklyBurnedStats } = await import('../../frontend/js/dashboard.js');
  const ev = (req, type, daysAgo, to, dealer = DEALER) => ({
    request_id: uid(req), dealer_id: dealer, event_type: type,
    metadata_sanitized: to ? { from: 'draft', to } : {},
    occurred_at: new Date(NOW.getTime() - daysAgo * 86400000).toISOString()
  });
  const events = [
    ev(1, 'status_changed', 2, 'pending_parts_verification'),
    ev(1, 'burned_detected', 1),
    ev(2, 'status_changed', 3, 'pending_approval'),
    ev(3, 'status_changed', 3, 'confirmed'),
    ev(4, 'burned_detected', 9),
    ev(5, 'burned_detected', 1, null, OTHER_DEALER)
  ];
  const stats = buildWeeklyBurnedStats(events, { dealerId: DEALER, now: NOW });
  assert.deepEqual(stats, { available: true, burned: 1, waiting: 2, rate: 0.5 });
  assert.equal(buildWeeklyBurnedStats(null).available, false);
  assert.equal(buildWeeklyBurnedStats([], { now: NOW }).rate, null);
  const model = buildDashboardModel({ ...buildFixture(), requestEvents: events, dealerId: DEALER, now: NOW });
  assert.equal(model.weekly.burned, 1);
});
