export function filterRequests(requests, filters) {
  const list = Array.isArray(requests) ? requests : [];
  const folio = String(filters.folio || '').trim().toLowerCase();
  const status = String(filters.status || '').trim();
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
  const state = {
    advisorProfile: null,
    dealers: [],
    requests: [],
    slots: [],
    appointments: [],
    events: [],
    selectedRequestId: null,
    filters: {
      folio: '',
      status: '',
      priority: '',
      date: '',
      dealerId: ''
    }
  };

  return {
    getState() {
      return state;
    },
    setWorkspaceData(data) {
      state.advisorProfile = data.advisorProfile;
      state.dealers = data.dealers;
      state.requests = data.requests;
      state.slots = data.slots;
      state.appointments = data.appointments;
      state.events = data.events;
      if (state.selectedRequestId && !state.requests.some((r) => r.id === state.selectedRequestId)) {
        state.selectedRequestId = null;
      }
    },
    setFilters(partial) {
      Object.assign(state.filters, partial);
    },
    getFilteredRequests() {
      return filterRequests(state.requests, state.filters);
    },
    selectRequest(id) {
      state.selectedRequestId = id;
    },
    getSelectedRequest() {
      return state.requests.find((r) => r.id === state.selectedRequestId) || null;
    },
    getDealerById(dealerId) {
      return state.dealers.find((d) => d.id === dealerId) || null;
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
    getEventsForRequest(requestId) {
      return state.events.filter((e) => e.request_id === requestId);
    }
  };
}
