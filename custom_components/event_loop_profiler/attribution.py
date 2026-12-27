"""Work out which integration a call stack belongs to.

Nothing in this module needs Home Assistant, so it can be tested on its own.
A stack is a list of (file, function, line), innermost call first.
"""

import os
import re
import sysconfig
from collections.abc import Callable, Mapping
from dataclasses import dataclass

type Frame = tuple[str, str, int]
type Stack = tuple[Frame, ...]

CORE = "_core"
UNATTRIBUTED = "_unattributed"
SYSTEM = "_system"

_COMPONENT = re.compile(
    r"(?:^|/)(custom_components|homeassistant/components)/([^/]+)/(.+)$"
)
_PACKAGE = re.compile(r"/(?:site|dist)-packages/(.+)$")
_CORE = re.compile(r"(?:^|/)(homeassistant/(?:helpers|util|auth|[a-z_]+\.py).*)$")
_STDLIB = os.path.realpath(sysconfig.get_paths()["stdlib"]).replace("\\", "/") + "/"
_OWN_WRAPPER = "event_loop_profiler/deep.py"

# These integrations mostly carry other integrations' work. When another
# integration is further out on the stack, that one is the better answer.
_CARRIERS = frozenset(
    {
        "air_quality", "alarm_control_panel", "binary_sensor", "button", "calendar",
        "camera", "climate", "cover", "date", "datetime", "device_tracker", "event",
        "fan", "http", "humidifier", "image", "lawn_mower", "light", "lock",
        "media_player", "notify", "number", "remote", "scene", "select", "sensor",
        "siren", "stt", "switch", "text", "time", "todo", "tts", "update", "vacuum",
        "valve", "water_heater", "weather", "websocket_api",
    }
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Culprit:
    """Where the time went."""

    domain: str
    file: str
    function: str
    line: int
    path: str
    library: str | None = None
    likely: bool = False


def is_idle(stack: Stack) -> bool:
    """Tell if the event loop is only waiting for something to do."""
    return (
        len(stack) > 1
        and stack[0][1] == "select"
        and stack[0][0].endswith("selectors.py")
        and stack[1][1] == "_run_once"
        and stack[1][0].endswith("base_events.py")
    )


def short_path(path: str) -> str:
    """Return a path without anything that is specific to this computer."""
    path = path.replace("\\", "/")
    if match := _COMPONENT.search(path):
        return f"{match[2]}/{match[3]}"
    if match := _PACKAGE.search(path):
        return match[1]
    if match := _CORE.search(path):
        return match[1]
    if path.startswith("<"):
        return path
    return path.rsplit("/", 1)[-1]


def _is_stdlib(path: str) -> bool:
    if "/site-packages/" in path or "/dist-packages/" in path:
        return False
    return path.startswith((_STDLIB, "<")) or bool(
        re.search(r"/lib/python3\.\d+/", path)
    )


def _library(stack: Stack, before: int) -> str | None:
    """Name the library code that ran below the frame at index `before`."""
    for path, function, line in stack[:before]:
        clean = path.replace("\\", "/")
        if not _is_stdlib(clean) and not _COMPONENT.search(clean):
            return f"{short_path(path)}, line {line}, in {function}"
    return None


def find_culprit(
    stack: Stack,
    library_owner: Callable[[str], str | None] | Mapping[str, str] | None = None,
) -> Culprit | None:
    """Find the code to blame for a stack, or None when nothing fits."""
    found: list[tuple[int, str]] = []
    for index, (path, _, _) in enumerate(stack):
        clean = path.replace("\\", "/")
        if clean.endswith(_OWN_WRAPPER):
            continue
        if match := _COMPONENT.search(clean):
            found.append((index, match[2]))
    if found:
        index, domain = found[0]
        if domain in _CARRIERS:
            index, domain = next(
                (item for item in found if item[1] not in _CARRIERS), found[0]
            )
        path, function, line = stack[index]
        return Culprit(
            domain, short_path(path), function, line, path, _library(stack, index)
        )

    # Libraries often call back on the loop with no integration on the stack.
    if library_owner is not None:
        look_up = (
            library_owner.get if isinstance(library_owner, Mapping) else library_owner
        )
        for path, function, line in stack:
            match = _PACKAGE.search(path.replace("\\", "/"))
            if match and (owner := look_up(match[1].split("/", 1)[0])):
                return Culprit(
                    owner, short_path(path), function, line, path, None, likely=True
                )

    for path, function, line in stack:
        clean = path.replace("\\", "/")
        if _CORE.search(clean) and not clean.endswith(
            ("homeassistant/runner.py", "homeassistant/__main__.py")
        ):
            return Culprit(
                CORE, short_path(path), function, line, path, _library(stack, 0)
            )
    return None
