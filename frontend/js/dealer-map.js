// Selector visual e interactivo de distribuidores Mazda en mapa de México.
// 100% autocontenido (SVG + proyección geográfica, sin dependencias externas ni violación de CSP).

const STATE_COORDS = {
  'Baja California': { lat: 30.8, lon: -115.2 },
  'Baja California Sur': { lat: 25.6, lon: -111.7 },
  Sonora: { lat: 29.4, lon: -110.9 },
  Chihuahua: { lat: 28.6, lon: -106.1 },
  Coahuila: { lat: 26.9, lon: -101.5 },
  'Nuevo León': { lat: 25.7, lon: -100.3 },
  Tamaulipas: { lat: 24.2, lon: -98.5 },
  Sinaloa: { lat: 24.8, lon: -107.4 },
  Durango: { lat: 24.0, lon: -104.6 },
  Zacatecas: { lat: 22.8, lon: -102.6 },
  'San Luis Potosí': { lat: 22.2, lon: -100.9 },
  Nayarit: { lat: 21.6, lon: -104.9 },
  Aguascalientes: { lat: 21.9, lon: -102.3 },
  Jalisco: { lat: 20.6, lon: -103.4 },
  Guanajuato: { lat: 21.0, lon: -101.2 },
  Querétaro: { lat: 20.6, lon: -100.4 },
  Hidalgo: { lat: 20.1, lon: -98.8 },
  Colima: { lat: 19.2, lon: -103.7 },
  Michoacán: { lat: 19.7, lon: -101.2 },
  'Estado de México': { lat: 19.4, lon: -99.5 },
  'Ciudad de México': { lat: 19.43, lon: -99.13 },
  Morelos: { lat: 18.9, lon: -99.2 },
  Tlaxcala: { lat: 19.3, lon: -98.2 },
  Puebla: { lat: 19.0, lon: -98.2 },
  Veracruz: { lat: 19.2, lon: -96.2 },
  Guerrero: { lat: 17.6, lon: -99.5 },
  Oaxaca: { lat: 17.1, lon: -96.7 },
  Tabasco: { lat: 17.9, lon: -92.9 },
  Chiapas: { lat: 16.7, lon: -93.1 },
  Campeche: { lat: 19.8, lon: -90.5 },
  Yucatán: { lat: 20.9, lon: -89.6 },
  'Quintana Roo': { lat: 20.6, lon: -87.1 },
};

const CP_PREFIX_STATE = [
  [1, 16, 'Ciudad de México'],
  [20, 20, 'Aguascalientes'],
  [21, 22, 'Baja California'],
  [23, 23, 'Baja California Sur'],
  [24, 24, 'Campeche'],
  [25, 27, 'Coahuila'],
  [28, 28, 'Colima'],
  [29, 30, 'Chiapas'],
  [31, 33, 'Chihuahua'],
  [34, 35, 'Durango'],
  [36, 38, 'Guanajuato'],
  [39, 41, 'Guerrero'],
  [42, 43, 'Hidalgo'],
  [44, 49, 'Jalisco'],
  [50, 57, 'Estado de México'],
  [58, 61, 'Michoacán'],
  [62, 62, 'Morelos'],
  [63, 63, 'Nayarit'],
  [64, 67, 'Nuevo León'],
  [68, 71, 'Oaxaca'],
  [72, 75, 'Puebla'],
  [76, 76, 'Querétaro'],
  [77, 77, 'Quintana Roo'],
  [78, 79, 'San Luis Potosí'],
  [80, 82, 'Sinaloa'],
  [83, 85, 'Sonora'],
  [86, 86, 'Tabasco'],
  [87, 89, 'Tamaulipas'],
  [90, 90, 'Tlaxcala'],
  [91, 96, 'Veracruz'],
  [97, 97, 'Yucatán'],
  [98, 99, 'Zacatecas'],
];

const SVG_NS = 'http://www.w3.org/2000/svg';

