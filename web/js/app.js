import { NumberGrid, updatePickRing, renderPickedStrip } from './grid.js';
import { ApiClient } from './api-client.js';
import { ChartsPanel } from './charts.js';
import { HistoryPanel } from './history.js';
import { DrawVisualizer } from './draw-visualizer.js';
import { wireAnalysisPanel } from './analysis.js?v=20260521-horizons';
import { wireSimulatorPanel } from './simulator.js?v=20260521-horizons';

const PRIZE_COPY = {
  10: { text: '¡PREMIO MAYOR! RD$ 25,000,000', cls: 'has-prize win-big' },
  9: { text: '¡Ganaste! RD$ 150,000', cls: 'has-prize' },
  8: { text: '¡Ganaste! RD$ 10,000', cls: 'has-prize' },
  7: { text: '¡Ganaste! RD$ 1,000', cls: 'has-prize' },
  6: { text: '¡Ganaste! RD$ 300', cls: 'has-prize' },
  5: { text: 'Recuperas: RD$ 60', cls: 'has-prize' },
  0: { text: 'Consolación: RD$ 80', cls: 'consolation' },
};

const api = new ApiClient();
const pickCountEl = document.getElementById('pick-count');
const pickRingEl = document.getElementById('pick-ring-fill');
const pickedStripEl = document.getElementById('picked-strip');
const btnSimulate = document.getElementById('btn-simulate');
const drawProgress = document.getElementById('draw-progress');
const hitsDisplay = document.getElementById('hits-display');
const prizeMessage = document.getElementById('prize-message');
const matchedChips = document.getElementById('matched-chips');
const drawnList = document.getElementById('drawn-list');
const drawMeta = document.getElementById('draw-meta');
const auditFields = document.getElementById('audit-fields');
const drawnDetails = document.getElementById('drawn-details');
const auditDetails = document.getElementById('audit-details');
const resultHero = document.getElementById('result-hero');
const resultPanel = document.querySelector('.panel-result--live');
const drawVisualizer = new DrawVisualizer(drawProgress);

let pickUiRaf = 0;
let selectedPhysicsProfile = 'fast';

const grid = new NumberGrid(document.getElementById('number-grid'), {
  onChange: (picks) => {
    cancelAnimationFrame(pickUiRaf);
    pickUiRaf = requestAnimationFrame(() => {
      pickCountEl.textContent = String(picks.length);
      updatePickRing(picks.length, pickRingEl);
      renderPickedStrip(picks, pickedStripEl);
      btnSimulate.disabled = picks.length !== 10;
    });
  },
});

const charts = new ChartsPanel(api);
const historyPanel = new HistoryPanel(api, document.getElementById('history-list'), {
  onSelectDraw: async (draw) => {
    const picks = grid.getPicks();
    if (picks.length !== 10) {
      prizeMessage.textContent = 'Selecciona 10 números para comparar con el historial';
      return;
    }
    await showTicketResult(picks, draw.numbers, draw);
  },
});

let onAnalysisTabShow = null;
let onSimulatorTabShow = null;
wireAnalysisPanel(api, charts, {
  onTabShow: (cb) => {
    onAnalysisTabShow = cb;
  },
});
wireSimulatorPanel(api, {
  onTabShow: (cb) => {
    onSimulatorTabShow = cb;
  },
});

function setDrawing(active) {
  document.body.classList.toggle('sorteo-running', active);
  drawProgress.classList.toggle('hidden', !active);
  drawProgress.classList.toggle('is-active', active);
  drawProgress.setAttribute('aria-hidden', active ? 'false' : 'true');
  resultPanel?.classList.toggle('draw-active', active);
  grid.setLocked(active);
  btnSimulate.disabled = active || grid.getPicks().length !== 10;
  document.getElementById('btn-clear').disabled = active;
  document.getElementById('btn-quick').disabled = active;
  if (active) drawVisualizer.start();
  else drawVisualizer.stop();
}

