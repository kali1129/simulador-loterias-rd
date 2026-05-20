/** Recent draws — click to re-evaluate current ticket against past draw. */

export class HistoryPanel {
  constructor(api, listEl, { onSelectDraw } = {}) {
    this.api = api;
    this.listEl = listEl;
    this.onSelectDraw = onSelectDraw || (() => {});
    this.draws = [];
    this.activeId = null;
    this.listEl.addEventListener('click', (e) => {
      const li = e.target.closest('li[data-draw-id]');
      if (!li) return;
      const id = li.dataset.drawId;
      const draw = this.draws.find((d) => d.draw_id === id);
      if (draw) {
        this.activeId = id;
        this._renderList();
        this.onSelectDraw(draw);
      }
    });
  }

  async refresh() {
    try {
      const data = await this.api.getHistory(15);
      this.draws = data.draws || [];
      this._renderList();
    } catch (err) {
      this.listEl.innerHTML = `<li class="empty">${err.message}</li>`;
    }
  }

  _renderList() {
    if (!this.draws.length) {
      this.listEl.innerHTML = '<li class="empty">Sin sorteos guardados aún.</li>';
      return;
    }
    this.listEl.innerHTML = this.draws
      .map((d) => {
        const active = d.draw_id === this.activeId ? ' active' : '';
        const nums = d.numbers.join(', ');
        const dur = d.duration_s != null ? `${Number(d.duration_s).toFixed(1)}s` : '?';
        const prof = d.physics_profile || 'fast';
        const badgeCls =
          prof === 'realistic' ? 'badge-profile--realistic' : 'badge-profile--fast';
        const fb = d.fallback_total != null ? ` · fb ${d.fallback_total}` : '';
        return `
        <li class="${active.trim()}" data-draw-id="${d.draw_id}">
          <time>${new Date(d.timestamp).toLocaleString('es-DO')}
            <span class="badge-profile ${badgeCls}">${prof}</span>
          </time>
          <span class="nums">${nums}</span>
          <span class="meta">${d.backend_name || 'physics'} · ${dur}${fb}</span>
        </li>`;
      })
      .join('');
  }
}
