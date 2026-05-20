/** Number grid 1–80: pick 10, visual states for drawn/matched. */

const MIN = 1;
const MAX = 80;
const PICK_COUNT = 10;
const STORAGE_KEY = 'superkino_picks';

export class NumberGrid {
  constructor(container, { onChange } = {}) {
    this.container = container;
    this.onChange = onChange || (() => {});
    this.selected = new Set();
    this.drawn = new Set();
    this.cells = new Map();
    this.locked = false;
    this._build();
    this._restorePicks();
  }

  _build() {
    this.container.innerHTML = '';
    for (let n = MIN; n <= MAX; n++) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'num-cell';
      btn.textContent = String(n);
      btn.dataset.n = String(n);
      btn.dataset.zone = String(Math.ceil(n / 10));
      btn.setAttribute('role', 'gridcell');
      btn.setAttribute('aria-pressed', 'false');
      btn.addEventListener('click', () => this._toggle(n));
      this.cells.set(n, btn);
      this.container.appendChild(btn);
    }
  }

  _restorePicks() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const picks = JSON.parse(raw);
      if (!Array.isArray(picks) || picks.length !== PICK_COUNT) return;
      picks.forEach((n) => {
        if (n >= MIN && n <= MAX) this._select(n, false);
      });
      this.onChange(this.getPicks());
    } catch {
      /* ignore */
    }
  }

  _persist() {
    if (this.selected.size === PICK_COUNT) {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this.getPicks()));
    } else {
      localStorage.removeItem(STORAGE_KEY);
    }
  }

  _toggle(n) {
    if (this.locked) return;
    if (this.selected.has(n)) {
      this._deselect(n);
    } else if (this.selected.size < PICK_COUNT) {
      this._select(n, true);
    }
    this.onChange(this.getPicks());
  }

  _select(n, animate = true) {
    this.selected.add(n);
    const btn = this.cells.get(n);
    btn.classList.add('selected');
    btn.setAttribute('aria-pressed', 'true');
    if (animate) btn.style.animation = 'none';
    this._persist();
  }

  _deselect(n) {
    this.selected.delete(n);
    const btn = this.cells.get(n);
    btn.classList.remove('selected', 'matched', 'drawn');
    btn.setAttribute('aria-pressed', 'false');
    this._persist();
  }

  getPicks() {
    return [...this.selected].sort((a, b) => a - b);
  }

  clear() {
    if (this.locked) return;
    this.selected.clear();
    this.drawn.clear();
    this.cells.forEach((btn) => {
      btn.classList.remove('selected', 'matched', 'drawn');
      btn.setAttribute('aria-pressed', 'false');
      btn.disabled = false;
    });
    localStorage.removeItem(STORAGE_KEY);
    this.onChange([]);
  }

  /** Quick-fill picks only (UI convenience — does not affect server draw). */
  quickPick() {
    if (this.locked) return;
    this.clear();
    const pool = [];
    for (let i = MIN; i <= MAX; i++) pool.push(i);
    // Fisher-Yates shuffle for ticket fill only (labeled in UI)
    for (let i = pool.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [pool[i], pool[j]] = [pool[j], pool[i]];
    }
    pool.slice(0, PICK_COUNT).forEach((n) => this._select(n, false));
    this.onChange(this.getPicks());
  }

  setLocked(locked) {
    this.locked = locked;
    this.cells.forEach((btn, n) => {
      if (!this.selected.has(n)) btn.disabled = locked;
    });
  }

  /** After draw: only touch the 20 drawn cells (resetDrawVisuals clears prior state). */
  applyDrawResult(drawnNumbers, picks) {
    this.drawn = new Set(drawnNumbers);
    const pickSet = new Set(picks);
    for (const n of drawnNumbers) {
      const btn = this.cells.get(n);
      if (pickSet.has(n)) {
        btn.classList.add('matched');
        btn.classList.remove('drawn');
      } else {
        btn.classList.add('drawn');
        btn.classList.remove('matched');
      }
    }
  }

  resetDrawVisuals() {
    this.drawn.clear();
    this.cells.forEach((btn) => btn.classList.remove('drawn', 'matched'));
  }
}

export function updatePickRing(count, ringEl) {
  const circ = 100.53;
  const offset = circ - (count / PICK_COUNT) * circ;
  ringEl.style.strokeDashoffset = String(offset);
}

export function renderPickedStrip(picks, stripEl) {
  if (!picks.length) {
    stripEl.hidden = true;
    stripEl.replaceChildren();
    return;
  }
  stripEl.hidden = false;
  const frag = document.createDocumentFragment();
  for (const n of picks) {
    const chip = document.createElement('span');
    chip.className = 'pick-chip';
    chip.textContent = String(n);
    frag.appendChild(chip);
  }
  stripEl.replaceChildren(frag);
}
