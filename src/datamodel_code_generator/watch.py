"""Watch mode for automatic code regeneration."""

from __future__ import annotations

import sys
import threading
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from typing import TYPE_CHECKING, Any

from datamodel_code_generator._message_text import install_command
from datamodel_code_generator._shared_types import Exit

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from datamodel_code_generator._cli_config import Config
    from datamodel_code_generator.watch_dependencies import WatchDependencies

_PENDING_CHANGE_SAMPLE_LIMIT = 32


def _get_watchfiles() -> Any:
    """Lazily import watchfiles."""
    try:
        import watchfiles  # noqa: PLC0415
    except ImportError as exc:
        msg = f"Please run {install_command('watch')} to use watch mode"
        raise Exception(msg) from exc  # noqa: TRY002
    return watchfiles


def _changed_since_generation(dependencies: WatchDependencies) -> bool:
    """Return whether a dependency differs from what the last generation read."""
    return dependencies._changed_since_generation()  # noqa: SLF001


def _watch_filter(
    dependencies: WatchDependencies, *, accept_directory_events: bool = False
) -> Callable[[Any, str], bool]:
    def includes_dependency(_change: Any, path: str) -> bool:
        return dependencies.accepts_event(Path(path), accept_directory_events=accept_directory_events)

    return includes_dependency


def _force_polling() -> bool:
    """Avoid the macOS native backend's atomic-replace blind spot."""
    return sys.platform == "darwin"


def _regenerate(regenerate: Callable[[], Exit]) -> None:
    from datamodel_code_generator.model.base import _clear_custom_template_caches  # noqa: PLC0415

    _clear_custom_template_caches()
    if regenerate() == Exit.OK:
        return
    msg = "Generation failed"
    raise RuntimeError(msg)


@dataclass(frozen=True)
class _WatchContext:
    watchfiles: Any
    config: Config
    dependencies: WatchDependencies
    regenerate: Callable[[], Exit]
    watch_path: Path
    watch_delay: float | None = None

    @property
    def effective_watch_delay(self) -> float:
        """Return the outer scheduler delay, defaulting to the generation config."""
        return self.config.watch_delay if self.watch_delay is None else self.watch_delay


@dataclass(slots=True)
class _WatcherState:
    """Small hand-off from the watch thread to the regeneration loop, bounded by the dependency graph."""

    pending_change_sample: set[tuple[Any, str]]
    has_pending_changes: bool = False
    pending_paths: set[str] = field(default_factory=set)
    error: BaseException | None = None
    exhausted: bool = False
    started: bool = False

    def add_changes(self, changes: set[tuple[Any, str]]) -> None:
        """Keep a diagnostic sample and the distinct changed paths without retaining an unbounded event stream."""
        self.has_pending_changes = True
        self.pending_paths.update(path for _change, path in changes)
        remaining = _PENDING_CHANGE_SAMPLE_LIMIT - len(self.pending_change_sample)
        if remaining > 0:
            self.pending_change_sample.update(islice(changes, remaining))

    def take_changes(self) -> tuple[set[tuple[Any, str]], set[str]]:
        """Drain the diagnostic sample and the changed paths."""
        changes = self.pending_change_sample.copy()
        paths = self.pending_paths.copy()
        self.pending_change_sample.clear()
        self.pending_paths.clear()
        self.has_pending_changes = False
        return changes, paths

    @property
    def is_ready(self) -> bool:
        """Whether the main watch loop has work, an error, or completion to process."""
        return self.has_pending_changes or self.error is not None or self.exhausted


def _regenerate_after_change(announcement: str, regenerate: Callable[[], Exit]) -> None:
    print(f"\n{announcement}")
    print("Regenerating...")
    try:
        _regenerate(regenerate)
        print("Done.")
    except Exception as e:  # noqa: BLE001
        print(f"Error: {e}", file=sys.stderr)