function formatPrize(rd) {
  return `RD$ ${Number(rd).toLocaleString('es-DO', { maximumFractionDigits: 0 })}`;
}

async function showTicketResult(picks, drawn, drawMetaInfo = null) {
  const ticket = await api.evaluateTicket(picks, drawn);
  const hits = ticket.hits;

  hitsDisplay.textContent = String(hits);
  hitsDisplay.classList.toggle('win-big', hits >= 8);
  resultHero?.classList.add('has-result');

  const noPrize = hits >= 1 && hits <= 4;
  const copy = noPrize ? null : PRIZE_COPY[hits];
  prizeMessage.className = 'prize-message';
  if (noPrize) {
    prizeMessage.textContent = 'Sin premio en esta jugada. Sigue intentando.';
  } else if (copy) {
    prizeMessage.classList.add(...copy.cls.split(' '));
    prizeMessage.textContent = copy.text;
  } else if (ticket.prize_rd > 0) {
    prizeMessage.classList.add('has-prize');
    prizeMessage.textContent = `Premio: ${formatPrize(ticket.prize_rd)}`;
  } else {
    prizeMessage.textContent = 'Sin premio en esta jugada. Sigue intentando.';
  }

  grid.applyDrawResult(drawn, picks);

  if (ticket.hit_numbers?.length) {
    matchedChips.hidden = false;
    matchedChips.textContent = '';
    const frag = document.createDocumentFragment();
    for (const n of ticket.hit_numbers) {
      const el = document.createElement('span');
      el.className = 'match-ball';
      el.textContent = String(n);
      frag.appendChild(el);
    }
    matchedChips.appendChild(frag);
  } else {
    matchedChips.hidden = true;
    matchedChips.textContent = '';
  }

  const pickSet = new Set(ticket.hit_numbers || []);
  const parts = [];
  for (let i = 0; i < drawn.length; i++) {
    const n = drawn[i];
    const hit = pickSet.has(n) ? ' is-hit' : '';
    parts.push(`<li class="${hit.trim()}"><span class="ord">${i + 1}</span>${n}</li>`);
  }
  drawnList.innerHTML = parts.join('');

  if (drawMetaInfo) {
    drawMeta.textContent = `· ${drawMetaInfo.duration_s?.toFixed?.(1) ?? '?'}s`;
    auditFields.innerHTML = buildAudit(drawMetaInfo);
    drawnDetails.open = true;
    auditDetails.open = true;
  }

  requestAnimationFrame(() => {
    resultHero?.scrollIntoView({ behavior: 'auto', block: 'nearest' });
  });
}

function buildAudit(draw) {
  const fb = draw.fallback_total ?? 0;
  return `
    <dt>Draw ID</dt><dd class="mono">${draw.draw_id}</dd>
    <dt>Perfil</dt><dd>${draw.physics_profile || 'fast'}</dd>
    <dt>Semilla</dt><dd class="mono">${draw.entropy_seed_hex}</dd>
    <dt>Ticks</dt><dd>${draw.physics_ticks}</dd>
    <dt>Backend</dt><dd>${draw.backend_name}</dd>
    <dt>Fallback</dt><dd>${fb} (nearest ${draw.fallback_nearest_count ?? 0}, emergent ${draw.fallback_emergent_count ?? 0})</dd>
    <dt>Tiempo</dt><dd>${draw.timestamp}</dd>
  `;
}

function setPhysicsProfile(profile) {
  selectedPhysicsProfile = profile;
  document.querySelectorAll('.profile-pill').forEach((btn) => {
    const on = btn.dataset.profile === profile;
    btn.classList.toggle('is-active', on);
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
  const label = profile === 'realistic' ? 'Lanzar sorteo realista' : 'Lanzar sorteo rápido';
  const lbl = btnSimulate?.querySelector('.btn-label');
  if (lbl) lbl.textContent = label;
}

document.querySelectorAll('.profile-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    if (document.body.classList.contains('sorteo-running')) return;
    setPhysicsProfile(btn.dataset.profile);
  });
});
setPhysicsProfile('fast');

