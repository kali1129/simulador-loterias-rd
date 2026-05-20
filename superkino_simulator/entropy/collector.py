"""Environment entropy collector for initial conditions (not draw selection)."""

from __future__ import annotations

import hashlib
import os
import struct
import time
from pathlib import Path


class EntropyCollector:
    """Combines clock, ASLR heap address, and CPU temperature into a seed."""

    def __init__(self) -> None:
        self._seed_bytes: bytes | None = None
        self._time_offset_ns: int = time.time_ns()

    def get_seed_bytes(self) -> bytes:
        if self._seed_bytes is not None:
            return self._seed_bytes

        ts_ns = time.time_ns()
        mem_addr = id(object()) & 0xFFFFFFFFFFFFFFFF
        cpu_temp = self._read_cpu_temperature()

        packed = struct.pack(">QQQ", ts_ns & 0xFFFFFFFFFFFFFFFF, mem_addr, cpu_temp)
        self._seed_bytes = hashlib.sha256(packed).digest()
        return self._seed_bytes

    @property
    def time_offset_ns(self) -> int:
        return self._time_offset_ns

    def get_ball_seed(self, ball_index: int) -> bytes:
        return hashlib.sha256(self.get_seed_bytes() + ball_index.to_bytes(2, "big")).digest()

    @staticmethod
    def _read_cpu_temperature() -> int:
        thermal = Path("/sys/class/thermal/thermal_zone0/temp")
        if thermal.is_file():
            try:
                return int(thermal.read_text().strip())
            except (OSError, ValueError):
                pass
        return os.getpid() & 0xFFFFFFFFFFFFFFFF
