/** Simulador de presupuesto — copy y UI orientados al usuario (sin cambiar lógica de negocio). */

const CONFIG_KEY = 'superkino_sim_config';
const SESSION_KEY = 'superkino_sim_session';
const TICKET_RD = 25;
const LEDGER_MAX = 50;
const DEFAULT_AUTOPLAY_MS = 1500;

let strategyCatalog = [];
let balanceChart = null;
let autoplayTimer = null;

function loadChartJs() {
  if (window.Chart) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = 'https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js';
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error('Chart.js no cargó'));
    document.head.appendChild(s);
  });
}

function emptyLifetime() {
  return {
    total_cost_rd: 0,
    total_prizes_rd: 0,
    net_profit_rd: 0,
    total_gained_rd: 0,
    total_lost_rd: 0,
    cost_before_first_prize_rd: null,
    first_prize_draw_index: null,
    n_draws_played: 0,
    n_periods_closed: 0,
  };
}

function emptyPeriod() {
  return { cost_rd: 0, prizes_rd: 0, n_draws: 0, started_draw_index: null };
}

function loadSession() {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function saveSession(session) {
  try {
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  } catch {
    /* quota */
  }
}

function loadSavedConfig() {
  try {
    const raw = localStorage.getItem(CONFIG_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function saveConfig(cfg) {
  try {
    localStorage.setItem(CONFIG_KEY, JSON.stringify(cfg));
  } catch {
    /* quota */
  }
}

function initBalances(form) {
  if (form.share_bankroll) {
    return { __shared__: form.initial_credits_rd };
  }
  const b = {};
  for (const sid of form.strategy_ids) {
    b[sid] = form.initial_credits_rd;
  }
  return b;
}

export function wireSimulatorPanel(api, hooks = {}) {
  const panel = new SimulatorPanel(api);
  hooks.onTabShow?.(() => panel.ensureLoaded());
  panel.wire();
  return panel;
}

class SimulatorPanel {
  constructor(api) {
    this.api = api;
    this._loaded = false;
    this._session = null;
    this._lastExport = null;
    this._savedStrategyIds = ['hot_frequency'];
  }

  wire() {
    document.getElementById('btn-sim-start-session')?.addEventListener('click', () => this._startSession());
    document.getElementById('btn-sim-next')?.addEventListener('click', () => this._playNextClick());
    document.getElementById('btn-sim-reset-balance')?.addEventListener('click', () => this._resetBalance('same_index'));
    document.getElementById('btn-sim-reset-rewind')?.addEventListener('click', () => this._resetBalance('rewind'));
    document.getElementById('btn-sim-new-session')?.addEventListener('click', () => this._newSession());
    document.getElementById('btn-simulator-run')?.addEventListener('click', () => this._runAll());
    document.getElementById('btn-simulator-export')?.addEventListener('click', () => this._exportResult());
    document.getElementById('btn-sim-autoplay-stop')?.addEventListener('click', () => this._stopAutoplay());
    document.getElementById('sim-autoplay')?.addEventListener('change', (e) => {
      if (e.target.checked) {
        if (!this._session) {
          e.target.checked = false;
          this._showMsg('Primero pulsa «Empezar simulación» para usar el avance automático.');
          return;
        }
        this._maybeStartAutoplay();
      } else {
        this._stopAutoplay();
      }
    });
    document.getElementById('sim-share-bankroll')?.addEventListener('change', () => {
      this._updateShareHint();
      this._syncSessionConfigFromForm();
    });
    document.getElementById('sim-stop-on-broke')?.addEventListener('change', () => this._syncSessionConfigFromForm());
    document.getElementById('sim-initial-credits')?.addEventListener('change', () => this._syncSessionConfigFromForm());
    document.getElementById('sim-window')?.addEventListener('change', () => this._syncSessionConfigFromForm());
    document.getElementById('sim-strategy-checks')?.addEventListener('change', () => this._syncSessionConfigFromForm());
  }

  async ensureLoaded() {
    if (this._loaded) return;
    await this._loadCatalog();
    this._applySavedConfig();
    this._renderStrategyChecks();
    this._updateShareHint();
    this._session = loadSession();
    if (this._session) this._renderSession();
    this._loaded = true;
  }

  async _loadCatalog() {
    try {
      const data = await this.api.getStrategyCatalog();
      strategyCatalog = data.strategies || [];
    } catch {
      strategyCatalog = [];
    }
  }

  _applySavedConfig() {
    const saved = loadSavedConfig();
    const set = (id, val) => {
      const el = document.getElementById(id);
      if (el && val != null) el.value = String(val);
    };
    const setCheck = (id, val) => {
      const el = document.getElementById(id);
      if (el && val != null) el.checked = val;
    };
    if (saved) {
      set('sim-initial-credits', saved.initial_credits_rd);
      set('sim-window', saved.window);
      setCheck('sim-share-bankroll', saved.share_bankroll);
      setCheck('sim-stop-on-broke', saved.stop_on_broke);
      this._savedStrategyIds = saved.strategy_ids || ['hot_frequency'];
    }
  }

  _renderStrategyChecks() {
    const wrap = document.getElementById('sim-strategy-checks');
    if (!wrap) return;
    const selected = new Set(this._savedStrategyIds);
    wrap.innerHTML = strategyCatalog
      .map((s) => {
        const tip = s.desc ? ` title="${s.desc.replace(/"/g, '&quot;')}"` : '';
        const sub = s.desc
          ? `<span class="sim-strategy-chip__desc">${s.desc}</span>`
          : '';
        return `
        <label class="sim-strategy-chip"${tip}>
          <input type="checkbox" name="sim-strategy" value="${s.id}" ${
            selected.has(s.id) ? 'checked' : ''
          } />
          <span class="sim-strategy-chip__name">${s.name}</span>
          ${sub}
        </label>`;
      })
      .join('');
  }

  _selectedStrategyIds() {
    return [...document.querySelectorAll('input[name="sim-strategy"]:checked')].map((el) => el.value);
  }

  _updateShareHint() {
    const share = document.getElementById('sim-share-bankroll')?.checked ?? true;
    const hint = document.getElementById('sim-share-hint');
    if (!hint) return;
    hint.textContent = share
      ? 'Todas comparten el mismo saldo. En cada sorteo pagas RD$25 por cada estrategia activa.'
      : 'Cada estrategia tiene su propio saldo. Solo juega la que tenga al menos RD$25.';
  }

  _readForm() {
    return {
      initial_credits_rd: Number(document.getElementById('sim-initial-credits')?.value || 10000),
      window: Number(document.getElementById('sim-window')?.value || 200),
      share_bankroll: document.getElementById('sim-share-bankroll')?.checked ?? true,
      stop_on_broke: document.getElementById('sim-stop-on-broke')?.checked ?? true,
      strategy_ids: this._selectedStrategyIds(),
      min_train: 50,
    };
  }

  _stopAutoplay() {
    if (autoplayTimer != null) {
      clearInterval(autoplayTimer);
      autoplayTimer = null;
    }
    const ap = document.getElementById('sim-autoplay');
    if (ap) ap.checked = false;
    const stopBtn = document.getElementById('btn-sim-autoplay-stop');
    if (stopBtn) stopBtn.disabled = true;
  }

  async _startSession() {
    const form = this._readForm();
    if (!form.strategy_ids.length) {
      this._showMsg('Marca al menos una forma de jugar en la lista.');
      return;
    }
    if (!this._validateCredits(form)) return;
    saveConfig(form);
    this._stopAutoplay();
    try {
      const bounds = await this.api.getStrategyHistoricalBounds(form.min_train);
      this._session = {
        bounds,
        config: form,
        draw_index: bounds.first_play_index,
        balances: initBalances(form),
        lifetime: emptyLifetime(),
        current_period: emptyPeriod(),
        periods_closed: [],
        ledger_recent: [],
      };
      this._session.current_period.started_draw_index = bounds.first_play_index;
      saveSession(this._session);
      this._renderSession();
      this._showMsg(
        `¡Listo! Empezamos en el sorteo ${bounds.first_play_index} de ${bounds.last_play_index} del historial.`,
      );
    } catch (err) {
      this._showMsg(this._friendlyApiError(err), true);
    }
  }

  _closePeriod(resetKind) {
    if (!this._session) return;
    const p = this._session.current_period;
    if (!p.n_draws) {
      this._session.current_period = emptyPeriod();
      this._session.current_period.started_draw_index = this._session.draw_index;
      return;
    }
    const lastPlayed = this._session.draw_index - 1;
    const snap = {
      period_cost_rd: p.cost_rd,
      period_prizes_rd: p.prizes_rd,
      period_net_rd: p.prizes_rd - p.cost_rd,
      balance_end_rd: this._currentBalance(),
      n_draws: p.n_draws,
      draw_index_end: Math.max(p.started_draw_index ?? lastPlayed, lastPlayed),
      reset_kind: resetKind,
      closed_at: Date.now(),
    };
    this._session.periods_closed.push(snap);
    this._session.lifetime.n_periods_closed = this._session.periods_closed.length;
    this._session.current_period = emptyPeriod();
    this._session.current_period.started_draw_index = this._session.draw_index;
  }

  _clearPeriodLedgerView() {
    if (!this._session) return;
    this._session.ledger_recent = [];
    if (balanceChart) {
      balanceChart.destroy();
      balanceChart = null;
    }
  }

  _minCreditsRequired(form) {
    return form.strategy_ids.length * TICKET_RD;
  }

  _validateCredits(form) {
    const min = this._minCreditsRequired(form);
    if (form.initial_credits_rd < min) {
      this._showMsg(
        `Necesitas al menos RD$${min} de dinero de prueba (${form.strategy_ids.length} forma(s) de jugar × RD$${TICKET_RD} por sorteo).`,
        true,
      );
      return false;
    }
    return true;
  }

  _syncSessionConfigFromForm() {
    if (!this._session) return;
    const form = this._readForm();
    if (!form.strategy_ids.length) return;
    this._session.config = { ...this._session.config, ...form };
    saveSession(this._session);
    this._updateShareHint();
  }

  _resetBalance(resetKind) {
    if (!this._session) {
      this._showMsg('Primero pulsa «Empezar simulación».');
      return;
    }
    this._stopAutoplay();
    this._closePeriod(resetKind);
    const form = this._session.config;
    this._session.balances = initBalances(form);
    if (resetKind === 'rewind') {
      this._session.draw_index = this._session.bounds.first_play_index;
      this._session.current_period.started_draw_index = this._session.bounds.first_play_index;
    }
    saveSession(this._session);
    this._renderSession();
    const label =
      resetKind === 'rewind'
        ? 'Dinero de prueba restaurado y volviste al primer sorteo. Los totales de toda la sesión se mantienen.'
        : 'Dinero de prueba restaurado. Sigues en el mismo sorteo del historial. Los totales de la sesión se mantienen.';
    this._showMsg(label);
  }

  _newSession() {
    if (
      this._session &&
      !window.confirm(
        '¿Empezar de cero? Se borrarán todos los totales, tramos y el listado de sorteos. Los ajustes de la izquierda se quedan igual.',
      )
    ) {
      return;
    }
    this._stopAutoplay();
    this._session = null;
    localStorage.removeItem(SESSION_KEY);
    this._renderSession();
    this._showMsg('Simulación borrada. Cuando quieras, pulsa «Empezar simulación» otra vez.');
  }

  _currentBalance() {
    if (!this._session) return 0;
    const { balances, config } = this._session;
    if (config.share_bankroll) return Number(balances.__shared__ ?? 0);
    return config.strategy_ids.reduce((s, sid) => s + Number(balances[sid] ?? 0), 0);
  }

  async _advanceDraw(fromAutoplay = false) {
    if (!this._session) {
      if (!fromAutoplay) this._showMsg('Primero pulsa «Empezar simulación».');
      return false;
    }
    const { config, draw_index, bounds } = this._session;
    if (draw_index > bounds.last_play_index) {
      if (!fromAutoplay) this._showMsg('Llegaste al final del historial disponible en esta simulación.');
      return false;
    }
    try {
      const step = await this.api.runStrategySimulateStep({
        drawIndex: draw_index,
        initialCreditsRd: config.initial_credits_rd,
        strategyIds: config.strategy_ids,
        shareBankroll: config.share_bankroll,
        window: config.window,
        minTrain: config.min_train,
        stopOnBroke: config.stop_on_broke,
        balances: this._session.balances,
        lifetime: this._session.lifetime,
      });
      if (!step.played) {
        if (step.next_draw_index != null && step.next_draw_index !== draw_index) {
          this._session.draw_index = step.next_draw_index;
          saveSession(this._session);
          this._renderSession();
        }
        if (!fromAutoplay) {
          this._showMsg(
            step.stopped_reason
              ? `No hubo jugada: ${this._friendlyStopReason(step.stopped_reason)}`
              : 'No se pudo jugar este sorteo.',
            true,
          );
        }
        return step.can_continue ?? false;
      }
      this._session.balances = step.balances;
      this._session.lifetime = step.lifetime;
      this._session.draw_index = step.next_draw_index;
      this._session.current_period.cost_rd += step.cost_rd;
      this._session.current_period.prizes_rd += step.prizes_rd;
      this._session.current_period.n_draws += 1;
      this._session.ledger_recent.push(step.ledger_entry);
      if (this._session.ledger_recent.length > LEDGER_MAX) {
        this._session.ledger_recent = this._session.ledger_recent.slice(-LEDGER_MAX);
      }
      saveSession(this._session);
      this._renderSession();
      if (step.stopped_reason && !fromAutoplay) {
        this._showMsg(
          `Sorteo guardado. No puedes seguir: ${this._friendlyStopReason(step.stopped_reason)}`,
        );
      }
      return step.can_continue;
    } catch (err) {
      if (!fromAutoplay) this._showMsg(this._friendlyApiError(err), true);
      this._stopAutoplay();
      return false;
    }
  }

  async _runAutoplayLoop() {
    const can = await this._advanceDraw(true);
    if (!can) {
      this._stopAutoplay();
      return;
    }
    const ap = document.getElementById('sim-autoplay');
    if (!ap?.checked) {
      this._stopAutoplay();
    }
  }

  _maybeStartAutoplay() {
    const ap = document.getElementById('sim-autoplay');
    if (!ap?.checked || autoplayTimer != null) return;
    const sec = Number(document.getElementById('sim-autoplay-sec')?.value || 1.5);
    const ms = Math.round(Math.max(0.5, sec) * 1000);
    const stopBtn = document.getElementById('btn-sim-autoplay-stop');
    if (stopBtn) stopBtn.disabled = false;
    autoplayTimer = setInterval(() => this._runAutoplayLoop(), Math.max(400, ms));
  }

  async _playNextClick() {
    this._stopAutoplay();
    await this._advanceDraw(false);
    this._maybeStartAutoplay();
  }

  async _runAll() {
    const form = this._readForm();
    if (!form.strategy_ids.length) {
      this._showMsg('Marca al menos una forma de jugar en la lista.');
      return;
    }
    this._stopAutoplay();
    saveConfig(form);
    const btn = document.getElementById('btn-simulator-run');
    if (btn) btn.disabled = true;
    this._showMsg('Recorriendo todos los sorteos… puede tardar un momento.');
    try {
      if (!this._validateCredits(form)) return;
      if (this._session) {
        this._closePeriod('run_all');
        this._clearPeriodLedgerView();
      }
      if (!this._session) {
        const bounds = await this.api.getStrategyHistoricalBounds(form.min_train);
        this._session = {
          bounds,
          config: form,
          draw_index: bounds.first_play_index,
          balances: initBalances(form),
          lifetime: emptyLifetime(),
          current_period: emptyPeriod(),
          periods_closed: [],
          ledger_recent: [],
        };
        this._session.current_period.started_draw_index = bounds.first_play_index;
      }
      let cont = true;
      while (cont && this._session.draw_index <= this._session.bounds.last_play_index) {
        cont = await this._advanceDraw(true);
      }
      this._lastExport = { session: this._session, mode: 'run_all' };
      document.getElementById('btn-simulator-export')?.removeAttribute('disabled');
      this._showMsg('Terminó el recorrido completo. Revisa los números en las tarjetas de abajo.');
    } catch (err) {
      this._showMsg(this._friendlyApiError(err), true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  _fmt(n) {
    return Number(n ?? 0).toLocaleString('es-DO');
  }

  _friendlyStopReason(reason) {
    const map = {
      insufficient_balance: 'no alcanza el dinero para la siguiente jugada',
      stop_on_broke: 'se activó la opción de parar cuando no hay saldo',
      end_of_history: 'no hay más sorteos en el historial',
    };
    return map[reason] || reason;
  }

  _friendlyApiError(err) {
    const msg = err?.message || String(err);
    if (/database unavailable/i.test(msg)) {
      return 'No podemos cargar el historial de sorteos en este momento. Revisa que la base de datos esté encendida (abajo del todo suele decir «DB: down»).';
    }
    if (/need at least/i.test(msg)) {
      return 'Faltan sorteos históricos en la base de datos. Sincroniza LEIDSA primero desde el servidor.';
    }
    return msg;
  }

  _metricCard(label, value, valueClass = '', cardClass = '') {
    const strongCls = valueClass ? ` class="${valueClass}"` : '';
    const cardCls = cardClass ? ` ${cardClass}` : '';
    return `<div class="sim-metric-card${cardCls}"><span>${label}</span><strong${strongCls}>${value}</strong></div>`;
  }

  _renderSession() {
    const sessionPanel = document.getElementById('sim-session-panel');
    const welcome = document.getElementById('sim-welcome');
    if (sessionPanel) sessionPanel.hidden = !this._session;
    if (welcome) welcome.hidden = !!this._session;

    if (!this._session) {
      const cards = document.getElementById('sim-metric-cards');
      if (cards) cards.innerHTML = '';
      ['sim-periods-wrap', 'sim-per-strategy-wrap', 'sim-ledger-wrap'].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.hidden = true;
      });
      const summary = document.getElementById('sim-result-summary');
      if (summary) summary.hidden = true;
      return;
    }

    const bal = this._currentBalance();
    const life = this._session.lifetime;
    const period = this._session.current_period;
    const periodNet = period.prizes_rd - period.cost_rd;
    const idx = this._session.draw_index;
    const last = this._session.bounds?.last_play_index ?? idx;

    const cards = document.getElementById('sim-metric-cards');
    if (cards) {
      const netCls = life.net_profit_rd >= 0 ? 'strategy-net--pos' : 'strategy-net--neg';
      const periodCls = periodNet >= 0 ? 'strategy-net--pos' : 'strategy-net--neg';
      const cfg = this._session.config;
      const costPerDraw = cfg.share_bankroll
        ? `RD$${this._fmt(cfg.strategy_ids.length * TICKET_RD)} (${cfg.strategy_ids.length} jugadas)`
        : `RD$${TICKET_RD} por estrategia con saldo`;
      const gainedCard =
        life.total_gained_rd > 0
          ? this._metricCard(
              'Ganancias en tramos positivos',
              `RD$${this._fmt(life.total_gained_rd)}`,
              'strategy-net--pos',
            )
          : '';
      const lostCard =
        life.total_lost_rd > 0
          ? this._metricCard(
              'Pérdidas en tramos negativos',
              `RD$${this._fmt(life.total_lost_rd)}`,
              'strategy-net--neg',
            )
          : '';
      const beforePrize =
        life.cost_before_first_prize_rd != null
          ? `RD$${this._fmt(life.cost_before_first_prize_rd)}`
          : 'Aún sin premio';
      cards.innerHTML = `
        <p class="sim-metrics__group">En este tramo (desde el último reinicio de dinero)</p>
        ${this._metricCard('Te queda ahora', `RD$${this._fmt(bal)}`, '', 'sim-metric-card--hero')}
        ${this._metricCard('Gastaste', `RD$${this._fmt(period.cost_rd)}`)}
        ${this._metricCard('Ganaste', `RD$${this._fmt(period.prizes_rd)}`)}
        ${this._metricCard('Resultado del tramo', `RD$${this._fmt(periodNet)}`, periodCls)}
        ${this._metricCard('Gasto por sorteo', costPerDraw)}
        <p class="sim-metrics__group">En toda la simulación (desde que empezaste)</p>
        ${this._metricCard('Gastaste en total', `RD$${this._fmt(life.total_cost_rd)}`)}
        ${this._metricCard('Ganaste en total', `RD$${this._fmt(life.total_prizes_rd)}`)}
        ${this._metricCard('Resultado total', `RD$${this._fmt(life.net_profit_rd)}`, netCls)}
        ${gainedCard}
        ${lostCard}
        ${this._metricCard('Gastaste antes del primer premio', beforePrize)}
        ${this._metricCard('Veces que reiniciaste el dinero', String(life.n_periods_closed ?? 0))}
        ${this._metricCard('Sorteo del historial', `${idx} de ${last}`)}
      `;
    }

    const cursorEl = document.getElementById('sim-cursor-label');
    if (cursorEl) {
      const n = this._session.ledger_recent.length;
      cursorEl.textContent =
        n > 0
          ? `Siguiente: sorteo ${idx} del historial · ya recorriste ${n} sorteo${n === 1 ? '' : 's'} en este tramo`
          : `Siguiente: sorteo ${idx} del historial · aún no has avanzado en este tramo`;
    }

    this._renderPeriodsTable();
    this._renderPerStrategyTable();
    this._renderLedgerFromSession();
    this._renderBalanceChartFromSession();
    this._lastExport = { session: this._session };
    document.getElementById('btn-simulator-export')?.removeAttribute('disabled');
  }

  _renderPeriodsTable() {
    const wrap = document.getElementById('sim-periods-wrap');
    const tbody = document.querySelector('#sim-periods-table tbody');
    if (!wrap || !tbody) return;
    const rows = this._session?.periods_closed || [];
    if (!rows.length) {
      wrap.hidden = true;
      return;
    }
    const labels = {
      same_index: 'Solo dinero nuevo',
      rewind: 'Dinero nuevo + desde el inicio',
      run_all: 'Corrió todo el historial',
    };
    tbody.innerHTML = rows
      .map(
        (r, i) => `<tr>
          <td>${i + 1}</td>
          <td>${labels[r.reset_kind] ?? r.reset_kind}</td>
          <td>${r.n_draws}</td>
          <td>${this._fmt(r.period_cost_rd)}</td>
          <td>${this._fmt(r.period_prizes_rd)}</td>
          <td class="${r.period_net_rd >= 0 ? 'strategy-net--pos' : 'strategy-net--neg'}">${this._fmt(r.period_net_rd)}</td>
          <td>${this._fmt(r.balance_end_rd)}</td>
        </tr>`,
      )
      .join('');
    wrap.hidden = false;
  }

  _renderPerStrategyTable() {
    const wrap = document.getElementById('sim-per-strategy-wrap');
    const tbody = document.querySelector('#sim-per-strategy-table tbody');
    if (!wrap || !tbody || !this._session) return;
    const { ledger_recent, balances, config } = this._session;
    const agg = {};
    for (const sid of config.strategy_ids) {
      agg[sid] = { plays: 0, cost: 0, prizes: 0 };
    }
    for (const entry of ledger_recent) {
      const plays = entry.plays || [];
      const n = plays.length || 1;
      const shareCost = config.share_bankroll ? entry.cost_rd / n : 0;
      for (const p of plays) {
        const id = p.strategy_id;
        if (!agg[id]) agg[id] = { plays: 0, cost: 0, prizes: 0 };
        agg[id].plays += 1;
        agg[id].cost += config.share_bankroll ? shareCost : (p.cost_rd ?? TICKET_RD);
        agg[id].prizes += p.prize_rd ?? 0;
      }
    }
    const rows = config.strategy_ids.map((sid) => {
      const a = agg[sid] || { plays: 0, cost: 0, prizes: 0 };
      const net = a.prizes - a.cost;
      const finalBal = config.share_bankroll
        ? Number(balances.__shared__ ?? 0)
        : Number(balances[sid] ?? 0);
      const name = strategyCatalog.find((s) => s.id === sid)?.name ?? sid;
      const netCls = net >= 0 ? 'strategy-net--pos' : 'strategy-net--neg';
      return `<tr>
        <td>${name}</td>
        <td>${a.plays}</td>
        <td>${this._fmt(a.cost)}</td>
        <td>${this._fmt(a.prizes)}</td>
        <td class="${netCls}">${this._fmt(net)}</td>
        <td>${this._fmt(finalBal)}</td>
      </tr>`;
    });
    tbody.innerHTML = rows.join('');
    wrap.hidden = !ledger_recent.length;
  }

  _renderLedgerFromSession() {
    const wrap = document.getElementById('sim-ledger-wrap');
    const tbody = document.querySelector('#sim-ledger-table tbody');
    if (!wrap || !tbody || !this._session) return;
    const rows = [...this._session.ledger_recent].reverse();
    tbody.innerHTML = rows
      .map((row) => {
        const plays = (row.plays || [])
          .map((p) => {
            const name = strategyCatalog.find((s) => s.id === p.strategy_id)?.name ?? p.strategy_id;
            const hits = p.hits ?? 0;
            const prize = this._fmt(p.prize_rd ?? 0);
            return `${name}: ${hits} acierto${hits === 1 ? '' : 's'}, premio RD$${prize}`;
          })
          .join(' · ');
        return `<tr>
          <td>${row.fecha_emision ?? ''}</td>
          <td>${row.cost_rd}</td>
          <td>${row.prizes_rd}</td>
          <td>${row.balance_after_rd}</td>
          <td class="sim-ledger-plays">${plays}</td>
        </tr>`;
      })
      .join('');
    wrap.hidden = rows.length === 0;
  }

  async _renderBalanceChartFromSession() {
    const canvas = document.getElementById('chart-sim-balance');
    if (!canvas || !this._session?.ledger_recent?.length) return;
    await loadChartJs();
    const entries = this._session.ledger_recent;
    const labels = entries.map((e) => String(e.draw_index));
    const values = entries.map((e) => e.balance_after_rd);
    if (balanceChart) balanceChart.destroy();
    balanceChart = new window.Chart(canvas, {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'Dinero que te queda',
            data: values,
            borderColor: 'rgba(0, 212, 170, 0.9)',
            backgroundColor: 'rgba(0, 212, 170, 0.12)',
            fill: true,
            tension: 0.15,
            pointRadius: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { maxTicksLimit: 12, color: '#7a94b0' }, grid: { color: 'rgba(120,180,220,0.08)' } },
          y: { ticks: { color: '#7a94b0' }, grid: { color: 'rgba(120,180,220,0.08)' } },
        },
      },
    });
  }

  _showMsg(text, fail = false) {
    const out = document.getElementById('sim-result-summary');
    if (!out) return;
    out.hidden = false;
    out.textContent = text;
    out.classList.toggle('empirical-report--fail', fail);
  }

  _exportResult() {
    const payload = this._lastExport || (this._session ? { session: this._session } : null);
    if (!payload) {
      this._showMsg('Aún no hay resultados para descargar. Empieza una simulación primero.');
      return;
    }
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `simulator-session-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }
}