function scheduleIdle(fn) {
  if ('requestIdleCallback' in window) {
    requestIdleCallback(fn, { timeout: 2000 });
  } else {
    setTimeout(fn, 50);
  }
}

document.getElementById('btn-clear').addEventListener('click', () => {
  grid.clear();
  hitsDisplay.textContent = '—';
  hitsDisplay.classList.remove('win-big');
  resultHero?.classList.remove('has-result');
  prizeMessage.className = 'prize-message';
  prizeMessage.textContent = 'Completa tu jugada y lanza el sorteo';
  matchedChips.hidden = true;
  matchedChips.textContent = '';
  drawnList.innerHTML = '';
  drawMeta.textContent = '';
  auditFields.innerHTML = '';
  if (drawnDetails) drawnDetails.open = false;
  if (auditDetails) auditDetails.open = false;
});

document.getElementById('btn-quick').addEventListener('click', () => grid.quickPick());

document.getElementById('btn-simulate').addEventListener('click', async () => {
  const picks = grid.getPicks();
  if (picks.length !== 10) return;

  grid.resetDrawVisuals();
  resultHero?.classList.remove('has-result');
  setDrawing(true);
  const hint = document.querySelector('[data-draw-stage-hint]');
  const note = drawProgress?.querySelector('.draw-progress-note');
  if (selectedPhysicsProfile === 'realistic') {
    if (hint) hint.textContent = 'Perfil realista: premezcla + succión física (~10–15 min)';
    if (note) note.textContent = 'Puede tardar varios minutos. No cierres la página.';
  } else {
    if (hint) hint.textContent = 'Agitando 80 bolos en el cilindro';
    if (note) note.textContent = 'Suele tardar unos segundos. No cierres la página.';
  }

  try {
    const draw = await api.runDraw(selectedPhysicsProfile);
    await showTicketResult(picks, draw.numbers, draw);

    const badge = document.getElementById('backend-badge');
    if (badge) badge.textContent = draw.backend_name || 'physics';

    scheduleIdle(() => {
      charts.refreshFrequencyOnly();
      historyPanel.refresh();
      refreshSimulatorHistories();
    });
  } catch (err) {
    prizeMessage.className = 'prize-message';
    prizeMessage.textContent = `Error: ${err.message}`;
    hitsDisplay.textContent = '!';
  } finally {
    setDrawing(false);
  }
});

document.getElementById('chart-mode').addEventListener('change', (e) => {
  charts.setMode(e.target.value);
});

const empiricalReport = document.getElementById('empirical-report');
const btnEmpirical = document.getElementById('btn-empirical');

btnEmpirical.addEventListener('click', async () => {
  btnEmpirical.disabled = true;
  empiricalReport.hidden = false;
  empiricalReport.textContent = 'Calculando tests estadísticos…';
  try {
    const data = await api.getEmpiricalStats(1000);
    const lines = [
      `Fuente: ${data.source} · Sorteos: ${data.draw_count}`,
      data.passed ? 'RESULTADO: APROBADO' : 'RESULTADO: REVISAR',
      '',
      ...Object.entries(data.details || {}).map(
        ([name, info]) => `${name}: ${JSON.stringify(info)}`,
      ),
    ];
    empiricalReport.textContent = lines.join('\n');
    empiricalReport.classList.toggle('empirical-report--fail', !data.passed);
  } catch (err) {
    empiricalReport.textContent = err.message;
    empiricalReport.classList.add('empirical-report--fail');
  } finally {
    btnEmpirical.disabled = false;
  }
});

