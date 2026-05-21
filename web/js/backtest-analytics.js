/** Dashboard: analíticas de backtesting + 9 estrategias (3 horizontes). */

const BT_SESSION_KEY = 'superkino_bt_analytics_v3';
const DEFAULT_HORIZON = 'full';

const LEADER_DEFS = [
  { key: 'best_total_hits', label: 'Más aciertos acumulados', field: 'total_hits', fmt: (v) => String(v) },
  { key: 'best_max_hits', label: 'Máximo en una jugada', field: 'max_hits', fmt: (v) => String(v) },
  { key: 'best_total_prizes', label: 'Mayores premios brutos', field: 'total_prizes_rd', fmt: fmtRd },
  { key: 'worst_total_prizes', label: 'Menores premios brutos', field: 'total_prizes_rd', fmt: fmtRd },
  { key: 'best_net_profit', label: 'Mayor beneficio neto', field: 'net_profit_rd', fmt: fmtRd },
  { key: 'worst_net_profit', label: 'Menor beneficio neto', field: 'net_profit_rd', fmt: fmtRd },
  { key: 'best_mean_hits', label: 'Mayor media de aciertos', field: 'mean_hits', fmt: (v) => Number(v).toFixed(3) },
  { key: 'best_plays_ge_6', label: 'Más jugadas con ≥6 aciertos', field: 'plays_ge_6', fmt: (v) => String(v) },
  {
    key: 'best_rate_ge_6',
    label: 'Mayor P(≥6) empírica',
    field: 'rate_ge_6',
    fmt: (v) => `${(Number(v) * 100).toFixed(2)}%`,
  },
];

function fmtRd(v) {
  return `RD$${Number(v).toLocaleString('es-DO', { maximumFractionDigits: 0 })}`;
}

function renderPickBalls(picks) {
  return (picks || [])
    .map((n) => `<span class="bt-pick-ball">${n}</span>`)
    .join('');
}

export class BacktestAnalyticsPanel {
  constructor(api) {
    this.api = api;
    this._catalog = [];
    this._bounds = null;
    this._lastPayload = null;
    this._activeHorizon = DEFAULT_HORIZON;
    this._wired = false;
    this._autoRan = false;
  }

  setCatalog(strategies) {
    this._catalog = strategies || [];
  }

  wire() {
    if (this._wired) return;
    this._wired = true;
    document.getElementById('btn-bt-recalc')?.addEventListener('click', () => this.runCompare(false));
    document.getElementById('btn-bt-export')?.addEventListener('click', () => this._export());
    document.querySelectorAll('.bt-horizon-tab').forEach((tab) => {
      tab.addEventListener('click', () => {
        const id = tab.dataset.horizon;
        if (id) this._switchHorizon(id);
      });
    });
  }

  _switchHorizon(horizonId) {
    this._activeHorizon = horizonId;
    document.querySelectorAll('.bt-horizon-tab').forEach((tab) => {
      const on = tab.dataset.horizon === horizonId;
      tab.classList.toggle('is-active', on);
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const data = this._horizonData(horizonId);
    if (data?.error) {
      this._showHorizonError(data);
      return;
    }
    if (data) this._renderHorizonPanel(data);
  }

  _horizonData(horizonId) {
    return this._lastPayload?.horizons?.[horizonId] ?? null;
  }

  _showHorizonError(data) {
    const status = document.getElementById('bt-status');
    if (status) {
      status.hidden = false;
      status.textContent = data.error || 'Sin datos para este horizonte.';
      status.classList.add('empirical-report--fail');
    }
    ['bt-leader-grid', 'bt-compare-table-wrap', 'bt-summary', 'bt-next-draw-section'].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.hidden = true;
    });
  }

