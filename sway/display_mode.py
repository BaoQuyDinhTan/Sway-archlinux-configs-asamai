#!/usr/bin/env python3
"""Select advertised display timings without owning Sway layout.

Sway and switch_display.sh own enable/disable, placement, and workspaces. This
session helper only changes the mode of active outputs:

* automatic: highest advertised resolution, then highest refresh there;
* external compatibility: 60/59.94 Hz at the preferred resolution, else preferred.

Preferred/current flags and advertised timings come from wlr-randr's JSON
output. Mode changes are issued through Sway IPC and read back from Sway.
"""

from __future__ import annotations

import argparse
import copy
import fcntl
import json
import math
import os
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Sequence

POLICIES = ("auto", "compatibility")
POLICY_LABELS = {
    "auto": "Automatic refresh",
    "compatibility": "Preferred / 60 Hz",
}
INTERNAL_PREFIXES = ("eDP-", "LVDS-", "DSI-")
DEBOUNCE_SECONDS = 0.35
READBACK_ATTEMPTS = 20
READBACK_INTERVAL = 0.05
BLOCK_SECONDS = 10.0


@dataclass(frozen=True)
class Mode:
    width: int
    height: int
    refresh: int  # millihertz, exact value advertised by the compositor
    preferred: bool = field(default=False, compare=False)

    @property
    def resolution(self) -> tuple[int, int]:
        return (self.width, self.height)


@dataclass(frozen=True)
class OutputInfo:
    name: str
    make: str
    model: str
    serial: str
    enabled: bool
    modes: tuple[Mode, ...]


@dataclass(frozen=True)
class Selection:
    target: Mode
    fallback: Mode


@dataclass(frozen=True)
class ReconcileResult:
    output: str
    status: str
    message: str


def is_external(name: str) -> bool:
    return not name.startswith(INTERNAL_PREFIXES)


def refresh_to_mhz(value: object) -> int:
    try:
        hertz = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid refresh value: {value!r}") from exc
    if not math.isfinite(hertz) or hertz <= 0:
        raise ValueError(f"invalid refresh value: {value!r}")
    return int(round(hertz * 1000))


def mode_spec(mode: Mode) -> str:
    """Format an exact advertised timing for Sway's output mode command."""
    return f"{mode.width}x{mode.height}@{mode.refresh // 1000}.{mode.refresh % 1000:03d}Hz"


def mode_label(mode: Mode) -> str:
    return mode_spec(mode).removesuffix("Hz")