function renderHistoryList(listEl, draws, emptyMsg) {
  if (!listEl) return;
  if (!draws.length) {
    listEl.innerHTML = `<li class="empty">${emptyMsg}</li>`;
    return;
  }
  listEl.innerHTML = draws
    .map((d) => {
      const nums = (d.numbers || []).join(', ');
      const when = new Date(d.timestamp).toLocaleString('es-DO');
      const prof = d.physics_profile || 'fast';
      const badgeCls =
        prof === 'realistic' ? 'badge-profile--realistic' : 'badge-profile--fast';
      const dur = d.duration_s != null ? `${Number(d.duration_s).toFixed(1)}s` : '?';
      const fb = d.fallback_total != null ? ` · fb ${d.fallback_total}` : '';
      return `
        <li>
          <time>${when}<span class="badge-profile ${badgeCls}">${prof}</span></time>
          <span class="nums">${nums}</span>
          <span class="meta">${d.backend_name || 'physics'} · ${dur}${fb}</span>
        </li>`;
    })
    .join('');
}

async function refreshSimulatorHistories() {
  try {
    const [fastData, realistData] = await Promise.all([
      api.getHistory(12, 'fast'),
      api.getHistory(12, 'realistic'),
    ]);
    renderHistoryList(
      document.getElementById('history-fast-list'),
      fastData.draws || [],
      'Sin sorteos FAST. Usa «Prueba FAST».',
    );
    renderHistoryList(
      document.getElementById('history-realistic-list'),
      realistData.draws || [],
      'Sin sorteos realistas. Usa «Prueba realista» (lento).',
    );
  } catch (err) {
    const msg = err.message;
    renderHistoryList(document.getElementById('history-fast-list'), [], msg);
    renderHistoryList(document.getElementById('history-realistic-list'), [], msg);
  }
}

async function refreshRealHistory() {
  const listEl = document.getElementById('history-real-list');
  if (!listEl) return;
  try {
    const data = await api.getRealHistory(15);
    const draws = data.draws || [];
    if (!draws.length) {
      listEl.innerHTML =
        '<li class="empty">Sin histórico real. Pulsa «Sincronizar histórico real».</li>';
      return;
    }
    const sub = document.getElementById('history-archive-range');
    if (sub && data.earliest && data.latest) {
      sub.textContent = `Archivo en base: ${data.earliest} → ${data.latest}`;
    }
    listEl.innerHTML = draws
      .map((d) => {
        const nums = (d.numbers || []).join(', ');
        const when = d.fecha_emision
          ? new Date(d.fecha_emision).toLocaleDateString('es-DO')
          : '?';
        const ses =
          d.sesion > 0 ? ` · sesión ${d.sesion + 1}` : d.etiqueta_sesion ? ` · ${d.etiqueta_sesion}` : '';
        return `
        <li>
          <time>${when}${ses}</time>
          <span class="nums">${nums}</span>
        </li>`;
      })
      .join('');
  } catch (err) {
    listEl.innerHTML = `<li class="empty">${err.message}</li>`;
  }
}

const compareReport = document.getElementById('compare-report');
const btnSyncReal = document.getElementById('btn-sync-real');
const btnSyncFull = document.getElementById('btn-sync-full');
const btnCompareHistory = document.getElementById('btn-compare-history');
const btnCompareTriple = document.getElementById('btn-compare-triple');
const btnTestFast = document.getElementById('btn-test-fast');
const btnTestRealistic = document.getElementById('btn-test-realistic');

async function runProfileTest(profile) {
  const buttons = [btnTestFast, btnTestRealistic, btnCompareTriple, btnCompareHistory].filter(
    Boolean,
  );
  buttons.forEach((b) => {
    b.disabled = true;
  });
  if (compareReport) {
    compareReport.hidden = false;
    compareReport.classList.remove('empirical-report--fail');
    compareReport.textContent =
      profile === 'realistic'
        ? 'Sorteo realista en curso (puede tardar 10–15 min)…'
        : 'Sorteo FAST en curso…';
  }
  try {
    const draw = await api.runDraw(profile);
    const fb = draw.fallback_total ?? 0;
    if (compareReport) {
      compareReport.textContent = [
        `Perfil: ${draw.physics_profile}`,
        `Números: ${(draw.numbers || []).join(', ')}`,
        `Duración: ${Number(draw.duration_s).toFixed(1)}s`,
        `Captura directa: ${20 - fb}/20 · fallback: ${fb}`,
        `Backend: ${draw.backend_name}`,
      ].join('\n');
    }
    await refreshSimulatorHistories();
    historyPanel.refresh();
    scheduleIdle(() => charts.refreshFrequencyOnly());
  } catch (err) {
    if (compareReport) {
      compareReport.textContent = err.message;
      compareReport.classList.add('empirical-report--fail');
    }
  } finally {
    buttons.forEach((b) => {
      b.disabled = false;
    });
  }
}

