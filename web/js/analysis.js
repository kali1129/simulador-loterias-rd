/** Análisis LEIDSA, comparación de modelos y laboratorio de estrategias (UI v1). */

const PRIZE_RD = {
  0: 80,
  5: 60,
  6: 300,
  7: 1000,
  8: 10000,
  9: 150000,
  10: 25000000,
};
const TICKET_PRICE_RD = 25;
const EXPECTED_OVERLAP = (20 * 20) / 80;

let strategyCatalog = [];

export class AnalysisPanel {
  constructor(api, charts) {
    this.api = api;
    this.charts = charts;
    this._loaded = false;
    this._triple = null;
    this._lastBacktest = null;
  }

  async ensureLoaded() {
    if (this._loaded) return;
    await this.refresh();
    this._loaded = true;
  }

  async refresh() {
    const reportEl = document.getElementById('analysis-report');
    if (reportEl) {
      reportEl.hidden = false;
      reportEl.textContent = 'Cargando análisis…';
    }
    try {
      const [triple, theoretical, realHist, realProfile] = await Promise.all([
        this.api.getHistoryCompareTriple(),
        this.api.getTheoretical(),
        this.api.getRealHistory(500),
        this.api.getRealProfile().catch(() => null),
      ]);
      this._triple = triple;
      this._renderDisclaimer(realProfile?.disclaimer);
      this._renderModelScorecard(triple);
      await this.charts.renderCompareFrequency(triple, 'chart-analysis-models');
      this._renderStructuralTable(triple);
      this._renderRealProfile(realProfile, triple, realHist);
      await this._renderRealCharts(realProfile, triple);
      await this._renderTheoryEv(theoretical);
      await this._loadStrategyCatalog();
      this._renderStrategyShell();
      if (reportEl) reportEl.hidden = true;
    } catch (err) {
      if (reportEl) {
        reportEl.textContent = err.message;
        reportEl.classList.add('empirical-report--fail');
      }
    }
  }

  _renderDisclaimer(extra) {
    const el = document.getElementById('analysis-disclaimer');
    if (!el) return;
    const base =
      'Los patrones del histórico LEIDSA describen el pasado. No garantizan más aciertos en el futuro. ' +
      'Las estrategias se contrastan con la distribución teórica (azar). El gemelo digital solo calibra el motor físico.';
    el.textContent = extra ? `${base} ${extra}` : base;
  }

  _renderModelScorecard(triple) {
    const el = document.getElementById('analysis-model-scorecard');
    if (!el) return;

    const p = triple.pairs || {};
    const fast = p.fast_vs_real || {};
    const realist = p.realistic_vs_real || {};
    const fastDelta = fast.mean_abs_freq_delta ?? Infinity;
    const realistDelta = realist.mean_abs_freq_delta ?? Infinity;
    const winner = fastDelta <= realistDelta ? 'FAST' : 'realista';
    const winnerDelta = Math.min(fastDelta, realistDelta);

    el.innerHTML = `
      <div class="analysis-metric-grid">
        <div class="analysis-metric">
          <span class="analysis-metric-label">Sorteos LEIDSA</span>
          <strong>${triple.real_draw_count ?? 0}</strong>
        </div>
        <div class="analysis-metric">
          <span class="analysis-metric-label">Gemelo FAST</span>
          <strong>${triple.fast_draw_count ?? 0}</strong>
        </div>
        <div class="analysis-metric">
          <span class="analysis-metric-label">Gemelo realista</span>
          <strong>${triple.realistic_draw_count ?? 0}</strong>
        </div>
        <div class="analysis-metric analysis-metric--highlight">
          <span class="analysis-metric-label">Más parecido al real</span>
          <strong>${winner}</strong>
          <span class="analysis-metric-sub">Δfreq ${winnerDelta.toFixed(3)} pp</span>
        </div>
      </div>
      <p class="panel-sub analysis-conclusion">
        Para <em>estrategias de jugada</em> usa solo LEIDSA. Para <em>calibrar física</em> prioriza perfil ${winner}.
      </p>`;
  }

  _renderStructuralTable(triple) {
    const tbody = document.querySelector('#analysis-structural-table tbody');
    if (!tbody) return;
    const p = triple.pairs || {};
    const fast = p.fast_vs_real?.structural_delta || {};
    const realist = p.realistic_vs_real?.structural_delta || {};
    const rows = [
      ['Overlap medio', fast.overlap_mean, realist.overlap_mean],
      ['Gap máximo medio', fast.max_gap_mean, realist.max_gap_mean],
      ['Ratio impares', fast.odd_ratio, realist.odd_ratio],
    ];
    tbody.innerHTML = rows
      .map(
        ([label, fv, rv]) => `<tr>
          <td>${label}</td>
          <td>${fmtDelta(fv)}</td>
          <td>${fmtDelta(rv)}</td>
        </tr>`,
      )
      .join('');
  }

