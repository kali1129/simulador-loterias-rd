"""Chi-square, serial correlation, and gap tests on draw history."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import stats

from superkino_simulator import config
from superkino_simulator.simulation.draw import DrawResult


@dataclass
class ValidationReport:
    passed: bool
    details: dict = field(default_factory=dict)


class StatisticalValidator:
    def run_all(self, results: list[DrawResult]) -> ValidationReport:
        if len(results) < 2:
            return ValidationReport(
                passed=False,
                details={"error": "Need at least 2 draws for validation"},
            )
        chi = self._chi_square_uniformity(results)
        serial = self._serial_independence(results)
        gap = self._gap_test(results)
        structural = self._structural_profile(results)
        passed = bool(
            chi["passed"] and serial["passed"] and gap["passed"] and structural["passed"]
        )
        return ValidationReport(
            passed=passed,
            details={
                "sim_vs_teoria": {
                    "chi_square": chi,
                    "serial": serial,
                    "gap": gap,
                    "structural": structural,
                },
                # Compatibilidad temporal para consumidores antiguos.
                "chi_square": chi,
                "serial": serial,
                "gap": gap,
                "structural": structural,
            },
        )

    def _chi_square_uniformity(self, results: list[DrawResult]) -> dict:
        counts = np.zeros(config.NUMBER_MAX, dtype=np.int64)
        for r in results:
            for n in r.numbers:
                counts[n - 1] += 1
        expected = len(results) * config.N_DRAWS / config.NUMBER_MAX
        chi2, p_value = stats.chisquare(counts, f_exp=np.full(config.NUMBER_MAX, expected))
        return {
            "passed": bool(p_value > config.CHI_SQUARE_ALPHA),
            "p_value": float(p_value),
            "chi2": float(chi2),
            "expected_per_number": expected,
        }

    def _serial_independence(self, results: list[DrawResult]) -> dict:
        correlations: list[float] = []
        for i in range(len(results) - 1):
            a = np.array(results[i].numbers, dtype=float)
            b = np.array(results[i + 1].numbers, dtype=float)
            if np.std(a) > 0 and np.std(b) > 0:
                r = float(np.corrcoef(a, b)[0, 1])
                correlations.append(r)
        avg_r = float(np.mean(correlations)) if correlations else 0.0
        return {
            "passed": bool(abs(avg_r) < config.SERIAL_CORR_THRESHOLD),
            "mean_correlation": avg_r,
            "pairs_tested": len(correlations),
        }

    def _gap_test(self, results: list[DrawResult]) -> dict:
        """Inter-draw gaps per number vs geometric(p), p = N_DRAWS / NUMBER_MAX."""
        p_hit = config.N_DRAWS / config.NUMBER_MAX
        geom = stats.geom(p_hit)
        max_k = config.GAP_TEST_MAX_BIN
        passed_count = 0
        per_number: dict[int, dict] = {}

        for num in range(config.NUMBER_MIN, config.NUMBER_MAX + 1):
            gaps: list[int] = []
            last_seen: int | None = None
            for idx, draw in enumerate(results):
                if num in draw.numbers:
                    if last_seen is not None:
                        gaps.append(idx - last_seen)
                    last_seen = idx

            if len(gaps) < config.GAP_TEST_MIN_GAPS:
                per_number[num] = {"passed": True, "skipped": True, "gap_count": len(gaps)}
                passed_count += 1
                continue

            gaps_arr = np.array(gaps, dtype=np.int64)
            observed = np.bincount(gaps_arr, minlength=max_k + 2)[1 : max_k + 1]
            tail = int(gaps_arr.size - observed.sum())
            observed = np.append(observed, tail)
            expected = gaps_arr.size * np.append(
                geom.pmf(np.arange(1, max_k + 1)),
                1.0 - geom.cdf(max_k),
            )
            if np.any(expected < 5):
                per_number[num] = {
                    "passed": True,
                    "skipped": True,
                    "reason": "low_expected_counts",
                    "gap_count": len(gaps),
                }
                passed_count += 1
                continue

            chi2, p_value = stats.chisquare(observed, f_exp=expected)
            ok = bool(p_value > config.CHI_SQUARE_ALPHA)
            if ok:
                passed_count += 1
            per_number[num] = {
                "passed": ok,
                "p_value": float(p_value),
                "chi2": float(chi2),
                "mean_gap": float(gaps_arr.mean()),
                "expected_mean": float(1.0 / p_hit),
                "gap_count": len(gaps),
            }

        ratio = passed_count / config.NUMBER_MAX

        all_gaps: list[int] = []
        for num in range(config.NUMBER_MIN, config.NUMBER_MAX + 1):
            last_seen: int | None = None
            for idx, draw in enumerate(results):
                if num in draw.numbers:
                    if last_seen is not None:
                        all_gaps.append(idx - last_seen)
                    last_seen = idx

        pooled_passed = False
        pooled_p_value = 0.0
        if len(all_gaps) >= config.GAP_TEST_MIN_GAPS:
            pooled_arr = np.array(all_gaps, dtype=np.int64)
            observed = np.bincount(pooled_arr, minlength=max_k + 2)[1 : max_k + 1]
            tail = int(pooled_arr.size - observed.sum())
            observed = np.append(observed, tail)
            expected = pooled_arr.size * np.append(
                geom.pmf(np.arange(1, max_k + 1)),
                1.0 - geom.cdf(max_k),
            )
            if np.all(expected >= 5):
                _, pooled_p_value = stats.chisquare(observed, f_exp=expected)
                pooled_passed = bool(pooled_p_value > config.CHI_SQUARE_ALPHA)

        per_number_ok = ratio >= config.GAP_TEST_PASS_RATIO
        return {
            "passed": bool(pooled_passed or per_number_ok),
            "pass_ratio": ratio,
            "numbers_passed": passed_count,
            "pooled_p_value": float(pooled_p_value),
            "pooled_passed": pooled_passed,
            "method": "chi_square_geometric",
            "sample": {k: v for k, v in list(per_number.items())[:5]},
        }

    def _structural_profile(self, results: list[DrawResult]) -> dict:
        """Métricas estructurales para contrastar patrones observables del juego real."""
        primes = {
            2,
            3,
            5,
            7,
            11,
            13,
            17,
            19,
            23,
            29,
            31,
            37,
            41,
            43,
            47,
            53,
            59,
            61,
            67,
            71,
            73,
            79,
        }
        deciles = np.zeros(8, dtype=np.int64)
        quartiles = np.zeros(4, dtype=np.int64)
        parity_odd = 0
        parity_even = 0
        prime_hits = 0
        max_gaps: list[int] = []
        run2 = run3 = run4p = 0
        overlaps: list[int] = []
        mod10 = np.zeros(10, dtype=np.int64)
        fallback_nearest = 0
        fallback_emergent = 0

        for i, r in enumerate(results):
            fallback_nearest += r.fallback_nearest_count
            fallback_emergent += r.fallback_emergent_count
            nums = sorted(r.numbers)
            for n in nums:
                deciles[(n - 1) // 10] += 1
                quartiles[(n - 1) // 20] += 1
                mod10[n % 10] += 1
                if n % 2 == 0:
                    parity_even += 1
                else:
                    parity_odd += 1
                if n in primes:
                    prime_hits += 1

            local_max_gap = max((nums[j + 1] - nums[j] - 1) for j in range(len(nums) - 1))
            max_gaps.append(local_max_gap)

            streak = 1
            for j in range(1, len(nums)):
                if nums[j] == nums[j - 1] + 1:
                    streak += 1
                else:
                    if streak >= 2:
                        run2 += 1
                    if streak >= 3:
                        run3 += 1
                    if streak >= 4:
                        run4p += 1
                    streak = 1
            if streak >= 2:
                run2 += 1
            if streak >= 3:
                run3 += 1
            if streak >= 4:
                run4p += 1

            if i > 0:
                prev = set(results[i - 1].numbers)
                overlaps.append(len(prev.intersection(nums)))

        total_numbers = len(results) * config.N_DRAWS
        expected_overlap = (config.N_DRAWS * config.N_DRAWS) / config.NUMBER_MAX  # ~5
        overlap_mean = float(np.mean(overlaps)) if overlaps else 0.0
        overlap_std = float(np.std(overlaps)) if overlaps else 0.0
        prime_ratio = (prime_hits / total_numbers) if total_numbers else 0.0
        odd_ratio = (parity_odd / total_numbers) if total_numbers else 0.0
        total_extractions = len(results) * config.N_DRAWS
        fallback_total = fallback_nearest + fallback_emergent
        fallback_ratio = (fallback_total / total_extractions) if total_extractions else 0.0

        overlap_ok = abs(overlap_mean - expected_overlap) <= 1.5
        parity_ok = abs(odd_ratio - 0.5) <= 0.03
        prime_ok = abs(prime_ratio - (22 / 80)) <= 0.04
        # Heurística para detectar degeneración por clústeres extremos.
        gap_ok = float(np.mean(max_gaps)) < 26.0 if max_gaps else False
        fallback_ok = fallback_ratio <= 0.03

        return {
            "passed": bool(overlap_ok and parity_ok and prime_ok and gap_ok and fallback_ok),
            "overlap": {
                "expected_mean": expected_overlap,
                "empirical_mean": overlap_mean,
                "empirical_std": overlap_std,
                "passed": overlap_ok,
            },
            "parity": {
                "odd": parity_odd,
                "even": parity_even,
                "odd_ratio": odd_ratio,
                "passed": parity_ok,
            },
            "primes": {
                "prime_hits": prime_hits,
                "prime_ratio": prime_ratio,
                "expected_ratio": 22 / 80,
                "passed": prime_ok,
            },
            "deciles": deciles.tolist(),
            "quartiles": quartiles.tolist(),
            "modulo10": mod10.tolist(),
            "consecutive_runs": {"pairs": run2, "triples": run3, "quad_or_more": run4p},
            "max_gap": {
                "mean": float(np.mean(max_gaps)) if max_gaps else 0.0,
                "p95": float(np.percentile(max_gaps, 95)) if max_gaps else 0.0,
                "passed": gap_ok,
            },
            "fallback": {
                "nearest_count": fallback_nearest,
                "emergent_count": fallback_emergent,
                "ratio": fallback_ratio,
                "passed": fallback_ok,
            },
        }