if (btnTestFast) {
  btnTestFast.addEventListener('click', () => runProfileTest('fast'));
}

if (btnTestRealistic) {
  btnTestRealistic.addEventListener('click', () => {
    if (
      !window.confirm(
        'El perfil realista puede tardar 10–15 minutos por sorteo. ¿Ejecutar una prueba ahora?',
      )
    ) {
      return;
    }
    runProfileTest('realistic');
  });
}

if (btnCompareTriple) {
  btnCompareTriple.addEventListener('click', async () => {
    btnCompareTriple.disabled = true;
    if (compareReport) {
      compareReport.hidden = false;
      compareReport.textContent = 'Comparando real · FAST · realista…';
    }
    try {
      const data = await api.getHistoryCompareTriple();
      const p = data.pairs || {};
      const lines = [
        `Real LEIDSA: ${data.real_draw_count} sorteos`,
        `Sim FAST: ${data.fast_draw_count} · Sim realista: ${data.realistic_draw_count}`,
        '',
        'FAST vs real:',
        `  Chi² p=${fmtP(p.fast_vs_real?.chi2_p_value)} · Δfreq ${fmtN(p.fast_vs_real?.mean_abs_freq_delta)} pp`,
        `  overlap Δ=${fmtN(p.fast_vs_real?.structural_delta?.overlap_mean)} · gap Δ=${fmtN(p.fast_vs_real?.structural_delta?.max_gap_mean)}`,
        '',
        'Realista vs real:',
        `  Chi² p=${fmtP(p.realistic_vs_real?.chi2_p_value)} · Δfreq ${fmtN(p.realistic_vs_real?.mean_abs_freq_delta)} pp`,
        `  overlap Δ=${fmtN(p.realistic_vs_real?.structural_delta?.overlap_mean)} · gap Δ=${fmtN(p.realistic_vs_real?.structural_delta?.max_gap_mean)}`,
        '',
        'Realista vs FAST:',
        `  Chi² p=${fmtP(p.realistic_vs_fast?.chi2_p_value)} · Δfreq ${fmtN(p.realistic_vs_fast?.mean_abs_freq_delta)} pp`,
      ];
      compareReport.textContent = lines.join('\n');
      compareReport.classList.remove('empirical-report--fail');
      await charts.renderCompareFrequency(data);
    } catch (err) {
      compareReport.textContent = err.message;
      compareReport.classList.add('empirical-report--fail');
    } finally {
      btnCompareTriple.disabled = false;
    }
  });
}

function fmtP(v) {
  return v == null ? 'n/a' : Number(v).toFixed(4);
}

function fmtN(v) {
  return v == null ? 'n/a' : Number(v).toFixed(3);
}

async function runRealSync({ days, full }) {
  const buttons = [btnSyncReal, btnSyncFull].filter(Boolean);
  buttons.forEach((b) => {
    b.disabled = true;
  });
  if (compareReport) {
    compareReport.hidden = false;
    compareReport.classList.remove('empirical-report--fail');
    compareReport.textContent = full
      ? 'Descargando histórico completo desde 2011 (~2 h). No cierres la pestaña…'
      : 'Sincronizando últimos 60 días (~1 min)…';
  }
  try {
    const data = await api.syncRealHistory(full ? { full: true } : { days });
    compareReport.textContent = [
      `Upserts: ${data.synced}`,
      `Calendario: ${data.start} → ${data.end}`,
      `En base: ${data.total_real_draws} sorteos`,
      data.earliest && data.latest ? `Archivo: ${data.earliest} → ${data.latest}` : '',
    ]
      .filter(Boolean)
      .join('\n');
    await refreshRealHistory();
  } catch (err) {
    compareReport.textContent = err.message;
    compareReport.classList.add('empirical-report--fail');
  } finally {
    buttons.forEach((b) => {
      b.disabled = false;
    });
  }
}

