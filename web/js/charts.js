/** Chart.js — lazy mount when stats panel visible; frequency on demand. */

const CHART_COLORS = {
  normal: 'rgba(0, 212, 170, 0.55)',
  prize: 'rgba(255, 193, 77, 0.85)',
  grid: 'rgba(120, 180, 220, 0.08)',
  text: '#7a94b0',
  lose: 'rgba(100, 120, 150, 0.5)',
  win: 'rgba(46, 229, 157, 0.75)',
};

const PRIZE_HIT_KEYS = new Set([0, 5, 6, 7, 8, 9, 10]);
const CHART_OPTS = {
  responsive: true,
  maintainAspectRatio: false,
  animation: false,
  events: [],
  plugins: { legend: { display: false }, tooltip: { enabled: false } },
};

const STAT_INSIGHTS = [
  { label: 'Más frecuente', text: '2 aciertos ~29.5% — sin premio' },
  { label: '10/10', text: '1 en ~8.9 millones' },
  { label: '0 aciertos', text: 'Consolación RD$80 ~4.6%' },
];

let chartLibPromise = null;

function loadChartJs() {
  if (window.Chart) return Promise.resolve();
  if (chartLibPromise) return chartLibPromise;
  chartLibPromise = new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = 'https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js';
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error('Chart.js no cargó'));
    document.head.appendChild(s);
  });
  return chartLibPromise;
}

export class ChartsPanel {
  constructor(api) {
    this.api = api;
    this.theoreticalChart = null;
    this.returnChart = null;
    this.frequencyChart = null;
    this.compareChart = null;
    this._extraCharts = new Map();
    this.mode = 'all';
    this._lastTheo = null;
    this._panelObserver = null;
    this._chartsMounted = false;
    this._mounting = false;
  }

  setMode(mode) {
    this.mode = mode;
    if (this._chartsMounted && this._lastTheo) this._renderTheoretical(this._lastTheo);
  }

  async init() {
    this._renderStatCards();
    try {
      this._lastTheo = await this.api.getTheoretical();
    } catch {
      this._lastTheo = null;
    }
    this._observeStatsPanel();
  }

  async refreshFrequencyOnly() {
    if (!this.frequencyChart) {
      await this._renderFrequency();
      return;
    }
    await this._renderFrequency();
  }

