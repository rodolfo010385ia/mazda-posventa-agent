import {
  IRREVERSIBLE_ACTIONS,
  OBSERVATION_REQUIRED_ACTIONS,
  STATUS_LABELS_ES,
  getAllowedActionsForRequest
} from './validators.js';

export function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

export function formatDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('es-MX', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  });
}

export function formatTimeOnly(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleTimeString('es-MX', {
    hour: '2-digit',
    minute: '2-digit'
  });
}

function renderWorkflowStepper(stepperEl, req, hasConfirmedAppt) {
  if (!stepperEl || !req) return;
  stepperEl.replaceChildren();

  const status = req.status;
  const isClosedNegative = ['rejected', 'cancelled', 'expired'].includes(status);

  let step1State = 'is-done';
  let step2State = '';
  let step3State = '';

  if (status === 'pending_parts_verification' || status === 'parts_unavailable') {
    step1State = 'is-active';
  } else if (hasConfirmedAppt || status === 'completed') {
    step1State = 'is-done';
    step2State = 'is-done';
    step3State = 'is-done';
  } else if (isClosedNegative) {
    step1State = 'is-closed';
    step2State = 'is-closed';
    step3State = 'is-closed';
  } else {
    // pending_approval, awaiting_customer_info o confirmed en cola de outbox
    step1State = 'is-done';
    step2State = status === 'confirmed' ? 'is-done' : 'is-active';
    step3State = status === 'confirmed' ? 'is-active' : '';
  }

  const steps = [
    { num: '1', label: 'Recepción y refacciones', cls: step1State },
    { num: '2', label: 'Revisión y autorización', cls: step2State },
    { num: '3', label: isClosedNegative ? (STATUS_LABELS_ES[status] || 'Cerrada') : 'Cita confirmada', cls: step3State }
  ];

  for (const st of steps) {
    const item = el('div', `wf-step${st.cls ? ` ${st.cls}` : ''}`);
    item.appendChild(el('span', 'wf-step-num', st.cls === 'is-done' ? '✓' : st.num));
    item.appendChild(el('span', '', st.label));
    stepperEl.appendChild(item);
  }
}

export function formatCustomerSafe(customer) {
  if (!customer) return 'Cliente sintético';
  const first = String(customer.first_name || '').trim();
  const last = String(customer.last_name || '').trim();
  const initial = last ? `${last.charAt(0)}.` : '';
  return [first, initial].filter(Boolean).join(' ') || 'Cliente sintético';
}

export function getStatusBadgeClass(status) {
  if (status === 'confirmed') return 'badge badge-confirmed';
  if (status === 'rejected' || status === 'cancelled' || status === 'expired') return 'badge badge-rejected';
  if (status === 'parts_unavailable' || status === 'awaiting_customer_info') return 'badge badge-warning';
  return 'badge badge-pending';
}

export function renderAlert(container, message, type = 'error') {
  if (!message) {
    container.className = 'alert hidden';
    container.textContent = '';
    return;
  }
  container.className = `alert alert-${type}`;
  container.textContent = message;
}

export function renderInboxState(stateBox, { loading = false, error = '', empty = false }) {
  if (loading) {
    stateBox.className = 'state-box';
    stateBox.textContent = 'Cargando solicitudes de la agencia...';
    return;
  }
  if (error) {
    stateBox.className = 'alert alert-error';
    stateBox.textContent = error;
    return;
  }
  if (empty) {
    stateBox.className = 'state-box';
    stateBox.textContent = 'No hay solicitudes que coincidan con los filtros seleccionados.';
    return;
  }
  stateBox.className = 'state-box hidden';
  stateBox.textContent = '';
}

export function renderDealerFilter(wrap, selectEl, dealers) {
  selectEl.replaceChildren();
  const defaultOpt = el('option', '', 'Todas las autorizadas');
  defaultOpt.value = '';
  selectEl.appendChild(defaultOpt);

  if (!Array.isArray(dealers) || dealers.length <= 1) {
    wrap.classList.add('hidden');
    return;
  }
  wrap.classList.remove('hidden');
  for (const d of dealers) {
    const opt = el('option', '', `${d.code} — ${d.name}`);
    opt.value = d.id;
    selectEl.appendChild(opt);
  }
}

