export function filterRequests(requests, filters) {
  const list = Array.isArray(requests) ? requests : [];
  const folio = String(filters.folio || '').trim().toLowerCase();
  const status = String(filters.status || '').trim();
  const modality = String(filters.modality || '').trim();
  const priority = String(filters.priority || '').trim();
  const date = String(filters.date || '').trim();
  const dealerId = String(filters.dealerId || '').trim();

  return list.filter((req) => {
    if (folio && !String(req.request_number || '').toLowerCase().includes(folio)) {
      return false;
    }
    if (status && req.status !== status) {
      return false;
    }
    if (modality && req.service_type !== modality) {
      return false;
    }
    if (priority === 'critical' && !req.is_safety_critical) {
      return false;
    }
    if (priority === 'normal' && req.is_safety_critical) {
      return false;
    }
    if (date) {
      const reqDate = String(req.created_at || '').slice(0, 10);
      if (reqDate !== date) return false;
    }
    if (dealerId && req.dealer_id !== dealerId) {
      return false;
    }
    return true;
  });
}

export function createRequestsStore() {
  let historySeq = 0;
  const state = {
    advisorProfile: null,
    dealers: [],
    services: [],
    requests: [],
    slots: [],
    appointments: [],
    holds: [],
    dealerServices: [],
    events: [],
    requestEvents: null,
    dashboardWarnings: [],
    selectedRequestId: null,
    selectedEvents: [],
    historyStatus: 'idle',
    historyError: '',
    historyHasMore: false,
    historyNextOffset: 0,
    historyToken: 0,
    filters: {
      folio: '',
      status: '',
      priority: '',
      modality: '',
      date: '',
      dealerId: ''
    }
  };

  function resetHistory(status = 'idle') {
    historySeq += 1;
    state.selectedEvents = [];
    state.historyStatus = status;
    state.historyError = '';
    state.historyHasMore = false;
    state.historyNextOffset = 0;
    state.historyToken = historySeq;
    return historySeq;
  }

  return {
    getState() {
      return state;
    },
    setWorkspaceData(data) {
      state.advisorProfile = data.advisorProfile;
      state.dealers = data.dealers;
      state.services = Array.isArray(data.services) ? data.services : [];
      state.requests = data.requests;
      state.slots = data.slots;
      state.appointments = data.appointments;
      state.holds = Array.isArray(data.holds) ? data.holds : [];
      state.dealerServices = Array.isArray(data.dealerServices) ? data.dealerServices : [];
      state.events = Array.isArray(data.events) ? data.events : [];
      state.requestEvents = Array.isArray(data.requestEvents) ? data.requestEvents : null;
      state.dashboardWarnings = Array.isArray(data.dashboardWarnings) ? data.dashboardWarnings : [];
      if (state.selectedRequestId && !state.requests.some((r) => r.id === state.selectedRequestId)) {
        state.selectedRequestId = null;
        resetHistory('idle');
      }
    },
    resetWorkspace() {
      state.advisorProfile = null;
      state.dealers = [];
      state.services = [];
      state.requests = [];
      state.slots = [];
      state.appointments = [];
      state.holds = [];
      state.dealerServices = [];
      state.events = [];
      state.requestEvents = null;
      state.dashboardWarnings = [];
      state.selectedRequestId = null;
      state.filters.folio = '';
      state.filters.status = '';
      state.filters.priority = '';
      state.filters.modality = '';
      state.filters.date = '';
      state.filters.dealerId = '';
      resetHistory('idle');
    },
    setFilters(partial) {
      Object.assign(state.filters, partial);
    },
    getFilteredRequests() {
      return filterRequests(state.requests, state.filters);
    },
    selectRequest(id) {
      state.selectedRequestId = id;
      return resetHistory(id ? 'loading' : 'idle');
    },
    beginHistoryPage(append = false) {
      if (!state.selectedRequestId) return null;
      if (!append) {
        return resetHistory('loading');
      }
      historySeq += 1;
      state.historyToken = historySeq;
      state.historyStatus = 'loading_more';
      state.historyError = '';
      return historySeq;
    },
    setHistoryPageLoaded(requestId, token, { events, hasMore, nextOffset }) {
      if (state.selectedRequestId !== requestId || state.historyToken !== token) {
        return false;
      }
      const incoming = Array.isArray(events) ? events : [];
      const seen = new Set(state.selectedEvents.map((e) => e.id));
      const merged = [...state.selectedEvents];
      for (const ev of incoming) {
        if (ev && !seen.has(ev.id)) {
          seen.add(ev.id);
          merged.push(ev);
        }
      }
      merged.sort((a, b) => {
        const cmp = String(b.created_at || '').localeCompare(String(a.created_at || ''));
        if (cmp !== 0) return cmp;
        return String(b.id || '').localeCompare(String(a.id || ''));
      });
      state.selectedEvents = merged;
      state.historyHasMore = Boolean(hasMore);
      state.historyNextOffset = Number.isFinite(Number(nextOffset)) ? Number(nextOffset) : merged.length;
      state.historyStatus = 'loaded';
      state.historyError = '';
      return true;
    },
    setHistoryPageError(requestId, token, message) {
      if (state.selectedRequestId !== requestId || state.historyToken !== token) {
        return false;
      }
      state.historyStatus = state.selectedEvents.length > 0 ? 'partial_error' : 'error';
      state.historyError = message || 'Error al consultar el historial de decisiones.';
      return true;
    },
    getHistoryState() {
      return {
        status: state.historyStatus,
        error: state.historyError,
        events: state.selectedEvents,
        hasMore: state.historyHasMore,
        nextOffset: state.historyNextOffset
      };
    },
    getRequestByFolio(folio) {
      const key = String(folio || '').trim().toLowerCase();
      if (!key) return null;
      return state.requests.find((r) => String(r.request_number || '').toLowerCase() === key) || null;
    },
    getSelectedRequest() {
      return state.requests.find((r) => r.id === state.selectedRequestId) || null;
    },
    getDealerById(dealerId) {
      return state.dealers.find((d) => d.id === dealerId) || null;
    },
    getServiceById(serviceId) {
      if (!serviceId) return null;
      return state.services.find((s) => s.id === serviceId) || null;
    },
    getAvailableSlotsForRequest(req) {
      if (!req) return [];
      return state.slots.filter((s) =>
        s.dealer_id === req.dealer_id &&
        s.is_active &&
        Number(s.reserved_count) < Number(s.capacity)
      );
    },
    getConfirmedAppointmentForRequest(requestId) {
      return state.appointments.find((a) => a.request_id === requestId && a.status === 'confirmed') || null;
    },
    getActiveHoldForRequest(requestId) {
      return state.holds.find((h) => h.request_id === requestId && h.status === 'active') || null;
    },
    getSlotById(slotId) {
      if (!slotId) return null;
      return state.slots.find((s) => s.id === slotId) || null;
    },
    getEventsForRequest(requestId) {
      return state.selectedRequestId === requestId ? state.selectedEvents : [];
    }
  };
}
