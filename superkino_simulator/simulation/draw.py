"""Full draw FSM: init → pre-mix → 20 extractions → complete."""

from __future__ import annotations

import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum, auto

from superkino_simulator import config
from superkino_simulator.entropy.collector import EntropyCollector
from superkino_simulator.physics.backend import PhysicsBackend, get_physics_backend, reset_backend
from superkino_simulator.physics.balls import create_balls
from superkino_simulator.physics.types import BallBody
from superkino_simulator.physics.force_field import TurbulentForceField
from superkino_simulator.physics.suction import SuctionDetector
from superkino_simulator.physics.suction_flow import SuctionForceField
from superkino_simulator.physics.world import PhysicalWorld

logger = logging.getLogger(__name__)


@dataclass
class DrawResult:
    draw_id: str
    timestamp: datetime
    numbers: list[int]
    entropy_seed_hex: str
    duration_s: float
    physics_ticks: int
    extraction_order: list[tuple[int, int, float]] = field(default_factory=list)
    backend_name: str = "unknown"
    fallback_nearest_count: int = 0
    fallback_emergent_count: int = 0
    physics_profile: str = "fast"


class DrawState(Enum):
    INIT = auto()
    PRE_MIX = auto()
    EXTRACTION = auto()
    COMPLETE = auto()


