/** REST client — draws always from server physics API. */

export class ApiClient {
  constructor(baseUrl = '') {
    this.baseUrl = baseUrl.replace(/\/$/, '');
  }

  async runDraw(profile = 'fast') {
    const params = new URLSearchParams({ profile });
    const res = await fetch(`${this.baseUrl}/api/draw/run?${params}`, { method: 'POST' });
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async evaluateTicket(picks, drawn) {
    const res = await fetch(`${this.baseUrl}/api/ticket/evaluate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ picks, drawn }),
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }

  async getTheoretical() {
    const res = await fetch(`${this.baseUrl}/api/stats/theoretical`);
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }

  async getHistory(limit = 50, profile = null) {
    const params = new URLSearchParams({ limit: String(limit) });
    if (profile) params.set('profile', profile);
    const res = await fetch(`${this.baseUrl}/api/history/recent?${params}`);
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async getEmpiricalStats(minDraws = 1000) {
    const res = await fetch(
      `${this.baseUrl}/api/stats/empirical?min_draws=${minDraws}`,
    );
    if (!res.ok) {
      const body = await res.text();
      let detail = body;
      try {
        detail = JSON.parse(body).detail ?? body;
      } catch {
        /* plain text */
      }
      throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
    }
    return res.json();
  }

  async getHealth() {
    const res = await fetch(`${this.baseUrl}/api/health`);
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }

  async getRealHistory(limit = 25) {
    const res = await fetch(`${this.baseUrl}/api/history/real/recent?limit=${limit}`);
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }

  async getHistoryCompare() {
    const res = await fetch(`${this.baseUrl}/api/stats/history-compare`);
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async getHistoryCompareTriple() {
    const res = await fetch(`${this.baseUrl}/api/stats/history-compare-triple`);
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async getRealProfile() {
    const res = await fetch(`${this.baseUrl}/api/analysis/real-profile`);
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async getStrategyCatalog() {
    const res = await fetch(`${this.baseUrl}/api/strategy/catalog`);
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async runStrategyBacktest({ strategyId, window = 200, minTrain = 50 }) {
    const params = new URLSearchParams({
      strategy_id: strategyId,
      window: String(window),
      min_train: String(minTrain),
    });
    const res = await fetch(`${this.baseUrl}/api/strategy/backtest?${params}`, {
      method: 'POST',
    });
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async getNextDrawSuggestions({
    window,
    minTrain = 50,
    featuredStrategyId = null,
    featuredReason = 'best_rate_ge_6',
    lookbackDays = null,
  } = {}) {
    const params = new URLSearchParams({ min_train: String(minTrain) });
    if (window != null) params.set('window', String(window));
    if (lookbackDays != null) params.set('lookback_days', String(lookbackDays));
    if (featuredStrategyId) {
      params.set('featured_strategy_id', featuredStrategyId);
      params.set('featured_reason', featuredReason);
    }
    const res = await fetch(
      `${this.baseUrl}/api/strategy/next-draw-suggestions?${params}`,
    );
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async getStrategyBacktestBounds({ minTrain = 50 } = {}) {
    const res = await fetch(
      `${this.baseUrl}/api/strategy/backtest-bounds?min_train=${minTrain}`,
    );
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async runStrategyBacktestAll({ window = 200, minTrain = 50 }) {
    const params = new URLSearchParams({
      window: String(window),
      min_train: String(minTrain),
    });
    const res = await fetch(`${this.baseUrl}/api/strategy/backtest-all?${params}`, {
      method: 'POST',
    });
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async runStrategySimulate({
    initialCreditsRd,
    strategyIds,
    shareBankroll = true,
    window = 200,
    minTrain = 50,
    stopOnBroke = true,
    maxDraws = null,
  }) {
    const res = await fetch(`${this.baseUrl}/api/strategy/simulate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        initial_credits_rd: initialCreditsRd,
        strategy_ids: strategyIds,
        share_bankroll: shareBankroll,
        window,
        min_train: minTrain,
        stop_on_broke: stopOnBroke,
        max_draws: maxDraws,
      }),
    });
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async getStrategyHistoricalBounds(minTrain = 50) {
    const res = await fetch(
      `${this.baseUrl}/api/strategy/historical-bounds?min_train=${minTrain}`,
    );
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async runStrategySimulateStep({
    drawIndex,
    initialCreditsRd,
    strategyIds,
    shareBankroll = true,
    window = 200,
    minTrain = 50,
    stopOnBroke = true,
    balances = null,
    lifetime = null,
  }) {
    const res = await fetch(`${this.baseUrl}/api/strategy/simulate/step`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        draw_index: drawIndex,
        initial_credits_rd: initialCreditsRd,
        strategy_ids: strategyIds,
        share_bankroll: shareBankroll,
        window,
        min_train: minTrain,
        stop_on_broke: stopOnBroke,
        balances,
        lifetime,
      }),
    });
    if (!res.ok) throw new Error(await this._errorBody(res));
    return res.json();
  }

  async _errorBody(res) {
    const body = await res.text();
    try {
      const j = JSON.parse(body);
      return j.detail ?? body;
    } catch {
      return body;
    }
  }

  async syncRealHistory({ days = 60, full = false } = {}) {
    const params = new URLSearchParams();
    if (full) params.set('full', 'true');
    else params.set('days', String(days));
    const res = await fetch(`${this.baseUrl}/api/etl/sync-real?${params}`, {
      method: 'POST',
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }
}
