/** Visual feedback while the physics draw runs on the server. */

const STAGES = [
  { id: 'mix', label: 'Premezcla', hint: 'Agitando 80 bolos en el cilindro' },
  { id: 'suction', label: 'Succión', hint: 'Brazo extractor en acción' },
  { id: 'read', label: 'Lectura', hint: 'Identificando número y posición' },
  { id: 'validate', label: 'Validación', hint: 'Comprobando secuencia del sorteo' },
];

const ARENA_BALL_COUNT = 14;

export class DrawVisualizer {
  constructor(root) {
    this.root = root;
    this.arena = root?.querySelector('[data-draw-arena]');
    this.stageText = root?.querySelector('[data-draw-stage-text]');
    this.stageHint = root?.querySelector('[data-draw-stage-hint]');
    this.progressFill = document.getElementById('draw-progress-fill');
    this.liveBadge = document.querySelector('[data-live-badge]');
    this.pipeline = document.querySelector('[data-physics-pipeline]');
    this._timer = null;
    this._stageFlashTimer = null;
    this._started = 0;
    this._ball = 0;
    this._lastStageIdx = -1;
  }

  start() {
    if (!this.root) return;
    this._started = performance.now();
    this._ball = 0;
    this.root.classList.add('is-active');
    this._buildArenaBalls();
    this._setStage(0);
    this._setProgress(4);
    if (this.liveBadge) {
      this.liveBadge.hidden = false;
      this.liveBadge.textContent = 'EN VIVO · motor físico';
    }
    this._timer = window.setInterval(() => this._tick(), 420);
  }

  stop() {
    if (this._timer) {
      clearInterval(this._timer);
      this._timer = null;
    }
    if (this._stageFlashTimer) {
      clearTimeout(this._stageFlashTimer);
      this._stageFlashTimer = null;
    }
    this._lastStageIdx = -1;
    this.root?.classList.remove('is-active', 'is-stage-change');
    if (this.progressFill) this.progressFill.style.width = '0%';
    if (this.liveBadge) this.liveBadge.hidden = true;
    this._clearPipelineActive();
    this.arena?.querySelectorAll('.arena-ball').forEach((el) => el.remove());
  }

  _tick() {
    const elapsed = performance.now() - this._started;
    const pseudo = Math.min(20, 1 + Math.floor(elapsed / 1400));
    this._ball = pseudo;

    let stageIdx = 0;
    if (elapsed > 6000) stageIdx = 3;
    else if (elapsed > 3500) stageIdx = 2;
    else if (elapsed > 1200) stageIdx = 1;
    this._setStage(stageIdx);

    const pct = Math.min(92, 8 + (elapsed / 28000) * 84 + pseudo * 2);
    this._setProgress(pct);

    if (this.liveBadge) {
      this.liveBadge.textContent =
        stageIdx < 2
          ? `EN VIVO · premezcla`
          : `EN VIVO · bolo ${pseudo}/20`;
    }

    if (this.stageHint && stageIdx >= 1) {
      this.stageHint.textContent = `Extracción simulada · bolo ${pseudo} de 20`;
    }

    this._jiggleArena();
  }

  _setStage(index) {
    const s = STAGES[index];

    const applyCopy = () => {
      if (this.stageText) this.stageText.textContent = s.label;
      if (this.stageHint && index < 1) this.stageHint.textContent = s.hint;
    };

    if (index !== this._lastStageIdx && this.root) {
      this._lastStageIdx = index;
      this.root.classList.add('is-stage-change');
      if (this._stageFlashTimer) clearTimeout(this._stageFlashTimer);
      this._stageFlashTimer = window.setTimeout(() => {
        applyCopy();
        this.root?.classList.remove('is-stage-change');
        this._stageFlashTimer = null;
      }, 90);
    } else {
      this._lastStageIdx = index;
      applyCopy();
    }

    if (this.pipeline) {
      this.pipeline.querySelectorAll('[data-pipe-step]').forEach((el) => {
        el.classList.toggle('is-active', el.dataset.pipeStep === s.id);
      });
    }
  }

  _clearPipelineActive() {
    this.pipeline?.querySelectorAll('[data-pipe-step]').forEach((el) => {
      el.classList.remove('is-active');
    });
  }

  _setProgress(pct) {
    if (this.progressFill) this.progressFill.style.width = `${pct}%`;
  }

  _buildArenaBalls() {
    if (!this.arena) return;
    this.arena.querySelectorAll('.arena-ball').forEach((el) => el.remove());
    const frag = document.createDocumentFragment();
    for (let i = 0; i < ARENA_BALL_COUNT; i++) {
      const b = document.createElement('span');
      b.className = 'arena-ball';
      b.textContent = String(((i * 7 + 11) % 80) + 1);
      b.style.setProperty('--ax', `${12 + (i % 5) * 18}%`);
      b.style.setProperty('--ay', `${18 + Math.floor(i / 5) * 28}%`);
      b.style.setProperty('--spin-delay', `${(i * 0.13).toFixed(2)}s`);
      b.style.setProperty('--drift', `${(i % 3) - 1}`);
      frag.appendChild(b);
    }
    const arm = document.createElement('span');
    arm.className = 'arena-arm';
    arm.setAttribute('aria-hidden', 'true');
    frag.appendChild(arm);
    this.arena.appendChild(frag);
  }

  _jiggleArena() {
    if (!this.arena) return;
    const balls = this.arena.querySelectorAll('.arena-ball');
    if (!balls.length) return;
    const idx = this._ball % balls.length;
    const trail = (idx - 1 + balls.length) % balls.length;
    balls.forEach((el, i) => {
      el.classList.toggle('is-picked', i === idx);
      el.classList.toggle('is-trail', i === trail);
    });
  }
}