export function renderInboxList(listEl, countEl, requests, store, onSelect) {
  listEl.replaceChildren();
  countEl.textContent = String(requests.length);
  const selectedId = store.getState().selectedRequestId;

  for (const req of requests) {
    const dealer = store.getDealerById(req.dealer_id);
    const svc = typeof store.getServiceById === 'function' ? store.getServiceById(req.service_id) : null;
    const li = el('li', `inbox-item${req.id === selectedId ? ' active' : ''}`);
    li.setAttribute('role', 'option');
    li.setAttribute('aria-selected', String(req.id === selectedId));
    li.tabIndex = 0;

    const top = el('div', 'inbox-item-top');
    top.appendChild(el('span', 'folio-code', req.request_number));
    top.appendChild(el('span', getStatusBadgeClass(req.status), STATUS_LABELS_ES[req.status] || req.status));
    li.appendChild(top);

    const vehicleTxt = req.vehicles ? `${req.vehicles.model} (${req.vehicles.model_year})` : 'Vehículo sin detalle';
    const priorityTxt = req.is_safety_critical ? 'CRÍTICA' : 'Estándar';
    const dealerTxt = dealer ? dealer.code : 'Agencia';
    const svcShort = svc ? ` · ${svc.name}` : '';
    li.appendChild(el('div', 'inbox-item-meta', `${formatCustomerSafe(req.customers)} · ${vehicleTxt}${svcShort}`));
    li.appendChild(el('div', 'inbox-item-meta', `${dealerTxt} · ${priorityTxt} · Solicitud: ${formatDateTime(req.created_at)}`));

    const appt = store.getConfirmedAppointmentForRequest(req.id);
    const activeHold = typeof store.getActiveHoldForRequest === 'function' ? store.getActiveHoldForRequest(req.id) : null;
    const slotObj = typeof store.getSlotById === 'function'
      ? store.getSlotById((appt && appt.slot_id) || (activeHold && activeHold.slot_id))
      : null;
    if (appt && slotObj) {
      li.appendChild(el('span', 'inbox-slot-pill is-confirmed', `✓ Cita: ${formatDateTime(slotObj.starts_at)}`));
    } else if (activeHold && slotObj) {
      li.appendChild(el('span', 'inbox-slot-pill', `Apartado: ${formatDateTime(slotObj.starts_at)}`));
    } else if (req.preferred_slot_start) {
      li.appendChild(el('span', 'inbox-slot-pill', `Horario solicitado: ${formatDateTime(req.preferred_slot_start)}`));
    }

    li.addEventListener('click', () => onSelect(req.id));
    li.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        onSelect(req.id);
      }
    });
    listEl.appendChild(li);
  }
}

function renderKeyValueList(dlEl, pairs) {
  dlEl.replaceChildren();
  for (const [k, v] of pairs) {
    dlEl.appendChild(el('dt', '', k));
    dlEl.appendChild(el('dd', '', v || '—'));
  }
}