class DrawSimulation:
    def __init__(self, backend: PhysicsBackend | None = None) -> None:
        self._backend_override = backend
        self._entropy: EntropyCollector | None = None
        self._backend: PhysicsBackend | None = None
        self._balls: list[BallBody] = []
        self._force_field: TurbulentForceField | None = None
        self._suction_flow: SuctionForceField | None = None
        self._suction: SuctionDetector | None = None
        self._state = DrawState.INIT
        self._t_elapsed = 0.0
        self._accumulator = 0.0
        self._last_wall = time.perf_counter()
        self._ticks = 0
        self._extractions: list[tuple[int, int, float]] = []
        self._draw_id = str(uuid.uuid4())
        self._start_ts = datetime.now(timezone.utc)
        self._extraction_target = 0
        self._mixing_remaining = 0.0
        self._premix_remaining = 0.0
        self._detect_only = False
        self._detect_elapsed = 0.0
        default_detect_s = 1.0 if os.environ.get("SUPERKINO_FAST_TEST") == "1" else 25.0
        self._max_detect_s = float(
            os.environ.get("SUPERKINO_DETECT_TIMEOUT_S", str(default_detect_s))
        )
        self._fallback_nearest_count = 0
        self._fallback_emergent_count = 0

    def run(self) -> DrawResult:
        t0 = time.perf_counter()
        self._init()
        self._state = DrawState.PRE_MIX
        self._premix_remaining = config.PREMIX_DURATION_S

        if os.environ.get("SUPERKINO_FAST_TEST") == "1":
            max_ticks = 200_000
            while self._state != DrawState.COMPLETE and self._ticks < max_ticks:
                self._physics_tick(config.FIXED_DT_S)
            if self._state != DrawState.COMPLETE:
                raise RuntimeError(
                    f"Draw did not complete in {max_ticks} ticks (state={self._state})"
                )
        else:
            while self._state != DrawState.COMPLETE:
                self._step_frame()

        duration = time.perf_counter() - t0
        numbers = [ball_id + config.NUMBER_MIN for ball_id, _, _ in self._extractions]
        seed_hex = self._entropy.get_seed_bytes().hex() if self._entropy else ""
        return DrawResult(
            draw_id=self._draw_id,
            timestamp=self._start_ts,
            numbers=numbers,
            entropy_seed_hex=seed_hex,
            duration_s=duration,
            physics_ticks=self._ticks,
            extraction_order=self._extractions,
            backend_name=self._backend.name if self._backend else "unknown",
            fallback_nearest_count=self._fallback_nearest_count,
            fallback_emergent_count=self._fallback_emergent_count,
        )

    def _init(self) -> None:
        if self._backend_override is None:
            reset_backend()
        self._entropy = EntropyCollector()
        world = PhysicalWorld(self._backend_override)
        self._backend = world.build()
        self._force_field = TurbulentForceField(self._entropy.time_offset_ns)
        self._suction_flow = SuctionForceField()
        self._balls = create_balls(self._entropy, self._backend)
        self._suction = SuctionDetector()
        self._extraction_target = 0
        self._last_wall = time.perf_counter()

    def _step_frame(self) -> None:
        now = time.perf_counter()
        frame_dt = now - self._last_wall
        self._last_wall = now
        self._accumulator += frame_dt

        steps = 0
        while self._accumulator >= config.FIXED_DT_S and steps < config.MAX_SUBSTEPS:
            self._physics_tick(config.FIXED_DT_S)
            self._accumulator -= config.FIXED_DT_S
            steps += 1

        if steps == config.MAX_SUBSTEPS and self._accumulator >= config.FIXED_DT_S:
            if self._ticks % 500 == 0:
                logger.debug("Physics accumulator saturated; dropping %.4fs", self._accumulator)
            self._accumulator = 0.0

    def _physics_tick(self, dt: float) -> None:
        tick_start = time.perf_counter()
        self._t_elapsed += dt
        self._ticks += 1

        active = [b for b in self._balls if b.active]
        suction_intensity = self._suction_intensity()
        for body in active:
            pos, vel = self._backend.get_state(body)
            force = self._force_field.compute_force(pos, vel, body.mass_kg, self._t_elapsed)
            if suction_intensity > 0.0 and self._suction_flow is not None:
                damp = max(0.05, 1.0 - 0.95 * suction_intensity)
                force = (force[0] * damp, force[1] * damp, force[2] * damp)
                force = self._suction_flow.add_to_force(force, pos, body.mass_kg, suction_intensity)
            self._backend.apply_force(body, force)

        self._backend.step(dt)

        if self._state == DrawState.PRE_MIX:
            self._premix_remaining -= dt
            if self._premix_remaining <= 0:
                self._state = DrawState.EXTRACTION
                self._mixing_remaining = config.INTER_DRAW_PAUSE_S
                self._detect_only = False
            return

        if self._state == DrawState.EXTRACTION:
            if not self._detect_only:
                self._mixing_remaining -= dt
                if self._mixing_remaining <= 0:
                    self._detect_only = True
                    self._detect_elapsed = 0.0

            if self._detect_only:
                self._detect_elapsed += dt
                captured = self._suction.check(self._balls, self._backend, self._suction_flow)
                if captured is None and self._detect_elapsed >= self._max_detect_s:
                    captured = self._suction.check_nearest_in_zone(
                        self._balls, self._backend
                    )
                if captured is not None:
                    mode = self._suction.last_capture_mode
                    if mode == "nearest":
                        self._fallback_nearest_count += 1
                    elif mode == "emergent":
                        self._fallback_emergent_count += 1
                    order = len(self._extractions) + 1
                    self._extractions.append((captured, order, self._t_elapsed))
                    self._extraction_target += 1
                    if self._extraction_target >= config.N_DRAWS:
                        self._state = DrawState.COMPLETE
                        return
                    self._mixing_remaining = config.INTER_DRAW_PAUSE_S
                    self._detect_only = False
                    self._detect_elapsed = 0.0

        elapsed = time.perf_counter() - tick_start
        if elapsed > config.FIXED_DT_S * 3 and self._ticks % 200 == 0:
            logger.debug("Slow physics tick: %.4f s", elapsed)

    def _suction_intensity(self) -> float:
        if self._state != DrawState.EXTRACTION:
            return 0.0
        if self._detect_only:
            return 1.0
        if config.SUCTION_PRIMING_FRACTION <= 0.0:
            return config.SUCTION_PRIMING_INTENSITY
        pause = config.INTER_DRAW_PAUSE_S
        if pause <= 0.0:
            return 0.0
        elapsed = pause - self._mixing_remaining
        if elapsed >= pause * config.SUCTION_PRIMING_FRACTION:
            return config.SUCTION_PRIMING_INTENSITY
        return 0.0

    def cleanup(self) -> None:
        if self._backend:
            self._backend.shutdown()

