// Selector visual e interactivo de distribuidores Mazda en mapa de México.
// Usa Leaflet + OpenStreetMap (gratuito y sin API key) con fallback automático al mapa SVG offline.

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

const CITY_COORDS = {
  Aguascalientes: { lat: 21.885, lon: -102.291 },
  'Jesús María': { lat: 21.961, lon: -102.343 },
  'San Francisco de los Romo': { lat: 22.075, lon: -102.271 },
  Mexicali: { lat: 32.624, lon: -115.452 },
  Tijuana: { lat: 32.515, lon: -117.038 },
  Ensenada: { lat: 31.866, lon: -116.596 },
  'La Paz': { lat: 24.142, lon: -110.313 },
  'Los Cabos': { lat: 22.891, lon: -109.916 },
  Comondú: { lat: 25.033, lon: -111.671 },
  Campeche: { lat: 19.830, lon: -90.535 },
  Carmen: { lat: 18.644, lon: -91.830 },
  Champotón: { lat: 19.354, lon: -90.722 },
  'Tuxtla Gutiérrez': { lat: 16.752, lon: -93.116 },
  Tapachula: { lat: 14.904, lon: -92.261 },
  'San Cristóbal de las Casas': { lat: 16.737, lon: -92.637 },
  Chihuahua: { lat: 28.633, lon: -106.069 },
  'Ciudad Juárez': { lat: 31.690, lon: -106.424 },
  Delicias: { lat: 28.190, lon: -105.471 },
  'Ciudad de México': { lat: 19.432, lon: -99.133 },
  Coyoacán: { lat: 19.346, lon: -99.161 },
  Azcapotzalco: { lat: 19.487, lon: -99.185 },
  Saltillo: { lat: 25.423, lon: -101.005 },
  Torreón: { lat: 25.543, lon: -103.407 },
  Monclova: { lat: 26.907, lon: -101.421 },
  Colima: { lat: 19.243, lon: -103.724 },
  Manzanillo: { lat: 19.054, lon: -104.318 },
  Tecomán: { lat: 18.911, lon: -103.875 },
  Durango: { lat: 24.027, lon: -104.653 },
  'Gómez Palacio': { lat: 25.561, lon: -103.498 },
  Lerdo: { lat: 25.537, lon: -103.524 },
  Toluca: { lat: 19.282, lon: -99.656 },
  Naucalpan: { lat: 19.478, lon: -99.237 },
  Ecatepec: { lat: 19.601, lon: -99.050 },
  Guanajuato: { lat: 21.019, lon: -101.257 },
  León: { lat: 21.125, lon: -101.686 },
  Irapuato: { lat: 20.678, lon: -101.354 },
  Chilpancingo: { lat: 17.551, lon: -99.505 },
  Acapulco: { lat: 16.853, lon: -99.823 },
  Iguala: { lat: 18.345, lon: -99.539 },
  Pachuca: { lat: 20.101, lon: -98.759 },
  Tulancingo: { lat: 20.083, lon: -98.366 },
  'Tula de Allende': { lat: 20.053, lon: -99.344 },
  Guadalajara: { lat: 20.659, lon: -103.349 },
  Zapopan: { lat: 20.721, lon: -103.391 },
  'Puerto Vallarta': { lat: 20.653, lon: -105.225 },
  Morelia: { lat: 19.706, lon: -101.195 },
  Uruapan: { lat: 19.411, lon: -102.056 },
  Zamora: { lat: 19.985, lon: -102.283 },
  Cuernavaca: { lat: 18.924, lon: -99.221 },
  Jiutepec: { lat: 18.881, lon: -99.177 },
  Cuautla: { lat: 18.812, lon: -98.954 },
  Tepic: { lat: 21.504, lon: -104.894 },
  'Bahía de Banderas': { lat: 20.784, lon: -105.291 },
  Compostela: { lat: 21.239, lon: -104.900 },
  Monterrey: { lat: 25.686, lon: -100.316 },
  Guadalupe: { lat: 25.677, lon: -100.256 },
  'San Nicolás de los Garza': { lat: 25.741, lon: -100.302 },
  'Oaxaca de Juárez': { lat: 17.073, lon: -96.726 },
  'Salina Cruz': { lat: 16.182, lon: -95.195 },
  'Juchitán de Zaragoza': { lat: 16.434, lon: -95.019 },
  Puebla: { lat: 19.041, lon: -98.206 },
  Tehuacán: { lat: 18.463, lon: -97.392 },
  'San Martín Texmelucan': { lat: 19.284, lon: -98.438 },
  'Santiago de Querétaro': { lat: 20.588, lon: -100.389 },
  'San Juan del Río': { lat: 20.388, lon: -99.996 },
  'El Marqués': { lat: 20.640, lon: -100.270 },
  Chetumal: { lat: 18.500, lon: -88.296 },
  Cancún: { lat: 21.161, lon: -86.851 },
  'Playa del Carmen': { lat: 20.629, lon: -87.073 },
  'San Luis Potosí': { lat: 22.156, lon: -100.985 },
  'Ciudad Valles': { lat: 21.988, lon: -99.018 },
  Matehuala: { lat: 23.652, lon: -100.643 },
  Culiacán: { lat: 24.809, lon: -107.394 },
  Mazatlán: { lat: 23.249, lon: -106.411 },
  'Los Mochis': { lat: 25.790, lon: -108.985 },
  Hermosillo: { lat: 29.072, lon: -110.955 },
  'Ciudad Obregón': { lat: 27.482, lon: -109.930 },
  Nogales: { lat: 31.308, lon: -110.942 },
  Villahermosa: { lat: 17.989, lon: -92.947 },
  Cárdenas: { lat: 17.989, lon: -93.376 },
  Comalcalco: { lat: 18.261, lon: -93.224 },
  'Ciudad Victoria': { lat: 23.736, lon: -99.141 },
  Reynosa: { lat: 26.050, lon: -98.297 },
  Tampico: { lat: 22.233, lon: -97.861 },
  Tlaxcala: { lat: 19.318, lon: -98.237 },
  Apizaco: { lat: 19.415, lon: -98.141 },
  Huamantla: { lat: 19.314, lon: -97.924 },
  Xalapa: { lat: 19.543, lon: -96.910 },
  Veracruz: { lat: 19.173, lon: -96.134 },
  Coatzacoalcos: { lat: 18.134, lon: -94.458 },
  Mérida: { lat: 20.967, lon: -89.592 },
  Valladolid: { lat: 20.689, lon: -88.202 },
  Tizimín: { lat: 21.142, lon: -88.151 },
  Zacatecas: { lat: 22.770, lon: -102.583 },
  Fresnillo: { lat: 23.175, lon: -102.868 },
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
// Leaflet 1.9.4 alojado en el portal (frontend/vendor/leaflet): la CSP solo permite scripts y estilos propios.
const LEAFLET_CSS_URL = 'vendor/leaflet/leaflet.css';
const LEAFLET_JS_URL = 'vendor/leaflet/leaflet.js';

const MEXICO_OUTLINE_POINTS = [
  [48, 36], [108, 46], [166, 62], [244, 70], [308, 66], [356, 118],
  [404, 134], [442, 166], [472, 188], [486, 222], [492, 266], [516, 308],
  [544, 344], [588, 368], [626, 356], [656, 322], [708, 308], [732, 316],
  [720, 366], [696, 404], [672, 412], [650, 444], [612, 456], [568, 424],
  [514, 426], [454, 408], [398, 376], [352, 342], [322, 296], [284, 248],
  [248, 198], [218, 152], [186, 114], [148, 164], [188, 226], [162, 246],
  [114, 174], [82, 116], [56, 72],
];

let leafletLoadPromise = null;

function ensureLeafletLoaded() {
  if (typeof window !== 'undefined' && window.L) return Promise.resolve(window.L);
  if (leafletLoadPromise) return leafletLoadPromise;

  leafletLoadPromise = new Promise((resolve) => {
    if (!document.querySelector(`link[href="${LEAFLET_CSS_URL}"]`)) {
      const link = document.createElement('link');
      link.rel = 'stylesheet';
      link.href = LEAFLET_CSS_URL;
      document.head.appendChild(link);
    }

    const script = document.createElement('script');
    script.src = LEAFLET_JS_URL;
    script.async = true;
    const timer = setTimeout(() => resolve(null), 4000);
    script.onload = () => {
      clearTimeout(timer);
      resolve(window.L || null);
    };
    script.onerror = () => {
      clearTimeout(timer);
      resolve(null);
    };
    document.head.appendChild(script);
  });

  return leafletLoadPromise;
}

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

function getBranchCoord(branch, idx = 0) {
  if (typeof branch.latitude === 'number' && typeof branch.longitude === 'number') {
    return { lat: branch.latitude, lon: branch.longitude };
  }
  const cityCoord = CITY_COORDS[branch.city];
  const stateCoord = STATE_COORDS[branch.state] || { lat: 20.6, lon: -100.4 };
  const base = cityCoord || stateCoord;
  if (cityCoord) return base;
  // Ligero offset si dos agencias comparten solo coordenada estatal
  const angle = (idx % 6) * (Math.PI / 3);
  return {
    lat: base.lat + Math.sin(angle) * 0.14,
    lon: base.lon + Math.cos(angle) * 0.14,
  };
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
    leafletBox: document.getElementById('leaflet-map-container'),
    svg: document.getElementById('mexico-map-svg'),
    engineBadge: document.getElementById('map-engine-badge'),
    btnResetZoom: document.getElementById('btn-map-reset'),
    previewCard: document.getElementById('map-preview-card'),
  };

  let activeState = '';
  let searchQuery = '';
  let focusedBranch = null;
  let leafletMap = null;
  let leafletLayer = null;
  let useLeaflet = false;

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

  function renderLeafletMarkers(filteredBranches) {
    if (!leafletMap || !leafletLayer || !window.L) return;
    const L = window.L;
    leafletLayer.clearLayers();

    const selectedCode = selectedCodeProvider();
    const bounds = [];

    const byState = new Map();
    for (const b of filteredBranches) {
      if (!byState.has(b.state)) byState.set(b.state, []);
      byState.get(b.state).push(b);
    }

    const showIndividual = Boolean(activeState || normText(searchQuery).trim().length >= 3 || byState.size <= 4);

    if (!showIndividual) {
      for (const [stName, items] of byState.entries()) {
        const coord = STATE_COORDS[stName];
        if (!coord) continue;
        const hasSel = items.some((b) => b.code === selectedCode);
        // Sin atributo style: la CSP del portal (style-src 'self') lo bloquea; el color va por clase.
        const tone = hasSel || items.length >= 3 ? 'mz-cluster-badge--accent' : 'mz-cluster-badge--dark';
        const icon = L.divIcon({
          className: 'mz-leaflet-cluster',
          html: `<div class="mz-cluster-badge ${tone}">${items.length}</div>`,
          iconSize: [28, 28],
          iconAnchor: [14, 14],
        });
        const marker = L.marker([coord.lat, coord.lon], { icon });
        marker.bindTooltip(`${stName} (${items.length} distribuidores)`, { direction: 'top' });
        marker.on('click', () => {
          activeState = stName;
          els.stateFilter.value = stName;
          render();
          if (items[0]) renderPreviewCard(items[0]);
        });
        marker.addTo(leafletLayer);
        bounds.push([coord.lat, coord.lon]);
      }
      if (bounds.length > 0) {
        leafletMap.fitBounds(bounds, { padding: [36, 36], maxZoom: 6 });
      }
      return;
    }

    filteredBranches.forEach((b, idx) => {
      const coord = getBranchCoord(b, idx);
      const isFocus = (focusedBranch && focusedBranch.code === b.code) || b.code === selectedCode;
      const marker = L.circleMarker([coord.lat, coord.lon], {
        radius: isFocus ? 10 : 7,
        color: '#ffffff',
        weight: 2.5,
        fillColor: isFocus ? '#9e1b32' : '#1e3a5f',
        fillOpacity: 0.95,
      });
      marker.bindTooltip(`${b.name || b.code} · ${b.city}`, { direction: 'top' });
      marker.on('click', () => {
        renderPreviewCard(b);
        renderLeafletMarkers(filteredBranches);
      });
      marker.addTo(leafletLayer);
      bounds.push([coord.lat, coord.lon]);
    });

    if (bounds.length === 1) {
      leafletMap.setView(bounds[0], 11);
    } else if (bounds.length > 1) {
      leafletMap.fitBounds(bounds, { padding: [42, 42], maxZoom: 11 });
    }
  }

  function renderMapSvg(filteredBranches) {
    const svg = els.svg;
    svg.textContent = '';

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
            fill: hasSelected ? 'rgba(158, 27, 50, 0.18)' : 'rgba(30, 58, 95, 0.14)',
          }),
        );
        g.appendChild(
          createSvgEl('circle', {
            cx: x,
            cy: y,
            r: 13,
            fill: hasSelected || items.length >= 3 ? '#9e1b32' : '#1e3a5f',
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

    filteredBranches.forEach((b, idx) => {
      const coord = getBranchCoord(b, idx);
      const { x, y } = projectLonLat(coord.lon, coord.lat);
      const px = Math.min(770, Math.max(30, x));
      const py = Math.min(490, Math.max(30, y));
      const isFocus = (focusedBranch && focusedBranch.code === b.code) || b.code === selectedCode;

      const g = createSvgEl('g', { class: 'map-pin', tabindex: '0', role: 'button' });
      g.setAttribute('aria-label', `${b.name} en ${b.city}, ${b.state}`);
      g.appendChild(
        createSvgEl('circle', {
          cx: px,
          cy: py,
          r: isFocus ? 11 : 8,
          fill: isFocus ? '#9e1b32' : '#1e3a5f',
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

    if (useLeaflet && leafletMap) {
      renderLeafletMarkers(filtered);
    } else {
      renderMapSvg(filtered);
    }
  }

  async function initLeafletOrFallback() {
    if (!els.leafletBox) return;
    const L = await ensureLeafletLoaded();
    if (!L) {
      useLeaflet = false;
      els.leafletBox.classList.add('hidden');
      els.svg.classList.remove('hidden');
      if (els.engineBadge) els.engineBadge.textContent = 'Vista esquemática offline';
      render();
      return;
    }

    useLeaflet = true;
    els.svg.classList.add('hidden');
    els.leafletBox.classList.remove('hidden');
    if (els.engineBadge) els.engineBadge.textContent = 'OpenStreetMap';

    if (!leafletMap) {
      leafletMap = L.map(els.leafletBox, {
        center: [23.6, -102.5],
        zoom: 5,
        zoomControl: true,
      });
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; OpenStreetMap',
        maxZoom: 18,
      }).addTo(leafletMap);
      leafletLayer = L.layerGroup().addTo(leafletMap);
    }

    setTimeout(() => {
      if (leafletMap) leafletMap.invalidateSize();
      render();
    }, 60);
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
    void initLeafletOrFallback();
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