if (btnSyncReal) {
  btnSyncReal.addEventListener('click', () => runRealSync({ days: 60, full: false }));
}

if (btnSyncFull) {
  btnSyncFull.addEventListener('click', () => {
    if (
      !window.confirm(
        'Se descargará todo el archivo desde 2011 (~5500 días, puede tardar ~2 horas). ¿Continuar?',
      )
    ) {
      return;
    }
    runRealSync({ full: true });
  });
}

if (btnCompareHistory) {
  btnCompareHistory.addEventListener('click', async () => {
    btnCompareHistory.disabled = true;
    if (compareReport) {
      compareReport.hidden = false;
      compareReport.textContent = 'Comparando frecuencias…';
    }
    try {
      const data = await api.getHistoryCompare();
      const lines = [
        `Real: ${data.real_draw_count} sorteos · Simulador: ${data.simulator_draw_count}`,
        `Chi² (sim vs esperado real): p=${Number(data.chi2_p_value).toFixed(4)} · ${
          data.chi2_passed ? 'OK' : 'REVISAR'
        }`,
        `Δ medio frecuencias: ${Number(data.mean_abs_freq_delta).toFixed(3)} pp`,
      ];
      compareReport.textContent = lines.join('\n');
      compareReport.classList.toggle('empirical-report--fail', !data.chi2_passed);
      await charts.renderCompareFrequency(data);
    } catch (err) {
      compareReport.textContent = err.message;
      compareReport.classList.add('empirical-report--fail');
    } finally {
      btnCompareHistory.disabled = false;
    }
  });
}

/** Mobile tab navigation — defers heavy chart init until first visit. */
const MOBILE_TAB_MQ = window.matchMedia('(max-width: 899px)');
let chartsInited = false;
let analysisPreloaded = false;

const PATH_TO_PANEL = {
  '/': 'play',
  '/jugar': 'play',
  '/probabilidades': 'stats',
  '/historial': 'history',
  '/analisis': 'analysis',
  '/presupuesto': 'simulator',
};

const PANEL_TO_PATH = {
  play: '/jugar',
  stats: '/probabilidades',
  history: '/historial',
  analysis: '/analisis',
  simulator: '/presupuesto',
};

const SECTION_NAV_LINKS = [
  { panel: 'play', href: '/jugar', label: 'Sorteo físico' },
  { panel: 'stats', href: '/probabilidades', label: 'Premios y probabilidad' },
  { panel: 'history', href: '/historial', label: 'Histórico real' },
  { panel: 'analysis', href: '/analisis', label: 'Estrategias' },
  { panel: 'simulator', href: '/presupuesto', label: 'Presupuesto simulado' },
];

function isMobileTabs() {
  return MOBILE_TAB_MQ.matches;
}

function panelFromPathname(pathname) {
  const key = pathname.replace(/\/+$/, '') || '/';
  return PATH_TO_PANEL[key] || 'play';
}