  _decilesFromNumbers(numbers) {
    const buckets = Array.from({ length: 8 }, () => 0);
    let total = 0;
    for (const row of numbers) {
      const n = row.numero;
      const idx = Math.min(7, Math.floor((n - 1) / 10));
      buckets[idx] += row.real_pct ?? 0;
      total += row.real_pct ?? 0;
    }
    const labels = ['1–10', '11–20', '21–30', '31–40', '41–50', '51–60', '61–70', '71–80'];
    return labels.map((label, i) => ({
      label,
      pct: total > 0 ? (buckets[i] / total) * 100 : 0,
    }));
  }

  _renderRealProfile(realProfile, triple, realHist) {
    const rangeEl = document.getElementById('analysis-real-range');
    const earliest = realProfile?.earliest ?? realHist.earliest;
    const latest = realProfile?.latest ?? realHist.latest;
    const count = realProfile?.draw_count ?? realHist.count;
    if (rangeEl && earliest && latest) {
      rangeEl.textContent = `Archivo: ${earliest} → ${latest} · ${count ?? '?'} sorteos`;
    }

    const metricsEl = document.getElementById('analysis-real-metrics');
    if (!metricsEl) return;

    const overlap = realProfile?.expected_overlap ?? EXPECTED_OVERLAP;
    const peak = realProfile?.peak_decile;
    const valley = realProfile?.valley_decile;
    const structural = realProfile?.structural;

    let extra = '';
    if (triple.numbers?.length) {
      const nums = triple.numbers;
      const avg = (key) =>
        nums.reduce((s, r) => s + (r[key] ?? 0), 0) / nums.length;
      extra = `<li>Δ freq sim FAST vs real: <strong>${avg('fast_delta_vs_real').toFixed(3)}</strong> pp (calibración)</li>`;
    }

    metricsEl.innerHTML = `
      <ul class="analysis-bullets">
        <li>Overlap esperado (teoría): <strong>${Number(overlap).toFixed(1)}</strong>${
          structural
            ? ` · empírico LEIDSA: <strong>${Number(structural.overlap_mean).toFixed(2)}</strong>`
            : ''
        }</li>
        ${
          peak
            ? `<li>Decil más frecuente: <strong>${peak.label}</strong> (${Number(peak.pct).toFixed(1)}% rel.)</li>`
            : ''
        }
        ${
          valley
            ? `<li>Decil más bajo: <strong>${valley.label}</strong> (${Number(valley.pct).toFixed(1)}% rel.)</li>`
            : ''
        }
        ${extra}
      </ul>`;
  }

  _freqRowsForCharts(realProfile, triple) {
    if (realProfile?.numbers?.length) {
      return realProfile.numbers.map((r) => ({
        numero: r.numero,
        real_pct: r.pct,
      }));
    }
    return triple?.numbers ?? [];
  }

  _decilesForCharts(realProfile, triple) {
    if (realProfile?.deciles?.length) {
      return realProfile.deciles.map((d) => ({ label: d.label, pct: d.pct }));
    }
    const rows = triple?.numbers;
    return rows?.length ? this._decilesFromNumbers(rows) : [];
  }

  async _renderRealCharts(realProfile, triple) {
    const freqRows = this._freqRowsForCharts(realProfile, triple);
    const deciles = this._decilesForCharts(realProfile, triple);
    if (freqRows.length) {
      await this.charts.renderRealFrequency(freqRows, 'chart-analysis-real-freq');
    }
    if (deciles.length) {
      await this.charts.renderDeciles(deciles, 'chart-analysis-deciles');
    }
  }

  async _renderTheoryEv(theoretical) {
    const dist = theoretical?.distribution || {};
    let ev = 0;
    let expectedHits = 0;
    const rows = [];
    for (let k = 0; k <= 10; k++) {
      const pk = String(k);
      const p = Number(dist[pk] ?? 0);
      const prize = PRIZE_RD[k] ?? 0;
      ev += p * prize;
      expectedHits += p * k;
      rows.push({ k, p, prize });
    }
    ev -= TICKET_PRICE_RD;

    const evEl = document.getElementById('analysis-ev-summary');
    if (evEl) {
      evEl.innerHTML = `
        <p>Ticket RD$${TICKET_PRICE_RD} · EV teórico <strong>${ev >= 0 ? '+' : ''}${ev.toFixed(2)} RD$</strong> por jugada</p>
        <p class="panel-sub">Aciertos esperados: ${expectedHits.toFixed(3)} (azar, 10 de 80)</p>`;
    }

    await this.charts.renderHitsEv(rows, 'chart-analysis-hits-ev');
  }