def parse_wlr_outputs(payload: object) -> list[OutputInfo]:
    if not isinstance(payload, list):
        raise ValueError("wlr-randr JSON did not return a list of outputs")
    outputs: list[OutputInfo] = []
    for raw in payload:
        if not isinstance(raw, dict):
            raise ValueError("invalid output entry in wlr-randr JSON")
        name = raw.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError("output entry has no name")
        modes: list[Mode] = []
        raw_modes = raw.get("modes", [])
        if not isinstance(raw_modes, list):
            raise ValueError(f"invalid modes for output {name}")
        for item in raw_modes:
            if not isinstance(item, dict):
                raise ValueError(f"invalid mode for output {name}")
            try:
                width = int(item["width"])
                height = int(item["height"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"invalid mode size for output {name}") from exc
            if width <= 0 or height <= 0:
                raise ValueError(f"invalid mode size for output {name}")
            modes.append(
                Mode(
                    width,
                    height,
                    refresh_to_mhz(item.get("refresh")),
                    bool(item.get("preferred", False)),
                )
            )
        outputs.append(
            OutputInfo(
                name=name,
                make=str(raw.get("make") or ""),
                model=str(raw.get("model") or ""),
                serial=str(raw.get("serial") or ""),
                enabled=bool(raw.get("enabled", False)),
                modes=tuple(modes),
            )
        )
    return outputs


def output_identity(output: OutputInfo) -> str:
    make = output.make.strip() or "unknown-make"
    model = output.model.strip() or "unknown-model"
    serial = output.serial.strip()
    if serial and serial.lower() != "unknown":
        return f"{make}|{model}|{serial}"
    return f"{make}|{model}|connector:{output.name}"


def select_mode(
    modes: Sequence[Mode], policy: str, current: Mode | None = None
) -> Selection | None:
    """Choose an advertised timing and a safe fallback."""
    if not modes:
        return None
    preferred_modes = {mode for mode in modes if mode.preferred}
    preferred = next(iter(preferred_modes)) if len(preferred_modes) == 1 else None
    if policy != "compatibility":
        target = max(modes, key=lambda mode: (mode.width * mode.height, mode.refresh))
        fallback = preferred or (current if current in modes else target)
        return Selection(target, fallback)
    if preferred is None:
        return None
    near_60 = [
        mode for mode in modes
        if mode.resolution == preferred.resolution and 59000 <= mode.refresh <= 60500
    ]
    target = min(near_60, key=lambda mode: abs(mode.refresh - 60000), default=preferred)
    return Selection(target, preferred)


def modes_fingerprint(modes: Iterable[Mode]) -> tuple[tuple[int, int, int, bool], ...]:
    return tuple(
        sorted({(mode.width, mode.height, mode.refresh, mode.preferred) for mode in modes})
    )


def sway_current_mode(output: dict) -> Mode | None:
    current = output.get("current_mode")
    if not isinstance(current, dict):
        return None
    try:
        width = int(current["width"])
        height = int(current["height"])
        refresh = int(round(float(current["refresh"])))
    except (KeyError, TypeError, ValueError):
        return None
    if width <= 0 or height <= 0 or refresh <= 0:
        return None
    return Mode(width, height, refresh)


def sway_advertised_modes(output: dict) -> set[Mode]:
    result: set[Mode] = set()
    for item in output.get("modes", []) or []:
        if not isinstance(item, dict):
            continue
        try:
            width = int(item["width"])
            height = int(item["height"])
            refresh = int(round(float(item["refresh"])))
        except (KeyError, TypeError, ValueError):
            continue
        if width > 0 and height > 0 and refresh > 0:
            result.add(Mode(width, height, refresh))
    return result


class PreferenceStore:
    """Per-display refresh policy, persisted outside the Sway config."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def _read(self) -> dict[str, str]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return {}
        if not isinstance(raw, dict):
            return {}
        policies = raw.get("policies")
        if not isinstance(policies, dict):
            return {}
        return {
            str(identity): policy
            for identity, policy in policies.items()
            if policy in POLICIES
        }

    def get(self, identity: str) -> str:
        return self._read().get(identity, "auto")

    def set(self, identity: str, policy: str) -> None:
        if policy not in POLICIES:
            raise ValueError(f"unsupported refresh policy: {policy}")
        policies = self._read()
        if policy == "auto":
            policies.pop(identity, None)
        else:
            policies[identity] = policy
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".preferences.", dir=str(self.path.parent))
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(
                    {"version": 1, "policies": policies},
                    handle,
                    indent=2,
                    sort_keys=True,
                )
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise


class RotatingFileLogger:
    def __init__(self, path: Path | None, max_bytes: int = 256 * 1024):
        self.path = path
        self.max_bytes = max_bytes

    def __call__(self, message: str) -> None:
        line = f"{datetime.now().astimezone().isoformat(timespec='seconds')} {message}\n"
        if self.path is None:
            sys.stderr.write(line)
            return
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size >= self.max_bytes:
                os.replace(self.path, self.path.with_name(self.path.name + ".1"))
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line)
        except OSError:
            pass


def find_wlr_randr() -> str:
    override = os.environ.get("SWAY_DISPLAY_WLR_RANDR")
    candidates = [
        override,
        shutil.which("wlr-randr"),
        str(Path.home() / ".local/bin/wlr-randr"),
        "/usr/bin/wlr-randr",
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    raise FileNotFoundError("wlr-randr is not installed or not executable")


class SystemAdapter:
    def __init__(self):
        self.wlr_randr = find_wlr_randr()

    @staticmethod
    def _run(arguments: list[str], timeout: float = 4.0) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            arguments,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    def get_sway_outputs(self) -> list[dict]:
        result = self._run(["swaymsg", "-t", "get_outputs"])
        if result.returncode != 0:
            raise RuntimeError(f"swaymsg get_outputs failed: {result.stderr.strip()}")
        payload = json.loads(result.stdout)
        if not isinstance(payload, list):
            raise RuntimeError("swaymsg get_outputs returned unexpected JSON")
        return payload

    def get_wlr_outputs(self) -> list[dict]:
        result = self._run([self.wlr_randr, "--json"])
        if result.returncode != 0:
            raise RuntimeError(f"wlr-randr --json failed: {result.stderr.strip()}")
        payload = json.loads(result.stdout)
        if not isinstance(payload, list):
            raise RuntimeError("wlr-randr --json returned unexpected JSON")
        return payload

    def apply_mode(self, name: str, mode: Mode) -> None:
        result = self._run(["swaymsg", "output", name, "mode", mode_spec(mode)])
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(f"swaymsg rejected mode change: {detail}")
        stdout = result.stdout.strip()
        if stdout:
            try:
                response = json.loads(stdout)
            except json.JSONDecodeError:
                response = None
            items = response if isinstance(response, list) else [response]
            if any(isinstance(item, dict) and item.get("success") is False for item in items):
                raise RuntimeError(f"swaymsg rejected mode change: {stdout}")


class Reconciler:
    def __init__(
        self,
        adapter,
        store: PreferenceStore,
        logger: Callable[[str], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        readback_attempts: int = READBACK_ATTEMPTS,
        readback_interval: float = READBACK_INTERVAL,
        block_seconds: float = BLOCK_SECONDS,
    ):
        self.adapter = adapter
        self.store = store
        self.log = logger or (lambda message: None)
        self.clock = clock
        self.sleep = sleep
        self.readback_attempts = max(1, readback_attempts)
        self.readback_interval = readback_interval
        self.block_seconds = block_seconds
        self._blocked: dict[str, tuple[tuple, float]] = {}

    @staticmethod
    def _by_name(outputs: list[dict]) -> dict[str, dict]:
        result: dict[str, dict] = {}
        for output in outputs:
            if isinstance(output, dict) and isinstance(output.get("name"), str):
                result[output["name"]] = output
        return result

    def _readback(
        self, name: str, wanted: Mode, attempts: int | None = None
    ) -> tuple[bool, Mode | None, str]:
        attempts = attempts or self.readback_attempts
        last_error = ""
        current: Mode | None = None
        for attempt in range(attempts):
            try:
                outputs = self._by_name(self.adapter.get_sway_outputs())
                output = outputs.get(name)
                if output is not None and output.get("active") and output.get("power"):
                    current = sway_current_mode(output)
                    if current == wanted:
                        return True, current, ""
                else:
                    current = None
                    last_error = "output is no longer active and powered"
            except Exception as exc:  # keep polling briefly if Sway is mid-commit
                last_error = str(exc)
            if attempt + 1 < attempts:
                self.sleep(self.readback_interval)
        return False, current, last_error or "Sway readback did not match requested mode"

    def _apply_and_verify(self, name: str, mode: Mode) -> tuple[bool, Mode | None, str]:
        apply_error = ""
        try:
            self.adapter.apply_mode(name, mode)
        except Exception as exc:
            apply_error = str(exc)
        verified, current, readback_error = self._readback(name, mode)
        if verified:
            return True, current, ""
        return False, current, apply_error or readback_error

    def _fresh(self, name: str) -> tuple[dict, OutputInfo, dict[str, OutputInfo]] | None:
        try:
            sway = self._by_name(self.adapter.get_sway_outputs())
            wlr_list = parse_wlr_outputs(self.adapter.get_wlr_outputs())
        except Exception as exc:
            self.log(f"{name}: could not re-read outputs for fallback: {exc}")
            return None
        wlr = {output.name: output for output in wlr_list}
        if name not in sway or name not in wlr:
            self.log(f"{name}: output disappeared before fallback")
            return None
        return sway[name], wlr[name], wlr

    def _fallback(
        self,
        name: str,
        identity: str,
        policy: str,
        target: Mode,
    ) -> ReconcileResult:
        fresh = self._fresh(name)
        if fresh is None:
            return ReconcileResult(name, "failed", f"{name}: could not confirm fallback")
        sway_output, wlr_output, _ = fresh
        if not (sway_output.get("active") and sway_output.get("power")):
            return ReconcileResult(name, "failed", f"{name}: output inactive before fallback")
        current = sway_current_mode(sway_output)
        selection = select_mode(wlr_output.modes, policy, current)
        if selection is None:
            self.log(f"{name}: fallback skipped; preferred timing is no longer reliable")
            return ReconcileResult(name, "failed", f"{name}: no advertised preferred fallback")
        fallback = selection.fallback
        fingerprint = modes_fingerprint(wlr_output.modes)

        if current == target:
            self.log(f"{name}: verified {mode_label(target)} after refresh")
            self._blocked.pop(identity, None)
            return ReconcileResult(name, "applied", f"{name}: {mode_label(target)}")

        if current == fallback:
            self.log(
                f"{name}: target {mode_label(target)} rejected; already on fallback "
                f"{mode_label(fallback)}"
            )
            self._remember_failure(identity, policy, target, fallback, fingerprint, current)
            return ReconcileResult(name, "fallback", f"{name}: fallback {mode_label(fallback)}")

        if fallback == target or fallback not in sway_advertised_modes(sway_output):
            message = f"{name}: preferred fallback is not advertised; kept working mode"
            self.log(message)
            self._remember_failure(identity, policy, target, fallback, fingerprint, current)
            return ReconcileResult(name, "failed", message)

        self.log(
            f"{name}: trying fallback {mode_label(fallback)} after "
            f"{mode_label(target)} was rejected"
        )
        ok, current_after, detail = self._apply_and_verify(name, fallback)
        if ok:
            self.log(f"{name}: verified fallback {mode_label(fallback)}")
            self._remember_failure(identity, policy, target, fallback, fingerprint, fallback)
            return ReconcileResult(name, "fallback", f"{name}: fallback {mode_label(fallback)}")
        message = f"{name}: preferred fallback failed ({detail}); kept working mode"
        self.log(message)
        latest = self._fresh(name)
        if latest is not None:
            current_after = sway_current_mode(latest[0]) or current_after
            fingerprint = modes_fingerprint(latest[1].modes)
        self._remember_failure(identity, policy, target, fallback, fingerprint, current_after)
        return ReconcileResult(name, "failed", message)

    def _remember_failure(
        self,
        identity: str,
        policy: str,
        target: Mode,
        fallback: Mode,
        fingerprint: tuple,
        current: Mode | None,
    ) -> None:
        key = (policy, target, fallback, fingerprint, current)
        self._blocked[identity] = (key, self.clock() + self.block_seconds)

    def match_external_aspect(self, source: str, external: str) -> None:
        outputs = self._by_name(self.adapter.get_sway_outputs())
        laptop = outputs.get(source, {})
        target_output = outputs.get(external, {})
        current = sway_current_mode(laptop)
        target = sway_current_mode(target_output)
        if current is None or target is None or not all(
            output.get("active") and output.get("power") for output in (laptop, target_output)
        ):
            raise RuntimeError("Both displays must be active to match the external aspect ratio.")

        # Compare physical pixel dimensions in the same orientation. Allow
        # a 0.1% rounding difference for timings such as 1366 × 768.
        rotated = {"90", "270", "flipped-90", "flipped-270"}
        width, height = target.resolution
        if (laptop.get("transform") in rotated) != (target_output.get("transform") in rotated):
            width, height = height, width
        candidates = [
            mode for mode in sway_advertised_modes(laptop)
            if abs(mode.width * height - mode.height * width) * 1000 <= mode.height * width
        ]
        if not candidates:
            raise RuntimeError(f"{source} has no mode matching {external}'s aspect ratio.")
        wanted = max(
            candidates,
            key=lambda mode: (mode.resolution == (width, height), mode.width * mode.height, mode.refresh),
        )
        if wanted == current:
            return
        ok, _actual, detail = self._apply_and_verify(source, wanted)
        if not ok:
            self._apply_and_verify(source, current)
            raise RuntimeError(f"{source} could not switch to {mode_spec(wanted)}: {detail}")
        self.log(f"{source}: verified {mode_spec(wanted)} for mirroring to {external}")

    def reconcile(self, names: Sequence[str] | None = None, *, maximize: bool = False) -> list[ReconcileResult]:
        try:
            sway_list = self.adapter.get_sway_outputs()
            wlr_list = parse_wlr_outputs(self.adapter.get_wlr_outputs())
        except Exception as exc:
            message = f"could not read display state; kept working modes: {exc}"
            self.log(message)
            return [ReconcileResult("*", "failed", message)]

        sway = self._by_name(sway_list)
        wlr = {output.name: output for output in wlr_list}
        results: list[ReconcileResult] = []
        seen: set[str] = set()
        preserve_laptop = names is None and mirror_running()

        for name in sway if names is None else dict.fromkeys(names):
            if preserve_laptop and not is_external(name):
                continue
            sway_output = sway.get(name)
            info = wlr.get(name)
            if info is None or sway_output is None:
                continue
            identity = output_identity(info)
            if not (sway_output.get("active") and sway_output.get("power")):
                continue
            current = sway_current_mode(sway_output)
            if current is None:
                continue
            seen.add(identity)
            policy = self.store.get(identity) if is_external(name) else "auto"
            if maximize and policy != "auto":
                self.store.set(identity, "auto")
                policy = "auto"
            selection = select_mode(info.modes, policy, current)
            if selection is None:
                self.log(f"{name}: no suitable timing advertised; kept working mode")
                results.append(
                    ReconcileResult(name, "skipped", f"{name}: no suitable timing advertised")
                )
                continue
            target = selection.target
            fallback = selection.fallback

            if current == target:
                self._blocked.pop(identity, None)
                results.append(
                    ReconcileResult(name, "unchanged", f"{name}: {mode_label(current)}")
                )
                continue

            fingerprint = modes_fingerprint(info.modes)
            block_key = (policy, target, fallback, fingerprint, current)
            now = self.clock()
            blocked = self._blocked.get(identity)
            if blocked is not None and blocked[0] == block_key and now < blocked[1]:
                results.append(
                    ReconcileResult(
                        name,
                        "skipped",
                        f"{name}: recent mode rejection is cooling down",
                    )
                )
                continue

            if target not in sway_advertised_modes(sway_output):
                message = f"{name}: target {mode_label(target)} is not advertised by Sway"
                self.log(message)
                results.append(self._fallback(name, identity, policy, target))
                continue

            self.log(
                f"{name}: switching {mode_label(current)} -> {mode_label(target)} "
                f"({POLICY_LABELS[policy]})"
            )
            ok, _current_after, detail = self._apply_and_verify(name, target)
            if ok:
                self.log(f"{name}: verified {mode_label(target)} ({POLICY_LABELS[policy]})")
                self._blocked.pop(identity, None)
                results.append(ReconcileResult(name, "applied", f"{name}: {mode_label(target)}"))
                continue

            self.log(f"{name}: target {mode_label(target)} failed ({detail}); trying fallback")
            results.append(self._fallback(name, identity, policy, target))

        if names is None:
            self._blocked = {key: value for key, value in self._blocked.items() if key in seen}
        return results


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME")
    if not base:
        base = str(Path.home() / ".local/state")
    return Path(base) / "sway-display-mode"


def lock_file(path: Path, blocking: bool) -> object | None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = path.open("a+", encoding="utf-8")
    flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
    try:
        fcntl.flock(handle.fileno(), flags)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def mirror_running() -> bool:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    socket = os.environ.get("SWAYSOCK")
    if not runtime or not socket:
        return False
    path = Path(runtime) / f"display-mirror-{Path(socket).name}.lock"
    if not path.exists():
        return False
    handle = lock_file(path, blocking=False)
    if handle is None:
        return True
    handle.close()
    return False


def reconcile_locked(
    reconciler: Reconciler,
    action_lock_path: Path,
    logger: Callable[[str], None],
    names: Sequence[str] | None = None,
    *,
    maximize: bool = False,
) -> list[ReconcileResult]:
    lock = None
    try:
        lock = lock_file(action_lock_path, blocking=True)
        return reconciler.reconcile(names, maximize=maximize)
    except Exception as exc:
        logger(f"reconcile failed: {exc}")
        return [ReconcileResult("*", "failed", str(exc))]
    finally:
        if lock is not None:
            lock.close()


def watch(adapter: SystemAdapter, store: PreferenceStore, logger: RotatingFileLogger, directory: Path) -> int:
    watcher_lock = lock_file(directory / "watcher.lock", blocking=False)
    if watcher_lock is None:
        return 0
    subscriber = None
    selector = None
    old_handlers: dict[int, object] = {}

    def stop(_signum, _frame):
        raise SystemExit(0)

    try:
        for signum in (signal.SIGTERM, signal.SIGINT):
            old_handlers[signum] = signal.getsignal(signum)
            signal.signal(signum, stop)
        reconciler = Reconciler(adapter, store, logger=logger)
        try:
            subscriber = subprocess.Popen(
                ["swaymsg", "-t", "subscribe", "-m", '["output"]'],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
        except OSError as exc:
            logger(f"could not subscribe to Sway output events: {exc}")
            return 1
        if subscriber.stdout is None:
            logger("Sway subscription has no output stream")
            return 1
        try:
            selector = selectors.DefaultSelector()
            selector.register(subscriber.stdout, selectors.EVENT_READ)
            logger("display mode watcher started")
            reconcile_locked(reconciler, directory / "action.lock", logger)
            pending = False
            deadline = 0.0
            while True:
                now = time.monotonic()
                timeout = max(0.0, deadline - now) if pending else None
                events = selector.select(timeout)
                if events:
                    try:
                        data = os.read(subscriber.stdout.fileno(), 4096)
                    except BlockingIOError:
                        data = b""
                    if not data:
                        break
                    pending = True
                    deadline = time.monotonic() + DEBOUNCE_SECONDS
                elif pending and time.monotonic() >= deadline:
                    reconcile_locked(reconciler, directory / "action.lock", logger)
                    pending = False
        finally:
            if selector is not None:
                try:
                    selector.close()
                except Exception:
                    pass
            if subscriber is not None and subscriber.poll() is None:
                subscriber.terminate()
                try:
                    subscriber.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    subscriber.kill()
        return 0
    except SystemExit:
        return 0
    finally:
        for signum, handler in old_handlers.items():
            signal.signal(signum, handler)
        if watcher_lock is not None:
            watcher_lock.close()


def find_sway_and_wlr(name: str, adapter: SystemAdapter) -> tuple[dict, OutputInfo]:
    sway = {output.get("name"): output for output in adapter.get_sway_outputs() if isinstance(output, dict)}
    wlr = {output.name: output for output in parse_wlr_outputs(adapter.get_wlr_outputs())}
    if name not in sway:
        raise RuntimeError(f"output {name} is not connected")
    if name not in wlr:
        raise RuntimeError(f"output {name} has no mode metadata")
    return sway[name], wlr[name]


def describe_current(name: str, adapter: SystemAdapter) -> str:
    sway = {output.get("name"): output for output in adapter.get_sway_outputs() if isinstance(output, dict)}
    output = sway.get(name)
    if output is None:
        return "disconnected"
    current = sway_current_mode(output)
    if current is None:
        return "disabled"
    return mode_label(current)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--watch", action="store_true", help="run the session output-event watcher")
    mode.add_argument("--reconcile", action="store_true", help="reconcile all outputs once")
    mode.add_argument(
        "--maximize", nargs="+", metavar="OUTPUT",
        help="restore automatic timing for these outputs and verify their modes",
    )
    mode.add_argument(
        "--match-aspect", metavar="EXTERNAL",
        help="temporarily match the laptop mode to the active external display",
    )
    mode.add_argument(
        "--set-policy",
        choices=POLICIES,
        help="save and apply a refresh policy for one external display",
    )
    parser.add_argument("--output", help="output name for --set-policy or --match-aspect")
    args = parser.parse_args(argv)
    if args.set_policy and not args.output:
        parser.error("--set-policy requires --output")
    if args.match_aspect and (not args.output or is_external(args.output) or not is_external(args.match_aspect)):
        parser.error("--match-aspect EXTERNAL requires --output with a laptop connector")

    directory = state_dir()
    logger = RotatingFileLogger(directory / "display-mode.log")
    store = PreferenceStore(directory / "preferences.json")
    try:
        adapter = SystemAdapter()
    except Exception as exc:
        logger(f"cannot start display helper: {exc}")
        print(f"Display helper unavailable: {exc}", file=sys.stderr)
        return 1

    if args.watch:
        return watch(adapter, store, logger, directory)

    if args.match_aspect:
        try:
            with lock_file(directory / "action.lock", blocking=True):
                Reconciler(adapter, store, logger=logger).match_external_aspect(args.output, args.match_aspect)
        except Exception as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0

    if args.reconcile or args.maximize:
        reconciler = Reconciler(adapter, store, logger=logger)
        results = reconcile_locked(
            reconciler, directory / "action.lock", logger, args.maximize,
            maximize=bool(args.maximize),
        )
        for result in results:
            if result.status == "failed":
                print(result.message, file=sys.stderr)
        return 1 if any(result.status == "failed" for result in results) else 0

    name = args.output
    assert name is not None
    if not is_external(name):
        print(f"{name} is the internal display; refresh policy only applies to external displays", file=sys.stderr)
        return 1
    lock = lock_file(directory / "action.lock", blocking=True)
    try:
        _sway_output, info = find_sway_and_wlr(name, adapter)
        identity = output_identity(info)
        store.set(identity, args.set_policy)
        reconciler = Reconciler(adapter, store, logger=logger)
        results = reconciler.reconcile((name,))
        failed = [result for result in results if result.output == name and result.status == "failed"]
        actual = describe_current(name, adapter)
        if failed:
            print(f"{name}: could not apply {POLICY_LABELS[args.set_policy]}; kept {actual}", file=sys.stderr)
            return 1
        print(f"{name}: {actual} ({POLICY_LABELS[args.set_policy]})")
        return 0
    except Exception as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        return 1
    finally:
        lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