function showPanel(panelId) {
  const playCol = document.querySelector('.play-column');
  document.querySelectorAll('[data-panel-section]').forEach((el) => {
    el.classList.remove('panel-visible');
  });
  document.querySelectorAll('.section-tab').forEach((tab) => {
    const on = tab.dataset.panel === panelId;
    tab.classList.toggle('is-active', on);
    tab.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  if (panelId === 'play') {
    playCol?.classList.add('panel-visible');
  } else {
    document.querySelector(`[data-panel-section="${panelId}"]`)?.classList.add('panel-visible');
  }
  document.querySelectorAll('.section-sitemap a').forEach((link) => {
    const on = link.dataset.panel === panelId;
    link.classList.toggle('is-current', on);
    if (on) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
}

function onPanelActivated(panelId) {
  document.body.dataset.activePanel = panelId;
  if (panelId === 'stats' && !chartsInited) {
    charts.init();
    chartsInited = true;
  }
  if (panelId === 'analysis' && onAnalysisTabShow) {
    onAnalysisTabShow();
  }
  if (panelId === 'simulator') {
    document
      .querySelector('[data-panel-section="simulator"]')
      ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    if (onSimulatorTabShow) onSimulatorTabShow();
  }
}

function pathForPanel(panelId) {
  if (panelId === 'play') {
    const norm = window.location.pathname.replace(/\/+$/, '') || '/';
    if (norm === '/' || norm === '/jugar') return norm;
    return '/jugar';
  }
  return PANEL_TO_PATH[panelId] || '/jugar';
}

function navigateToPanel(panelId, { replace = false } = {}) {
  const path = pathForPanel(panelId);
  showPanel(panelId);
  onPanelActivated(panelId);
  const state = { panel: panelId };
  const url = path + (window.location.search || '');
  if (replace) {
    window.history.replaceState(state, '', url);
  } else if (window.location.pathname !== path || window.history.state?.panel !== panelId) {
    window.history.pushState(state, '', url);
  }
}

function injectSectionNav() {
  const links = SECTION_NAV_LINKS.map(
    ({ panel, href, label }) =>
      `<a href="${href}" data-panel="${panel}">${label}</a>`,
  ).join('');
  const navHtml = `<nav class="section-sitemap" aria-label="Ir a otra sección"><span class="section-sitemap__label">Ir a:</span>${links}</nav>`;
  document.querySelectorAll('[data-panel-section], .play-column').forEach((el) => {
    if (el.querySelector('.section-sitemap')) return;
    el.insertAdjacentHTML('beforeend', navHtml);
  });
  document.querySelectorAll('.section-sitemap a').forEach((link) => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      const panelId = link.dataset.panel;
      if (panelId) navigateToPanel(panelId);
    });
  });
}

function initSectionTabs() {
  injectSectionNav();

  document.querySelectorAll('.section-tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      const panelId = tab.dataset.panel;
      if (!panelId) return;
      navigateToPanel(panelId);
    });
  });

  window.addEventListener('popstate', (e) => {
    const panelId = e.state?.panel || panelFromPathname(window.location.pathname);
    showPanel(panelId);
    onPanelActivated(panelId);
  });

  const syncLayout = () => {
    const active = isMobileTabs()
      ? document.querySelector('.section-tab.is-active')?.dataset.panel || 'play'
      : panelFromPathname(window.location.pathname);
    showPanel(active);
    onPanelActivated(active);
    if (active === 'stats' && !chartsInited) {
      charts.init();
      chartsInited = true;
    }
    if (active === 'analysis' && onAnalysisTabShow) {
      onAnalysisTabShow();
    }
    if (!chartsInited && !isMobileTabs()) {
      scheduleIdle(() => {
        if (!chartsInited) {
          charts.init();
          chartsInited = true;
        }
      });
    }
    if (!analysisPreloaded && !isMobileTabs() && onAnalysisTabShow) {
      analysisPreloaded = true;
      scheduleIdle(() => onAnalysisTabShow());
    }
  };

  const initialPanel = panelFromPathname(window.location.pathname);
  navigateToPanel(initialPanel, { replace: true });

  MOBILE_TAB_MQ.addEventListener('change', syncLayout);
}

initSectionTabs();

scheduleIdle(() => {
  historyPanel.refresh();
  refreshRealHistory();
  refreshSimulatorHistories();
});

api.getHealth().then((h) => {
  const badge = document.getElementById('backend-badge');
  if (badge) {
    badge.textContent = `DB: ${h.database} · ${h.physics_backend}${h.fast_test ? ' (rápido)' : ''}`;
  }
}).catch(() => {});