  async _loadStrategyCatalog() {
    try {
      const data = await this.api.getStrategyCatalog();
      strategyCatalog = data.strategies || [];
    } catch {
      strategyCatalog = [];
    }
  }

  _renderStrategyShell() {
    const select = document.getElementById('strategy-select');
    if (select && strategyCatalog.length && !select.dataset.wired) {
      select.dataset.wired = '1';
      select.innerHTML = strategyCatalog
        .map((s) => `<option value="${s.id}">${s.name}</option>`)
        .join('');
      select.addEventListener('change', () => {
        const item = strategyCatalog.find((s) => s.id === select.value);
        const desc = document.getElementById('strategy-desc');
        if (desc && item) desc.textContent = item.desc;
      });
      select.dispatchEvent(new Event('change'));
    }

    const btn = document.getElementById('btn-strategy-backtest');
    if (btn && !btn.dataset.wired) {
      btn.dataset.wired = '1';
      btn.addEventListener('click', () => this._runBacktest());
    }

    const btnExport = document.getElementById('btn-strategy-export');
    if (btnExport && !btnExport.dataset.wired) {
      btnExport.dataset.wired = '1';
      btnExport.addEventListener('click', () => this._exportBacktest());
    }

    const btnAll = document.getElementById('btn-strategy-backtest-all');
    if (btnAll && !btnAll.dataset.wired) {
      btnAll.dataset.wired = '1';
      btnAll.addEventListener('click', () => this._runAllBacktests());
    }
  }

  _formatFinanceBlock(data) {
    const n = data.n_tests ?? 0;
    const ticket = data.ticket_price_rd ?? TICKET_PRICE_RD;
    return [
      '── Finanzas (orden: gasto → premio → neto) ──',
      `Gasto total: RD$${Number(data.total_cost_rd).toLocaleString('es-DO')} (${n} × RD$${ticket})`,
      `Premios brutos: RD$${Number(data.total_prizes_rd).toLocaleString('es-DO')}`,
      `Beneficio neto: RD$${Number(data.net_profit_rd).toLocaleString('es-DO')}`,
      `Beneficio medio/jugada: RD$${data.mean_profit_rd} (azar teórico: RD$${data.theoretical_ev_rd}/jugada)`,
    ].join('\n');
  }

  _renderCompareTable(payload) {
    const wrap = document.getElementById('strategy-compare-table-wrap');
    const tbody = document.querySelector('#strategy-compare-table tbody');
    if (!wrap || !tbody || !payload?.strategies?.length) return;
    const nameById = Object.fromEntries(strategyCatalog.map((s) => [s.id, s.name]));
    tbody.innerHTML = payload.strategies
      .map((row) => {
        const net = Number(row.net_profit_rd);
        const netCls = net >= 0 ? 'strategy-net--pos' : 'strategy-net--neg';
        return `<tr>
          <td>${nameById[row.strategy_id] ?? row.strategy_id}</td>
          <td>${Number(row.total_cost_rd).toLocaleString('es-DO')}</td>
          <td>${Number(row.total_prizes_rd).toLocaleString('es-DO')}</td>
          <td class="${netCls}">${net.toLocaleString('es-DO')}</td>
          <td>${row.mean_hits}</td>
        </tr>`;
      })
      .join('');
    wrap.hidden = false;
    let note = document.getElementById('strategy-compare-outlier-note');
    if (!note) {
      note = document.createElement('p');
      note.id = 'strategy-compare-outlier-note';
      note.className = 'panel-sub panel-sub--muted';
      wrap.appendChild(note);
    }
    const ev = Number(payload.theoretical_ev_per_test_rd || 0);
    const n = Number(payload.n_tests_per_strategy || 1);
    const threshold = Math.max(1000, ev * n * 8);
    const spike = payload.strategies.some((r) => Number(r.net_profit_rd) > threshold);
    if (spike) {
      note.hidden = false;
      note.textContent =
        'Un neto muy alto en ventana corta suele deberse a un premio grande puntual (p. ej. 8+ aciertos), no a ventaja sostenida de la estrategia.';
    } else {
      note.hidden = true;
      note.textContent = '';
    }
  }