  async initBounds() {
    try {
      this._bounds = await this.api.getStrategyBacktestBounds({ minTrain: 50 });
      const rangeEl = document.getElementById('bt-draw-range');
      const horizons = this._bounds?.horizons || [];
      if (rangeEl && horizons.length) {
        rangeEl.textContent = horizons
          .map(
            (h) =>
              `${h.label}: ${h.n_draws} sorteos (${h.earliest ?? '?'} → ${h.latest ?? '?'})${h.ready ? '' : ' · insuficiente'}`,
          )
          .join(' · ');
      }
      this._renderHorizonMeta(this._horizonData(this._activeHorizon));
    } catch (err) {
      const status = document.getElementById('bt-status');
      if (status) {
        status.hidden = false;
        status.textContent = err.message;
        status.classList.add('empirical-report--fail');
      }
    }
  }

  async maybeAutoRun() {
    if (this._autoRan) return;
    if (sessionStorage.getItem(BT_SESSION_KEY)) {
      return;
    }
    this._autoRan = true;
    await this.runCompare(true);
  }

  async runCompare(isAuto) {
    const status = document.getElementById('bt-status');
    const btn = document.getElementById('btn-bt-recalc');

    if (btn) btn.disabled = true;
    if (status) {
      status.hidden = false;
      status.classList.remove('empirical-report--fail');
      status.textContent = isAuto
        ? 'Calculando 3 horizontes × 9 estrategias…'
        : 'Recalculando histórico completo, 360 d y 30 d…';
    }

    try {
      const data = await this.api.runStrategyBacktestAll({ minTrain: 50 });
      this._lastPayload = data;
      sessionStorage.setItem(BT_SESSION_KEY, String(Date.now()));
      const btnExport = document.getElementById('btn-bt-export');
      if (btnExport) btnExport.disabled = false;
      this._switchHorizon(this._activeHorizon);
      if (status) status.hidden = true;
    } catch (err) {
      if (status) {
        status.textContent = err.message;
        status.classList.add('empirical-report--fail');
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  _renderHorizonMeta(data) {
    const el = document.getElementById('bt-horizon-meta');
    if (!el) return;
    if (!data || data.error) {
      el.textContent = data?.error || 'Selecciona un horizonte y pulsa Recalcular.';
      return;
    }
    const dr = data.draw_range || {};
    const days =
      data.lookback_days == null ? 'todo el archivo' : `últimos ${data.lookback_days} días`;
    el.textContent = `${data.label}: ${dr.n_draws ?? '?'} sorteos (${days}) · ventana ${data.window} · ${data.n_tests_per_strategy} jugadas de prueba por estrategia.`;
  }

  _renderHorizonPanel(data) {
    this._renderHorizonMeta(data);
    this._renderLeaders(data);
    this._renderTable(data);
    this._renderSummary(data);
    if (data.next_draw) this._renderNextDraw(data.next_draw, data.label);
  }

  _nameById(id) {
    return this._catalog.find((s) => s.id === id)?.name ?? id;
  }

  _rowById(rows, id) {
    return rows?.find((r) => r.strategy_id === id);
  }

  _renderLeaders(data) {
    const grid = document.getElementById('bt-leader-grid');
    if (!grid || !data?.rankings) return;
    const rows = data.strategies || [];
    grid.innerHTML = LEADER_DEFS.map((def) => {
      const entry = data.rankings[def.key];
      const sid = entry?.strategy_id;
      const row = this._rowById(rows, sid);
      const val = row ? row[def.field] : entry?.value;
      return `<div class="bt-leader-card">
        <span class="bt-leader-card__label">${def.label}</span>
        <strong class="bt-leader-card__name">${sid ? this._nameById(sid) : '—'}</strong>
        <span class="bt-leader-card__value">${val != null ? def.fmt(val) : '—'}</span>
      </div>`;
    }).join('');
    grid.hidden = false;
  }

  _renderTable(data) {
    const wrap = document.getElementById('bt-compare-table-wrap');
    const tbody = document.querySelector('#bt-compare-table tbody');
    if (!wrap || !tbody || !data?.strategies?.length) return;
    tbody.innerHTML = data.strategies
      .map((row) => {
        const net = Number(row.net_profit_rd);
        const netCls = net >= 0 ? 'strategy-net--pos' : 'strategy-net--neg';
        const rate = (Number(row.rate_ge_6) * 100).toFixed(2);
        return `<tr>
          <td>${this._nameById(row.strategy_id)}</td>
          <td>${row.n_tests}</td>
          <td>${row.total_hits}</td>
          <td>${row.max_hits}</td>
          <td>${row.mean_hits}</td>
          <td>${row.plays_ge_6} <span class="panel-sub--muted">(${rate}%)</span></td>
          <td>${Number(row.total_cost_rd).toLocaleString('es-DO')}</td>
          <td>${Number(row.total_prizes_rd).toLocaleString('es-DO')}</td>
          <td class="${netCls}">${net.toLocaleString('es-DO')}</td>
          <td>${Number(row.roi_pct).toFixed(2)}%</td>
        </tr>`;
      })
      .join('');
    wrap.hidden = false;
  }

  _renderNextDraw(nextDraw, horizonLabel) {
    const section = document.getElementById('bt-next-draw-section');
    if (!section || !nextDraw?.strategies?.length) return;

    const ref = nextDraw.reference_last_draw || {};
    const meta = document.getElementById('bt-next-draw-meta');
    if (meta) {
      const refLine = ref.date
        ? `Último sorteo en datos: ${ref.date} (sesión ${ref.session ?? '—'}). `
        : '';
      meta.textContent = `${horizonLabel}: ${refLine}Ventana ${nextDraw.window} sorteos. ${nextDraw.disclaimer || ''}`;
    }

    const featuredId = nextDraw.featured_strategy_id;
    const featured = nextDraw.strategies.find((s) => s.strategy_id === featuredId);
    const featWrap = document.getElementById('bt-next-draw-featured');
    if (featWrap && featured && nextDraw.featured_reason === 'best_rate_ge_6') {
      document.getElementById('bt-next-draw-featured-name').textContent = featured.name;
      document.getElementById('bt-next-draw-featured-desc').textContent = featured.desc;
      document.getElementById('bt-next-draw-featured-picks').innerHTML = renderPickBalls(
        featured.picks,
      );
      featWrap.hidden = false;
    } else if (featWrap) {
      featWrap.hidden = true;
    }

    const grid = document.getElementById('bt-next-draw-grid');
    if (grid) {
      grid.innerHTML = nextDraw.strategies
        .map((s) => {
          const isFeatured = s.strategy_id === featuredId;
          return `<article class="bt-next-draw-card${isFeatured ? ' bt-next-draw-card--featured' : ''}">
            <h5 class="bt-next-draw-card__name">${s.name}</h5>
            <p class="bt-next-draw-card__desc panel-sub--muted">${s.desc}</p>
            <div class="bt-pick-row">${renderPickBalls(s.picks)}</div>
          </article>`;
        })
        .join('');
    }
    section.hidden = false;
  }

  _renderSummary(data) {
    const el = document.getElementById('bt-summary');
    if (!el || !data) return;
    const r = data.rankings || {};
    const lines = [
      `${data.label} · ventana ${data.window} · ${data.n_tests_per_strategy} jugadas/estrategia`,
      `EV teórico/jugada (azar): RD$${data.theoretical_ev_per_test_rd}`,
      '',
      `Líder aciertos Σ: ${this._nameById(r.best_total_hits?.strategy_id)}`,
      `Líder ≥6 (tasa): ${this._nameById(r.best_rate_ge_6?.strategy_id)} (${((this._rowById(data.strategies, r.best_rate_ge_6?.strategy_id)?.rate_ge_6 || 0) * 100).toFixed(2)}%)`,
      `Líder premios brutos: ${this._nameById(r.best_total_prizes?.strategy_id)}`,
      `Líder neto: ${this._nameById(r.best_net_profit?.strategy_id)}`,
      '',
      data.disclaimer || '',
    ];
    el.hidden = false;
    el.textContent = lines.join('\n');
  }

  _export() {
    if (!this._lastPayload) return;
    const blob = new Blob([JSON.stringify(this._lastPayload, null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `backtest-horizontes-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }
}

export function wireBacktestAnalytics(api) {
  return new BacktestAnalyticsPanel(api);
}
