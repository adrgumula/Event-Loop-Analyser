"""Add up freezes into a bounded summary. Used from the watcher's thread."""

import linecache
import threading
import time
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from .advice import explain
from .attribution import (
    SYSTEM,
    UNATTRIBUTED,
    Culprit,
    Frame,
    find_culprit,
    short_path,
)
from .const import DOMAIN
from .watcher import Freeze

_MAX_SPOTS = 100
_MAX_CAUSES = 300
_SHOWN_SPOTS = 5
_RECENT = 200
_MIN_SHARE = 0.2


@dataclass(slots=True)
class Spot:
    """One function that froze the loop."""

    file: str
    function: str
    path: str
    freezes: int = 0
    total: float = 0.0
    cpu: float = 0.0
    lines: Counter[int] = field(default_factory=Counter)
    libraries: Counter[str] = field(default_factory=Counter)
    code: dict[int, str] = field(default_factory=dict)


@dataclass(slots=True)
class Cause:
    """Everything one integration did."""

    freezes: int = 0
    total: float = 0.0
    longest: float = 0.0
    cpu: float = 0.0
    likely: int = 0
    spots: dict[tuple[str, str], Spot] = field(default_factory=dict)


class Summary:
    """The running result of a session."""

    def __init__(
        self,
        medium: float,
        critical: float,
        library_owner: dict[str, str] | None = None,
        deep_lookup: Callable[
            [float, float], tuple[str | None, Frame | None] | None
        ] = lambda start, end: None,
    ) -> None:
        """Start empty. Times are in seconds."""
        self._lock = threading.Lock()
        self._medium = medium
        self._critical = critical
        self.library_owner = library_owner or {}
        self.deep_lookup = deep_lookup
        self._causes: dict[str, Cause] = {}
        self._freezes = 0
        self._total = 0.0
        self._longest = 0.0
        self._severity: Counter[str] = Counter()
        self._recent: deque[dict[str, Any]] = deque(maxlen=_RECENT)
        self._periods: deque[tuple[float, float]] = deque(maxlen=1000)

    def covers(self, start: float, end: float) -> bool:
        """Tell if a period was mostly counted as a freeze already."""
        with self._lock:
            periods = list(self._periods)
        overlap = sum(
            max(0.0, min(end, finish) - max(start, begin)) for begin, finish in periods
        )
        return overlap >= (end - start) / 2

    def severity(self, seconds: float) -> str:
        """Grade a freeze."""
        if seconds >= self._critical:
            return "critical"
        return "medium" if seconds >= self._medium else "low"

    def add(self, freeze: Freeze) -> None:
        """Add one freeze."""
        shares = self._shares(freeze)
        code = {
            (culprit.path, culprit.line): linecache.getline(
                culprit.path, culprit.line
            ).strip()[:200]
            for culprit, _ in shares
            if culprit.line
        }
        cpu_share = min(1.0, freeze.loop_cpu / freeze.duration)
        by_domain: dict[str, float] = {}
        for culprit, share in shares:
            by_domain[culprit.domain] = by_domain.get(culprit.domain, 0.0) + share
        with self._lock:
            self._periods.append((freeze.start, freeze.start + freeze.duration))
            self._freezes += 1
            self._total += freeze.duration
            self._longest = max(self._longest, freeze.duration)
            self._severity[self.severity(freeze.duration)] += 1
            for domain, share in by_domain.items():
                if domain not in self._causes and len(self._causes) >= _MAX_CAUSES:
                    domain = UNATTRIBUTED
                cause = self._causes.setdefault(domain, Cause())
                part = freeze.duration * share
                cause.freezes += 1
                cause.total += part
                cause.longest = max(cause.longest, part)
                cause.cpu += part * cpu_share
            seen: set[tuple[str, str, str]] = set()
            for culprit, share in shares:
                cause = self._causes.get(culprit.domain)
                if cause is None or not culprit.file:
                    continue
                key = (culprit.file, culprit.function)
                if key not in cause.spots and len(cause.spots) >= _MAX_SPOTS:
                    continue
                spot = cause.spots.setdefault(
                    key, Spot(culprit.file, culprit.function, culprit.path)
                )
                part = freeze.duration * share
                spot.total += part
                spot.cpu += part * cpu_share
                spot.lines[culprit.line] += max(1, int(part * 1000))
                if culprit.library and len(spot.libraries) < 20:
                    spot.libraries[culprit.library] += max(1, int(part * 1000))
                spot.code[culprit.line] = code.get((culprit.path, culprit.line), "")
                if culprit.likely:
                    cause.likely += 1
                if (culprit.domain, *key) not in seen:
                    seen.add((culprit.domain, *key))
                    spot.freezes += 1
            main = max(shares, key=lambda item: item[1])[0]
            self._recent.append(
                {
                    "at": time.time() - (time.monotonic() - freeze.start),
                    "ms": round(freeze.duration * 1000),
                    "severity": self.severity(freeze.duration),
                    "domain": main.domain,
                    "function": main.function,
                    "file": main.file,
                    "line": main.line,
                }
            )

    def _shares(self, freeze: Freeze) -> list[tuple[Culprit, float]]:
        """Split a freeze between the code that caused it. Shares add up to 1."""
        weights: dict[Culprit, float] = {}
        unknown = 0.0
        for stack, seconds in freeze.stacks.items():
            if culprit := find_culprit(stack, self.library_owner):
                weights[culprit] = weights.get(culprit, 0.0) + seconds
            else:
                unknown += seconds

        # The whole computer was busy or paused: the process got no time to run.
        if (
            freeze.starved >= freeze.duration * 0.5
            and freeze.process_cpu < freeze.starved * 0.3
        ):
            return [(Culprit(SYSTEM, "", "", 0, ""), 1.0)]

        # The stack was only seen right after the compiled code, so it may be the next
        # thing that ran. The timer of deep mode and of verbose knows better.
        afterwards = freeze.starved >= freeze.duration * 0.5
        if afterwards and weights:
            deep = self.deep_lookup(freeze.start, freeze.start + freeze.duration)
            named = self._from_deep(*deep, {}) if deep is not None else None
            if named is None:
                weights = {
                    replace(culprit, likely=True): seconds
                    for culprit, seconds in weights.items()
                }
            elif named.domain not in {culprit.domain for culprit in weights}:
                return [(named, 1.0)]

        if not weights or all(culprit.domain == "_core" for culprit in weights):
            deep = self.deep_lookup(freeze.start, freeze.start + freeze.duration)
            if deep is not None and (named := self._from_deep(*deep, weights)):
                return [(named, 1.0)]

        total = sum(weights.values())
        if total <= 0 or unknown > total * 4:
            return [(_unattributed(freeze), 1.0)]

        # Leave out integrations that only did a small part of the work.
        domains: dict[str, float] = {}
        for culprit, seconds in weights.items():
            domains[culprit.domain] = domains.get(culprit.domain, 0.0) + seconds
        keep = {name for name, part in domains.items() if part >= total * _MIN_SHARE}
        if not keep:
            keep = {max(domains, key=domains.__getitem__)}
        kept = {item: part for item, part in weights.items() if item.domain in keep}
        kept_total = sum(kept.values())
        return [(item, part / kept_total) for item, part in kept.items()]

    @staticmethod
    def _from_deep(
        owner: str | None, frame: Frame | None, weights: dict[Culprit, float]
    ) -> Culprit | None:
        """Turn what the callback timer saw into a culprit."""
        culprit = find_culprit((frame,)) if frame else None
        if culprit is not None and not culprit.domain.startswith("_"):
            return culprit
        if owner is None or owner == DOMAIN:
            return None
        # The line seen on the stack is still the best place to look.
        seen = max(weights, key=weights.__getitem__) if weights else culprit
        if seen is None:
            return Culprit(owner, "", "", 0, "", likely=True)
        return Culprit(
            owner,
            seen.file,
            seen.function,
            seen.line,
            seen.path,
            seen.library,
            likely=True,
        )

    def snapshot(self) -> dict[str, Any]:
        """Return the result so far as plain data."""
        with self._lock:
            causes = [
                self._cause(domain, cause) for domain, cause in self._causes.items()
            ]
            result = {
                "freezes": self._freezes,
                "frozen_ms": round(self._total * 1000),
                "longest_ms": round(self._longest * 1000),
                "severity": {
                    level: self._severity[level]
                    for level in ("low", "medium", "critical")
                },
                "recent": list(self._recent),
            }
        causes.sort(key=lambda item: item["total_ms"], reverse=True)
        special = {UNATTRIBUTED: "unattributed", SYSTEM: "system"}
        result["causes"] = [item for item in causes if item["domain"] not in special]
        for domain, key in special.items():
            result[key] = next(
                (item for item in causes if item["domain"] == domain), None
            )
        return result

    def _cause(self, domain: str, cause: Cause) -> dict[str, Any]:
        spots = sorted(cause.spots.values(), key=lambda item: item.total, reverse=True)
        cpu_share = cause.cpu / cause.total if cause.total else 0.0
        return {
            "domain": domain,
            "freezes": cause.freezes,
            "total_ms": round(cause.total * 1000),
            "longest_ms": round(cause.longest * 1000),
            "severity": self.severity(cause.longest),
            "cpu_share": round(cpu_share, 2),
            "likely": cause.likely * 2 > cause.freezes,
            "spots": [_spot(spot) for spot in spots[:_SHOWN_SPOTS]],
        }


def _unattributed(freeze: Freeze) -> Culprit:
    """Keep what was seen, even if it does not point to an integration."""
    if freeze.stacks:
        stack = max(freeze.stacks, key=freeze.stacks.__getitem__)
        if stack:
            path, function, line = stack[0]
            return Culprit(
                UNATTRIBUTED, short_path(path) or "Python", function, line, path
            )
    return Culprit(UNATTRIBUTED, "", "", 0, "")


def _spot(spot: Spot) -> dict[str, Any]:
    line = spot.lines.most_common(1)[0][0]
    code = spot.code.get(line, "")
    library = spot.libraries.most_common(1)[0][0] if spot.libraries else None
    cpu_share = spot.cpu / spot.total if spot.total else 0.0
    return {
        "file": spot.file,
        "function": spot.function,
        "line": line,
        "code": code,
        "library": library,
        "freezes": spot.freezes,
        "total_ms": round(spot.total * 1000),
        "explanation": explain(code, spot.function, library, cpu_share),
    }