def _watch_stream(watchfiles: Any, watch_roots: tuple[Path, ...], **options: Any) -> Iterator[set[tuple[Any, str]]]:
    """Yield the change batches of a watcher on ``watch_roots``.

    A watcher that cannot start because a directory below a root is unreadable starts again skipping such directories.
    Only then: skipping also silences the ``FileNotFoundError`` of a root that vanished before the watcher started.
    """
    try:
        yield from watchfiles.watch(*watch_roots, **options)
    except PermissionError:
        yield from watchfiles.watch(*watch_roots, ignore_permission_denied=True, **options)


def _watch_changes(
    context: _WatchContext,
    watch_roots: tuple[Path, ...],
    stop_event: threading.Event,
    condition: threading.Condition,
    state: _WatcherState,
) -> None:
    """Publish filesystem changes from the persistent background watch stream.

    The stream yields every batch unfiltered: a batch with no event in the dependency graph counts as a poll without
    changes, as a timeout does. A polling watcher reports a vanished root again on every poll and so never times out
    while one outside the graph is missing; filtered out inside the stream, its batches would starve the fingerprint
    check that notices a missing dependency appearing. A batch whose changes the last generation already saw, such as
    the late events of a change a fingerprint fallback regenerated, starts no generation; the regeneration loop judges
    the changes again once a generation that started meanwhile has published what it saw.

    The first batch, empty after a timeout or not, marks the watcher started: watchfiles creates the watcher when the
    stream is first iterated and keeps every event from then on. It sleeps one step, the watch delay, before it checks
    for a timeout, so the first batch comes up to one watch delay after the watcher exists, two on macOS, where the
    native watcher reports recent events such as the last generation's writes and the batch waits out their debounce.
    """
    force_polling = _force_polling()
    includes_dependency = _watch_filter(context.dependencies, accept_directory_events=True)
    debounce_ms = max(1, int(context.effective_watch_delay * 1000))
    poll_delay_ms = min(300, debounce_ms)
    pending_polling_fallback = False
    try:
        for raw_changes in _watch_stream(
            context.watchfiles,
            watch_roots,
            debounce=debounce_ms,
            step=debounce_ms,
            force_polling=force_polling,
            poll_delay_ms=poll_delay_ms,
            recursive=True,
            rust_timeout=poll_delay_ms,
            stop_event=stop_event,
            watch_filter=None,
            yield_on_timeout=True,
        ):
            if not state.started:
                with condition:
                    state.started = True
                    condition.notify()
            changes = {(change, path) for change, path in raw_changes if includes_dependency(change, path)}
            if not changes:
                if not force_polling or not _changed_since_generation(context.dependencies):
                    pending_polling_fallback = False
                    continue
                if not pending_polling_fallback:
                    pending_polling_fallback = True
                    continue
            elif context.dependencies._saw_changes({path for _change, path in changes}):  # noqa: SLF001
                pending_polling_fallback = False
                continue
            pending_polling_fallback = False
            with condition:
                state.add_changes(changes)
                condition.notify()
    except (KeyboardInterrupt, Exception) as exc:  # noqa: BLE001
        with condition:
            state.error = exc
            condition.notify()
    finally:
        with condition:
            state.exhausted = True
            condition.notify()


def _wait_for_start(condition: threading.Condition, state: _WatcherState) -> bool:
    """Block until the watcher has started, failed or ended, and return whether it has not failed.

    A failure is left for ``_wait_for_changes`` to raise, the one place that surfaces what the watcher raised.
    """
    with condition:
        condition.wait_for(lambda: state.started or state.is_ready)
        return state.error is None


def _wait_for_changes(
    condition: threading.Condition, state: _WatcherState
) -> tuple[set[tuple[Any, str]], set[str]] | None:
    """Block for watched changes and their paths, raising a background watcher failure when present."""
    with condition:
        while not state.is_ready:
            condition.wait()
        if state.error is not None:
            raise state.error
        if not state.has_pending_changes:
            return None
        return state.take_changes()