// Silueta estilizada de la República Mexicana en el mismo espacio proyectado (800x520)
const MEXICO_OUTLINE_POINTS = [
  [48, 36], [108, 46], [166, 62], [244, 70], [308, 66], [356, 118],
  [404, 134], [442, 166], [472, 188], [486, 222], [492, 266], [516, 308],
  [544, 344], [588, 368], [626, 356], [656, 322], [708, 308], [732, 316],
  [720, 366], [696, 404], [672, 412], [650, 444], [612, 456], [568, 424],
  [514, 426], [454, 408], [398, 376], [352, 342], [322, 296], [284, 248],
  [248, 198], [218, 152], [186, 114], [148, 164], [188, 226], [162, 246],
  [114, 174], [82, 116], [56, 72],
];

function normText(s) {
  return String(s || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
}

export function resolveStateFromPostalCode(cp) {
  const digits = String(cp || '').replace(/\D/g, '');
  if (digits.length < 2) return null;
  const prefix = Number.parseInt(digits.slice(0, 2), 10);
  if (Number.isNaN(prefix)) return null;
  for (const [minP, maxP, stateName] of CP_PREFIX_STATE) {
    if (prefix >= minP && prefix <= maxP) return stateName;
  }
  return null;
}

function projectLonLat(lon, lat) {
  const minLon = -118.0;
  const maxLon = -86.0;
  const minLat = 14.0;
  const maxLat = 33.2;
  const x = ((lon - minLon) / (maxLon - minLon)) * 740 + 30;
  const y = ((maxLat - lat) / (maxLat - minLat)) * 460 + 30;
  return { x, y };
}

function createSvgEl(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  return el;
}

export function initDealerMapController({
  branchesProvider,
  onSelectBranch,
  selectedCodeProvider,
}) {
  const els = {
    modal: document.getElementById('dealer-map-modal'),
    btnClose: document.getElementById('btn-close-map'),
    search: document.getElementById('map-search'),
    stateFilter: document.getElementById('map-state-filter'),
    count: document.getElementById('map-results-count'),
    list: document.getElementById('map-dealer-list'),
    svg: document.getElementById('mexico-map-svg'),
    btnResetZoom: document.getElementById('btn-map-reset'),
    previewCard: document.getElementById('map-preview-card'),
  };

  let activeState = '';
  let searchQuery = '';
  let focusedBranch = null;

  function populateStatesDropdown() {
    const branches = branchesProvider();
    const states = Array.from(new Set(branches.map((b) => b.state).filter(Boolean))).sort((a, b) =>
      a.localeCompare(b, 'es'),
    );
    els.stateFilter.textContent = '';
    const allOpt = document.createElement('option');
    allOpt.value = '';
    allOpt.textContent = `Todos los estados (${branches.length})`;
    els.stateFilter.appendChild(allOpt);

    for (const st of states) {
      const count = branches.filter((b) => b.state === st).length;
      const opt = document.createElement('option');
      opt.value = st;
      opt.textContent = `${st} (${count})`;
      els.stateFilter.appendChild(opt);
    }
  }

  function getFilteredBranches() {
    const branches = branchesProvider();
    const q = normText(searchQuery).trim();
    const cpMatch = q.match(/\b(\d{5})\b/);
    const cpState = cpMatch ? resolveStateFromPostalCode(cpMatch[1]) : null;

    return branches.filter((b) => {
      if (activeState && b.state !== activeState) return false;
      if (!q) return true;
      if (cpState && b.state === cpState) return true;
      const hay = normText([b.name, b.code, b.city, b.state, b.address, b.postal_code].filter(Boolean).join(' '));
      return hay.includes(q);
    });
  }

  function renderPreviewCard(branch) {
    focusedBranch = branch || null;
    if (!branch) {
      els.previewCard.classList.add('hidden');
      els.previewCard.textContent = '';
      return;
    }

    els.previewCard.classList.remove('hidden');
    els.previewCard.textContent = '';

    const title = document.createElement('strong');
    title.textContent = branch.name || branch.code;
    els.previewCard.appendChild(title);

    const loc = document.createElement('div');
    loc.className = 'map-preview-meta';
    const cpTxt = branch.postal_code ? ` · C.P. ${branch.postal_code}` : '';
    const addrTxt = branch.address ? `${branch.address} · ` : '';
    loc.textContent = `${addrTxt}${branch.city}, ${branch.state}${cpTxt}`;
    els.previewCard.appendChild(loc);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn-primary map-preview-btn';
    btn.textContent = 'Elegir este distribuidor';
    btn.addEventListener('click', () => {
      onSelectBranch(branch);
      close();
    });
    els.previewCard.appendChild(btn);
  }

  function renderMapSvg(filteredBranches) {
    const svg = els.svg;
    svg.textContent = '';

    // Fondo mar + cuadrícula sutil
    svg.appendChild(createSvgEl('rect', { x: 0, y: 0, width: 800, height: 520, fill: '#eef3f6' }));
    const polyPts = MEXICO_OUTLINE_POINTS.map(([px, py]) => `${px},${py}`).join(' ');
    svg.appendChild(
      createSvgEl('polygon', {
        points: polyPts,
        fill: '#dde5df',
        stroke: '#94a3b8',
        'stroke-width': 2,
        'stroke-linejoin': 'round',
      }),
    );

    const selectedCode = selectedCodeProvider();
    const byState = new Map();
    for (const b of filteredBranches) {
      if (!byState.has(b.state)) byState.set(b.state, []);
      byState.get(b.state).push(b);
    }

    const showIndividualPins = Boolean(activeState || normText(searchQuery).trim().length >= 3 || byState.size <= 4);

    if (!showIndividualPins) {
      // Modo clusters por estado (como localizar-distribuidor)
      for (const [stName, items] of byState.entries()) {
        const coord = STATE_COORDS[stName];
        if (!coord) continue;
        const { x, y } = projectLonLat(coord.lon, coord.lat);
        const hasSelected = items.some((b) => b.code === selectedCode);

        const g = createSvgEl('g', { class: 'map-cluster', tabindex: '0', role: 'button' });
        g.setAttribute('aria-label', `${stName}: ${items.length} distribuidores`);

        g.appendChild(
          createSvgEl('circle', {
            cx: x,
            cy: y,
            r: 20,
            fill: hasSelected ? 'rgba(158, 27, 50, 0.18)' : 'rgba(20, 24, 31, 0.12)',
          }),
        );
        g.appendChild(
          createSvgEl('circle', {
            cx: x,
            cy: y,
            r: 13,
            fill: hasSelected || items.length >= 3 ? '#9e1b32' : '#14181f',
            stroke: '#ffffff',
            'stroke-width': 2,
          }),
        );
        const txt = createSvgEl('text', {
          x,
          y: y + 4,
          'text-anchor': 'middle',
          fill: '#ffffff',
          'font-size': 11,
          'font-weight': 700,
        });
        txt.textContent = String(items.length);
        g.appendChild(txt);

        const pickState = () => {
          activeState = stName;
          els.stateFilter.value = stName;
          render();
          if (items[0]) renderPreviewCard(items[0]);
        };
        g.addEventListener('click', pickState);
        g.addEventListener('keydown', (ev) => {
          if (ev.key === 'Enter' || ev.key === ' ') {
            ev.preventDefault();
            pickState();
          }
        });
        svg.appendChild(g);
      }
      return;
    }

    // Modo pines individuales por agencia
    for (const [stName, items] of byState.entries()) {
      const coord = STATE_COORDS[stName] || { lat: 20.6, lon: -100.4 };
      const base = projectLonLat(coord.lon, coord.lat);
      const count = items.length;

      items.forEach((b, idx) => {
        const angle = (idx / Math.max(count, 1)) * Math.PI * 2;
        const radius = count > 1 ? 18 : 0;
        const px = Math.min(770, Math.max(30, base.x + Math.cos(angle) * radius));
        const py = Math.min(490, Math.max(30, base.y + Math.sin(angle) * radius));
        const isFocus = (focusedBranch && focusedBranch.code === b.code) || b.code === selectedCode;

        const g = createSvgEl('g', { class: 'map-pin', tabindex: '0', role: 'button' });
        g.setAttribute('aria-label', `${b.name} en ${b.city}, ${b.state}`);
        g.appendChild(
          createSvgEl('circle', {
            cx: px,
            cy: py,
            r: isFocus ? 11 : 8,
            fill: isFocus ? '#9e1b32' : '#14181f',
            stroke: '#ffffff',
            'stroke-width': 2.5,
          }),
        );
        const label = createSvgEl('text', {
          x: px,
          y: py - 14,
          'text-anchor': 'middle',
          fill: '#14181f',
          'font-size': 11,
          'font-weight': isFocus ? 700 : 600,
        });
        label.textContent = b.city || b.code;
        g.appendChild(label);

        const pickPin = () => {
          renderPreviewCard(b);
          renderMapSvg(filteredBranches);
        };
        g.addEventListener('click', pickPin);
        g.addEventListener('keydown', (ev) => {
          if (ev.key === 'Enter' || ev.key === ' ') {
            ev.preventDefault();
            pickPin();
          }
        });
        svg.appendChild(g);
      });
    }
  }

  function render() {
    const filtered = getFilteredBranches();
    els.count.textContent = `${filtered.length} distribuidor(es) encontrado(s)`;
    els.list.textContent = '';

    const selectedCode = selectedCodeProvider();
    for (const b of filtered) {
      const li = document.createElement('li');
      li.className = `map-dealer-card${b.code === selectedCode ? ' selected' : ''}`;

      const head = document.createElement('div');
      head.className = 'map-dealer-title';
      head.textContent = b.name || b.code;
      li.appendChild(head);

      const meta = document.createElement('div');
      meta.className = 'map-dealer-meta';
      const cp = b.postal_code ? ` · C.P. ${b.postal_code}` : '';
      const addr = b.address ? `${b.address} · ` : '';
      meta.textContent = `${addr}${b.city}, ${b.state}${cp}`;
      li.appendChild(meta);

      const actions = document.createElement('div');
      actions.className = 'map-dealer-actions';

      const locateBtn = document.createElement('button');
      locateBtn.type = 'button';
      locateBtn.className = 'btn-link';
      locateBtn.textContent = 'Ver en mapa';
      locateBtn.addEventListener('click', () => {
        activeState = b.state;
        els.stateFilter.value = b.state;
        renderPreviewCard(b);
        render();
      });

      const pickBtn = document.createElement('button');
      pickBtn.type = 'button';
      pickBtn.className = 'btn-map-select';
      pickBtn.textContent = 'Seleccionar';
      pickBtn.addEventListener('click', () => {
        onSelectBranch(b);
        close();
      });

      actions.appendChild(locateBtn);
      actions.appendChild(pickBtn);
      li.appendChild(actions);
      els.list.appendChild(li);
    }

    renderMapSvg(filtered);
  }

  function open() {
    populateStatesDropdown();
    const current = branchesProvider().find((b) => b.code === selectedCodeProvider()) || null;
    activeState = '';
    searchQuery = '';
    els.search.value = '';
    els.stateFilter.value = '';
    renderPreviewCard(current);
    els.modal.classList.remove('hidden');
    els.modal.setAttribute('aria-hidden', 'false');
    render();
    els.search.focus();
  }

  function close() {
    els.modal.classList.add('hidden');
    els.modal.setAttribute('aria-hidden', 'true');
  }

  els.btnClose.addEventListener('click', close);
  els.modal.addEventListener('click', (ev) => {
    if (ev.target === els.modal) close();
  });
  els.search.addEventListener('input', () => {
    searchQuery = els.search.value;
    render();
  });
  els.stateFilter.addEventListener('change', () => {
    activeState = els.stateFilter.value;
    render();
  });
  els.btnResetZoom.addEventListener('click', () => {
    activeState = '';
    searchQuery = '';
    els.search.value = '';
    els.stateFilter.value = '';
    renderPreviewCard(null);
    render();
  });

  return { open, close };
}