export function renderRequestDetail(elements, store, onActionClick) {
  const req = store.getSelectedRequest();
  if (!req) {
    elements.detailEmpty.classList.remove('hidden');
    elements.detailContent.classList.add('hidden');
    return;
  }

  elements.detailEmpty.classList.add('hidden');
  elements.detailContent.classList.remove('hidden');

  const dealer = store.getDealerById(req.dealer_id);
  const svc = typeof store.getServiceById === 'function' ? store.getServiceById(req.service_id) : null;
  const appt = store.getConfirmedAppointmentForRequest(req.id);
  const activeHold = typeof store.getActiveHoldForRequest === 'function' ? store.getActiveHoldForRequest(req.id) : null;
  const holdSlot = activeHold && typeof store.getSlotById === 'function' ? store.getSlotById(activeHold.slot_id) : null;
  const apptSlot = appt && typeof store.getSlotById === 'function' ? store.getSlotById(appt.slot_id) : null;
  const events = store.getEventsForRequest(req.id);
  const slots = store.getAvailableSlotsForRequest(req);
  const advisorRole = store.getState().advisorProfile?.role || 'advisor';

  renderWorkflowStepper(elements.detailWorkflowStepper, req, Boolean(appt));

  elements.detailFolio.textContent = req.request_number;
  elements.detailHeading.textContent = svc
    ? svc.name
    : (req.service_type === 'corrective' ? 'Mantenimiento correctivo' : 'Mantenimiento preventivo');

  elements.detailPriorityBadge.className = req.is_safety_critical ? 'badge badge-critical' : 'badge';
  elements.detailPriorityBadge.textContent = req.is_safety_critical ? 'Alerta crítica de seguridad' : 'Prioridad estándar';

  elements.detailStatusBadge.className = getStatusBadgeClass(req.status);
  elements.detailStatusBadge.textContent = STATUS_LABELS_ES[req.status] || req.status;

  elements.detailSafetyBanner.classList.toggle('hidden', !req.is_safety_critical);

  const svcLabel = svc
    ? `${svc.name} (${svc.code})`
    : (req.service_type === 'corrective' ? 'General / Correctivo' : 'Mantenimiento Preventivo');

  renderKeyValueList(elements.detailMeta, [
    ['Agencia', dealer ? `${dealer.code} — ${dealer.name} (${dealer.city})` : req.dealer_id],
    ['Servicio solicitado', svcLabel],
    ['Canal', req.channel],
    ['Fecha de solicitud', formatDateTime(req.created_at)],
    ['Estado interno', req.status]
  ]);

  const vinPlateParts = [];
  if (req.vehicles?.vin_demo) vinPlateParts.push(`VIN: ${req.vehicles.vin_demo}`);
  if (req.vehicles?.plate_demo) vinPlateParts.push(`Placa: ${req.vehicles.plate_demo}`);

  renderKeyValueList(elements.detailCustomerVehicle, [
    ['Cliente', formatCustomerSafe(req.customers)],
    ['Teléfono', req.customers?.phone || 'Sin registrar'],
    ['Correo electrónico', req.customers?.email || 'Sin registrar'],
    ['Contacto preferido', req.customers?.preferred_contact_channel || req.channel],
    ['Vehículo', req.vehicles ? `${req.vehicles.make} ${req.vehicles.model} (${req.vehicles.model_year})` : '—'],
    ['Identificación', vinPlateParts.length > 0 ? vinPlateParts.join(' · ') : '—'],
    ['Kilometraje', req.vehicles?.odometer_km != null ? `${req.vehicles.odometer_km} km` : '—']
  ]);

  const triageNote = req.ai_triage && req.ai_triage.summary ? ` | Triage orientativo: ${req.ai_triage.summary}` : '';
  elements.detailSymptoms.textContent = (req.customer_description || 'Sin descripción adicional.') + triageNote;

  if (!appt && elements.detailHoldBox && elements.detailHold && (activeHold || req.preferred_slot_start)) {
    elements.detailHoldBox.classList.remove('hidden');
    const startIso = (holdSlot && holdSlot.starts_at) || req.preferred_slot_start;
    const endIso = (holdSlot && holdSlot.ends_at) || req.preferred_slot_end;
    const rangeTxt = startIso
      ? `${formatDateTime(startIso)}${endIso ? ` – ${formatTimeOnly(endIso)} hrs` : ''}`
      : 'Horario reservado';
    const holdPolicyTxt = req.service_type === 'corrective'
      ? 'Apartado activo hasta dictamen del asesor (sin expiración rápida de 15 min)'
      : (activeHold && activeHold.expires_at ? `Vigente hasta ${formatDateTime(activeHold.expires_at)}` : 'Apartado activo');
    renderKeyValueList(elements.detailHold, [
      ['Fecha y hora apartada', rangeTxt],
      ['Tipo de bloque', (holdSlot && holdSlot.service_type === 'corrective') || req.service_type === 'corrective' ? 'General / Correctivo' : 'Mantenimiento Preventivo'],
      ['Estado del apartado', activeHold ? holdPolicyTxt : 'Preferencia registrada en solicitud']
    ]);
  } else if (elements.detailHoldBox) {
    elements.detailHoldBox.classList.add('hidden');
  }

  if (appt) {
    elements.detailAppointmentBox.classList.remove('hidden');
    const apptRangeTxt = apptSlot
      ? `${formatDateTime(apptSlot.starts_at)} – ${formatTimeOnly(apptSlot.ends_at)} hrs`
      : appt.slot_id;
    renderKeyValueList(elements.detailAppointment, [
      ['Código de confirmación', appt.confirmation_code],
      ['Horario de la cita', apptRangeTxt],
      ['Estado cita', appt.status === 'confirmed' ? 'Confirmada' : appt.status],
      ['Confirmada el', formatDateTime(appt.confirmed_at)]
    ]);
  } else {
    elements.detailAppointmentBox.classList.add('hidden');
  }

  const allowedActions = getAllowedActionsForRequest(req, advisorRole, Boolean(appt));
  const hasApprove = allowedActions.some((a) => a.id === 'approve');
  elements.slotSelectWrap.classList.toggle('hidden', !hasApprove);
  elements.decisionSlot.replaceChildren();
  if (hasApprove) {
    if (slots.length === 0) {
      const opt = el('option', '', 'Sin horarios disponibles con cupo');
      opt.value = '';
      elements.decisionSlot.appendChild(opt);
    } else {
      for (const s of slots) {
        const avail = Math.max(0, Number(s.capacity) - Number(s.reserved_count) - Number(s.held_count || 0));
        const opt = el('option', '', `${formatDateTime(s.starts_at)} (${s.service_type}, ${avail} disp.)`);
        opt.value = s.id;
        elements.decisionSlot.appendChild(opt);
      }
    }
  }

  elements.actionButtons.replaceChildren();
  if (allowedActions.length === 0) {
    elements.actionButtons.appendChild(el('span', 'muted', 'No hay acciones disponibles para este estado o rol.'));
  } else {
    for (const action of allowedActions) {
      const btn = el('button', `btn btn-${action.variant}`, action.label);
      btn.type = 'button';
      if (OBSERVATION_REQUIRED_ACTIONS.has(action.id)) {
        btn.title = 'Requiere observaciones';
      }
      if (IRREVERSIBLE_ACTIONS.has(action.id)) {
        btn.dataset.irreversible = 'true';
      }
      btn.addEventListener('click', () => onActionClick(action));
      elements.actionButtons.appendChild(btn);
    }
  }

  elements.detailHistory.replaceChildren();
  const historyState = store.getHistoryState();

  const renderEventItems = () => {
    for (const ev of events) {
      const li = el('li', 'history-item');
      li.appendChild(el('div', '', `${ev.action} (${ev.previous_status} → ${ev.new_status}) · ${formatDateTime(ev.created_at)}`));
      if (ev.observations) {
        li.appendChild(el('div', 'muted', `Observaciones: ${ev.observations}`));
      }
      elements.detailHistory.appendChild(li);
    }
  };

  if (historyState.status === 'loading') {
    elements.detailHistoryState.className = 'state-box';
    elements.detailHistoryState.textContent = 'Cargando historial de decisiones...';
    elements.detailHistoryEmpty.classList.add('hidden');
    elements.detailHistoryFooter.classList.add('hidden');
  } else if (historyState.status === 'error') {
    elements.detailHistoryState.className = 'alert alert-error';
    elements.detailHistoryState.textContent = historyState.error;
    elements.detailHistoryEmpty.classList.add('hidden');
    elements.detailHistoryFooter.classList.add('hidden');
  } else if (events.length === 0) {
    elements.detailHistoryState.className = 'state-box hidden';
    elements.detailHistoryState.textContent = '';
    elements.detailHistoryEmpty.classList.remove('hidden');
    elements.detailHistoryFooter.classList.add('hidden');
  } else {
    renderEventItems();
    elements.detailHistoryEmpty.classList.add('hidden');
    elements.detailHistoryFooter.classList.remove('hidden');

    if (historyState.status === 'partial_error') {
      elements.detailHistoryState.className = 'alert alert-error';
      elements.detailHistoryState.textContent = `${historyState.error} Se conservan los ${events.length} eventos cargados.`;
      elements.detailHistoryMeta.textContent = `Mostrando ${events.length} eventos (página pendiente de reintento).`;
      elements.btnHistoryLoadMore.classList.remove('hidden');
      elements.btnHistoryLoadMore.disabled = false;
      elements.btnHistoryLoadMore.textContent = 'Reintentar';
    } else if (historyState.status === 'loading_more') {
      elements.detailHistoryState.className = 'state-box hidden';
      elements.detailHistoryState.textContent = '';
      elements.detailHistoryMeta.textContent = `Cargando más eventos (mostrando ${events.length})...`;
      elements.btnHistoryLoadMore.classList.remove('hidden');
      elements.btnHistoryLoadMore.disabled = true;
      elements.btnHistoryLoadMore.textContent = 'Cargando...';
    } else if (historyState.hasMore) {
      elements.detailHistoryState.className = 'state-box hidden';
      elements.detailHistoryState.textContent = '';
      elements.detailHistoryMeta.textContent = `Mostrando ${events.length} eventos (hay más disponibles).`;
      elements.btnHistoryLoadMore.classList.remove('hidden');
      elements.btnHistoryLoadMore.disabled = false;
      elements.btnHistoryLoadMore.textContent = 'Cargar más';
    } else {
      elements.detailHistoryState.className = 'state-box hidden';
      elements.detailHistoryState.textContent = '';
      elements.detailHistoryMeta.textContent = `Historial completo (${events.length} evento${events.length === 1 ? '' : 's'}).`;
      elements.btnHistoryLoadMore.classList.add('hidden');
      elements.btnHistoryLoadMore.disabled = false;
    }
  }
}