  async _runAllBacktests() {
    const windowInput = document.getElementById('strategy-window');
    const out = document.getElementById('strategy-backtest-result');
    const btn = document.getElementById('btn-strategy-backtest-all');
    const window = Number(windowInput?.value || 200);
    if (btn) btn.disabled = true;
    if (out) {
      out.hidden = false;
      out.classList.remove('empirical-report--fail');
      out.textContent = 'Calculando las 9 estrategias (gasto → premio → neto)…';
    }
    try {
      const data = await this.api.runStrategyBacktestAll({ window, minTrain: 50 });
      this._lastBacktest = data;
      const btnExport = document.getElementById('btn-strategy-export');
      if (btnExport) btnExport.disabled = false;
      this._renderCompareTable(data);
      const lines = [
        `Ventana ${data.window} · ${data.n_tests_per_strategy} jugadas/estrategia · ticket RD$${data.ticket_price_rd}`,
        `EV teórico por jugada (azar): RD$${data.theoretical_ev_per_test_rd}`,
        '',
        ...data.strategies.map((row) => {
          const name = strategyCatalog.find((s) => s.id === row.strategy_id)?.name ?? row.strategy_id;
          return `${name}: gasto RD$${row.total_cost_rd} → premios RD$${row.total_prizes_rd} → neto RD$${row.net_profit_rd}`;
        }),
        '',
        data.disclaimer || '',
      ];
      if (out) out.textContent = lines.join('\n');
    } catch (err) {
      if (out) {
        out.textContent = err.message;
        out.classList.add('empirical-report--fail');
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  _exportBacktest() {
    if (!this._lastBacktest) {
      const out = document.getElementById('strategy-backtest-result');
      if (out) {
        out.hidden = false;
        out.textContent = 'Ejecuta un backtest antes de exportar.';
      }
      return;
    }
    const blob = new Blob([JSON.stringify(this._lastBacktest, null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `backtest-${this._lastBacktest.strategy_id}-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async _runBacktest() {
    const select = document.getElementById('strategy-select');
    const windowInput = document.getElementById('strategy-window');
    const out = document.getElementById('strategy-backtest-result');
    const btn = document.getElementById('btn-strategy-backtest');
    if (!select?.value) return;

    const strategyId = select.value;
    const window = Number(windowInput?.value || 200);
    if (btn) btn.disabled = true;
    if (out) {
      out.hidden = false;
      out.classList.remove('empirical-report--fail');
      out.textContent = 'Backtest walk-forward en LEIDSA…';
    }

    try {
      const data = await this.api.runStrategyBacktest({
        strategyId,
        window,
        minTrain: 50,
      });
      this._lastBacktest = data;
      const btnExport = document.getElementById('btn-strategy-export');
      if (btnExport) btnExport.disabled = false;
      if (out) {
        const breakdown = (data.prize_breakdown || [])
          .map(
            (b) =>
              `  ${b.hits} aciertos × ${b.count} = RD$${b.subtotal_rd} (RD$${b.prize_rd_each}/premio)`,
          )
          .join('\n');
        out.textContent = [
          `Estrategia: ${data.strategy_id}`,
          `Ventana: ${data.window} · Pruebas: ${data.n_tests}`,
          this._formatFinanceBlock(data),
          breakdown ? `Desglose premios:\n${breakdown}` : '',
          `Aciertos medios: ${data.mean_hits} (teoría ${data.theoretical_mean_hits})`,
          `vs nulo aciertos: ${data.vs_theoretical_hits} · p=${data.ttest_p_value ?? 'n/a'}`,
          '',
          data.disclaimer || '',
        ]
          .filter(Boolean)
          .join('\n');
      }
    } catch (err) {
      if (out) {
        out.textContent = err.message;
        out.classList.add('empirical-report--fail');
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }
}

function fmtDelta(v) {
  if (v == null || Number.isNaN(v)) return '—';
  const n = Number(v);
  return `${n >= 0 ? '+' : ''}${n.toFixed(3)}`;
}

export function wireAnalysisPanel(api, charts, { onTabShow } = {}) {
  const panel = new AnalysisPanel(api, charts);
  const btnRefresh = document.getElementById('btn-analysis-refresh');
  const btnSync = document.getElementById('btn-analysis-sync-real');

  btnRefresh?.addEventListener('click', () => {
    panel._loaded = false;
    panel.refresh();
  });

  btnSync?.addEventListener('click', async () => {
    if (btnSync) btnSync.disabled = true;
    const report = document.getElementById('analysis-report');
    try {
      if (report) {
        report.hidden = false;
        report.textContent = 'Sincronizando LEIDSA (60 días)…';
      }
      await api.syncRealHistory({ days: 60 });
      panel._loaded = false;
      await panel.refresh();
      if (report) report.hidden = true;
    } catch (err) {
      if (report) {
        report.textContent = err.message;
        report.classList.add('empirical-report--fail');
      }
    } finally {
      if (btnSync) btnSync.disabled = false;
    }
  });

  if (typeof onTabShow === 'function') {
    onTabShow(() => panel.ensureLoaded());
  }

  return panel;
}