def _misses_a_root(dependencies: WatchDependencies, watch_roots: tuple[Path, ...]) -> bool:
    """Return whether the watcher running on ``watch_roots`` misses a root of the current dependency graph.

    A polling watcher keeps rescanning a root that vanished, so only a new root restarts it; native events stop at a
    vanished root, so any change does.
    """
    current_roots = dependencies.watch_roots()
    if not _force_polling():
        return current_roots != watch_roots
    return any(not any(root.is_relative_to(running) for running in watch_roots) for root in current_roots)


def _watch_once(
    context: _WatchContext,
    watch_roots: tuple[Path, ...],
    *,
    catch_up: bool,
) -> bool:
    """Run one watcher on ``watch_roots`` and return whether to restart it on the current roots.

    Nothing runs before the watcher has started, so a change made from then on is reported: a restarted watcher catches
    up on what changed while no watcher ran, and the first one announces that it watches and regenerates once if a
    dependency changed after the last generation read it. watchfiles raises ``FileNotFoundError`` only while it creates
    the watcher, for a root that vanished after the dependency graph was published: the roots are computed again and
    the watcher restarts.
    """
    stop_event = threading.Event()
    condition = threading.Condition()
    state = _WatcherState(set())
    watcher = threading.Thread(
        target=_watch_changes,
        args=(context, watch_roots, stop_event, condition, state),
        name="datamodel-codegen-watch",
        daemon=True,
    )
    watcher.start()
    try:
        not_failed = _wait_for_start(condition, state)
        if not catch_up:
            print(f"Watching {context.watch_path} for changes... (Ctrl+C to stop)")
        if not_failed and (catch_up or _changed_since_generation(context.dependencies)):
            _regenerate_after_change(
                f"Detected changes while {'restarting' if catch_up else 'starting'} the watcher.", context.regenerate
            )
            if _misses_a_root(context.dependencies, watch_roots):
                return True

        while (pending := _wait_for_changes(condition, state)) is not None:
            changes, paths = pending
            if context.dependencies._saw_changes(paths):  # noqa: SLF001
                continue
            _regenerate_after_change(f"Detected changes: {changes}", context.regenerate)
            if _misses_a_root(context.dependencies, watch_roots):
                return True
    except FileNotFoundError:
        context.dependencies.refresh_watch_roots()
        return True
    finally:
        stop_event.set()
        watcher.join()
    return False


def watch_and_regenerate(
    config: Config,
    *,
    dependencies: WatchDependencies | None = None,
    regenerate: Callable[[], Exit],
    watch_path: Path | None = None,
    watch_delay: float | None = None,
) -> Exit:
    """Watch every local generation dependency and fully regenerate on changes."""
    from datamodel_code_generator.watch_dependencies import WatchDependencies  # noqa: PLC0415

    watchfiles = _get_watchfiles()

    watch_path = watch_path or (Path(config.input) if isinstance(config.input, (str, Path)) else None)
    if watch_path is None:
        print("Watch mode requires --input file path", file=sys.stderr)
        return Exit.ERROR

    if dependencies is None:
        dependencies = WatchDependencies()
        dependencies.configure(config, config_values={})
    if force_polling := _force_polling():
        dependencies.enable_polling_fingerprints()

    watch_context = _WatchContext(
        watchfiles,
        config,
        dependencies,
        regenerate,
        watch_path,
        watch_delay,
    )
    catch_up = False
    try:
        while (watch_roots := dependencies.watch_roots()) or (
            force_polling and (dependencies.files or dependencies.directories)
        ):
            restart = _watch_once(
                watch_context,
                watch_roots,
                catch_up=catch_up,
            )
            if not restart:
                return Exit.OK
            catch_up = True
    except KeyboardInterrupt:
        print("\nWatch mode stopped.")

    return Exit.OK