  _observeStatsPanel() {
    const panel = document.querySelector('.panel-stats');
    if (!panel || this._panelObserver) return;

    this._panelObserver = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          const deferMs = window.matchMedia('(min-width: 900px)').matches ? 1600 : 0;
          setTimeout(() => this._mountChartsOnce(), deferMs);
        }
      },
      { rootMargin: '40px' }
    );
    this._panelObserver.observe(panel);
  }

  async _mountChartsOnce() {
    if (this._chartsMounted || this._mounting || !this._lastTheo) return;
    this._mounting = true;

    try {
      await loadChartJs();
      await new Promise((r) => requestAnimationFrame(r));
      this._renderTheoretical(this._lastTheo);
      await new Promise((r) => requestAnimationFrame(r));
      this._renderReturn(this._lastTheo);
      this._chartsMounted = true;
      this._panelObserver?.disconnect();
      this._observeFrequencyChart();
    } finally {
      this._mounting = false;
    }
  }

  _observeFrequencyChart() {
    const canvas = document.getElementById('chart-frequency');
    if (!canvas) return;

    const obs = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          obs.disconnect();
          this._renderFrequency();
        }
      },
      { rootMargin: '60px' }
    );
    obs.observe(canvas);
  }

  _theoreticalPayload(theo) {
    const entries = Object.entries(theo.distribution).sort(
      (a, b) => Number(a[0]) - Number(b[0])
    );
    const filtered =
      this.mode === 'prizes'
        ? entries.filter(([k]) => PRIZE_HIT_KEYS.has(Number(k)))
        : entries;
    return {
      labels: filtered.map(([k]) => `${k} ac.`),
      values: filtered.map(([, v]) => v * 100),
      colors: filtered.map(([k]) =>
        PRIZE_HIT_KEYS.has(Number(k)) ? CHART_COLORS.prize : CHART_COLORS.normal
      ),
    };
  }

  _renderTheoretical(theo) {
    if (!theo?.distribution || !window.Chart) return;
    const { labels, values, colors } = this._theoreticalPayload(theo);
    const ctx = document.getElementById('chart-theoretical');

    if (this.theoreticalChart) {
      const ds = this.theoreticalChart.data.datasets[0];
      this.theoreticalChart.data.labels = labels;
      ds.data = values;
      ds.backgroundColor = colors;
      this.theoreticalChart.update('none');
      return;
    }

    this.theoreticalChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels,
        datasets: [
          {
            label: 'Probabilidad %',
            data: values,
            backgroundColor: colors,
            borderRadius: 6,
            borderSkipped: false,
          },
        ],
      },
      options: {
        ...CHART_OPTS,
        scales: {
          y: {
            beginAtZero: true,
            ticks: { color: CHART_COLORS.text, callback: (v) => `${v}%` },
            grid: { color: CHART_COLORS.grid },
          },
          x: { ticks: { color: CHART_COLORS.text }, grid: { display: false } },
        },
      },
    });
  }

  _renderReturn(theo) {
    if (!theo?.distribution || !window.Chart) return;
    const dist = theo.distribution;
    let lose = 0;
    let win = 0;
    for (const [k, v] of Object.entries(dist)) {
      const hits = Number(k);
      if (hits >= 1 && hits <= 4) lose += v;
      else if (PRIZE_HIT_KEYS.has(hits)) win += v;
    }
    const data = [lose * 100, win * 100];
    const ctx = document.getElementById('chart-return');

    if (this.returnChart) {
      this.returnChart.data.datasets[0].data = data;
      this.returnChart.update('none');
      return;
    }

    this.returnChart = new Chart(ctx, {
      type: 'doughnut',
      data: {
        labels: ['Sin premio (1–4 ac.)', 'Con premio (0, 5–10)'],
        datasets: [
          {
            data,
            backgroundColor: [CHART_COLORS.lose, CHART_COLORS.win],
            borderWidth: 0,
          },
        ],
      },
      options: {
        ...CHART_OPTS,
        events: ['mousemove', 'mouseout', 'click'],
        plugins: {
          legend: { position: 'bottom', labels: { color: CHART_COLORS.text, padding: 14 } },
          tooltip: { enabled: false },
        },
        cutout: '68%',
      },
    });
  }

  async _renderFrequency() {
    if (!window.Chart) await loadChartJs();

    const freqData = new Array(80).fill(0);
    try {
      const hist = await this.api.getHistory(20);
      for (const d of hist.draws || []) {
        for (const n of d.numbers) freqData[n - 1] += 1;
      }
    } catch {
      /* empty */
    }

    const ctx = document.getElementById('chart-frequency');
    const max = Math.max(...freqData, 1);
    const bg = freqData.map((v) => {
      const t = v / max;
      return `rgba(0, 212, 170, ${0.15 + t * 0.65})`;
    });

    if (this.frequencyChart) {
      this.frequencyChart.data.datasets[0].data = freqData;
      this.frequencyChart.data.datasets[0].backgroundColor = bg;
      this.frequencyChart.update('none');
      return;
    }

    this.frequencyChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: freqData.map((_, i) => String(i + 1)),
        datasets: [
          {
            data: freqData,
            backgroundColor: bg,
            borderRadius: 2,
            maxBarThickness: 6,
          },
        ],
      },
      options: {
        ...CHART_OPTS,
        scales: {
          x: { display: false },
          y: { ticks: { color: CHART_COLORS.text }, grid: { color: CHART_COLORS.grid } },
        },
      },
    });
  }

  _renderStatCards() {
    const el = document.getElementById('stat-cards');
    if (!el || el.childElementCount) return;
    el.innerHTML = STAT_INSIGHTS.map(
      (s) => `<div class="stat-card"><strong>${s.label}</strong><span>${s.text}</span></div>`
    ).join('');
  }

  _getOrUpdateLineChart(canvasId, chartKey, labels, datasets, yTitle = '% apariciones') {
    const ctx = document.getElementById(canvasId);
    if (!ctx) return;
    const existing = this._extraCharts.get(chartKey);
    if (existing) {
      existing.data.labels = labels;
      existing.data.datasets = datasets;
      existing.update('none');
      return existing;
    }
    const chart = new Chart(ctx, {
      type: 'line',
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        plugins: { legend: { labels: { color: CHART_COLORS.text } } },
        scales: {
          x: { ticks: { color: CHART_COLORS.text, maxTicksLimit: 20 } },
          y: {
            ticks: { color: CHART_COLORS.text },
            title: { display: true, text: yTitle, color: CHART_COLORS.text },
          },
        },
      },
    });
    this._extraCharts.set(chartKey, chart);
    return chart;
  }

  async renderCompareFrequency(compareData, canvasId = 'chart-compare-freq') {
    if (!window.Chart) await loadChartJs();
    const ctx = document.getElementById(canvasId);
    if (!ctx) return;

    const triple = compareData.numbers?.[0]?.fast_pct != null;
    const labels = compareData.numbers.map((r) => String(r.numero));

    const datasets = triple
      ? [
          {
            label: 'Real LEIDSA',
            data: compareData.numbers.map((r) => r.real_pct),
            borderColor: 'rgba(255, 193, 77, 0.9)',
            tension: 0.2,
            pointRadius: 0,
          },
          {
            label: 'Sim FAST',
            data: compareData.numbers.map((r) => r.fast_pct),
            borderColor: 'rgba(0, 212, 170, 0.9)',
            tension: 0.2,
            pointRadius: 0,
          },
          {
            label: 'Sim realista',
            data: compareData.numbers.map((r) => r.realistic_pct),
            borderColor: 'rgba(120, 180, 255, 0.9)',
            tension: 0.2,
            pointRadius: 0,
          },
        ]
      : [
          {
            label: 'Real LEIDSA',
            data: compareData.numbers.map((r) => r.real_pct),
            borderColor: 'rgba(255, 193, 77, 0.9)',
            tension: 0.2,
            pointRadius: 0,
          },
          {
            label: 'Gemelo digital',
            data: compareData.numbers.map((r) => r.simulator_pct),
            borderColor: 'rgba(0, 212, 170, 0.9)',
            tension: 0.2,
            pointRadius: 0,
          },
        ];

    const chartKey = `compare-${canvasId}`;
    if (canvasId === 'chart-compare-freq' && this.compareChart) {
      this.compareChart.data.labels = labels;
      this.compareChart.data.datasets = datasets;
      this.compareChart.update('none');
      return;
    }
    if (canvasId === 'chart-compare-freq') {
      this.compareChart = new Chart(ctx, {
        type: 'line',
        data: { labels, datasets },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: false,
          plugins: { legend: { labels: { color: CHART_COLORS.text } } },
          scales: {
            x: { ticks: { color: CHART_COLORS.text, maxTicksLimit: 20 } },
            y: {
              ticks: { color: CHART_COLORS.text },
              title: { display: true, text: '% apariciones', color: CHART_COLORS.text },
            },
          },
        },
      });
      return;
    }
    this._getOrUpdateLineChart(canvasId, chartKey, labels, datasets);
  }

  async renderRealFrequency(numbers, canvasId = 'chart-analysis-real-freq') {
    if (!window.Chart) await loadChartJs();
    const labels = numbers.map((r) => String(r.numero));
    const datasets = [
      {
        label: 'LEIDSA %',
        data: numbers.map((r) => r.real_pct),
        borderColor: 'rgba(255, 193, 77, 0.95)',
        backgroundColor: 'rgba(255, 193, 77, 0.12)',
        fill: true,
        tension: 0.15,
        pointRadius: 0,
      },
    ];
    this._getOrUpdateLineChart(canvasId, `real-freq-${canvasId}`, labels, datasets);
  }

  async renderDeciles(deciles, canvasId = 'chart-analysis-deciles') {
    if (!window.Chart) await loadChartJs();
    const ctx = document.getElementById(canvasId);
    if (!ctx) return;
    const labels = deciles.map((d) => d.label);
    const data = deciles.map((d) => d.pct);
    const key = `deciles-${canvasId}`;
    const existing = this._extraCharts.get(key);
    if (existing) {
      existing.data.labels = labels;
      existing.data.datasets[0].data = data;
      existing.update('none');
      return;
    }
    const chart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels,
        datasets: [
          {
            label: '% relativo por decil',
            data,
            backgroundColor: 'rgba(255, 193, 77, 0.65)',
            borderRadius: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { color: CHART_COLORS.text } },
          y: {
            ticks: { color: CHART_COLORS.text },
            title: { display: true, text: '% del total', color: CHART_COLORS.text },
          },
        },
      },
    });
    this._extraCharts.set(key, chart);
  }

  async renderHitsEv(rows, canvasId = 'chart-analysis-hits-ev') {
    if (!window.Chart) await loadChartJs();
    const ctx = document.getElementById(canvasId);
    if (!ctx) return;
    const labels = rows.map((r) => String(r.k));
    const probData = rows.map((r) => r.p * 100);
    const key = `hits-ev-${canvasId}`;
    const existing = this._extraCharts.get(key);
    const datasets = [
      {
        label: 'Probabilidad %',
        data: probData,
        backgroundColor: rows.map((r) =>
          PRIZE_HIT_KEYS.has(r.k) ? CHART_COLORS.prize : CHART_COLORS.normal,
        ),
        borderRadius: 4,
        yAxisID: 'y',
      },
    ];
    if (existing) {
      existing.data.labels = labels;
      existing.data.datasets = datasets;
      existing.update('none');
      return;
    }
    const chart = new Chart(ctx, {
      type: 'bar',
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { color: CHART_COLORS.text } },
          y: {
            ticks: { color: CHART_COLORS.text },
            title: { display: true, text: 'Prob. %', color: CHART_COLORS.text },
          },
        },
      },
    });
    this._extraCharts.set(key, chart);
  }
}
