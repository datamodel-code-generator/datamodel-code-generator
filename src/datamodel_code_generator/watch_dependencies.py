"""Collect lexical and resolved local resources used by one watch-mode generation."""

from __future__ import annotations

import os
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from importlib.util import source_from_cache
from pathlib import Path
from stat import S_ISDIR
from threading import RLock
from typing import TYPE_CHECKING, Any, Protocol

from datamodel_code_generator._config_fields import (
    WATCHED_DIRECTORY_FIELDS,
    WATCHED_FILE_FIELDS,
    WATCHED_OUTPUT_FIELDS,
    WATCHED_PATH_FIELDS,
    names_file,
)
from datamodel_code_generator._context_scope import context_values
from datamodel_code_generator._paths import (
    concrete,
    existing_ancestor,
    expand_user,
    lexical,
    names_directory,
    resolved,
    same_file,
    working_directory,
)
from datamodel_code_generator.util import _find_pyproject_toml as _nearest_pyproject_toml

if TYPE_CHECKING:
    from collections.abc import Collection, Generator, Iterable, Mapping


class _Weakrefable:
    """Provide a weak-reference slot for slotted state on every supported Python."""

    __slots__ = ("__weakref__",)


class _WatchConfig(Protocol):
    """Configuration attributes needed to stage watch dependencies."""

    input: str | Path | None
    output: Path | None
    emit_model_metadata: Path | None
    custom_file_header_path: Path | None
    custom_template_dir: Path | None
    http_local_ref_path: Path | None


@dataclass(slots=True)
class _CollectedGeneration(_Weakrefable):
    """Private graph additions that become visible only after a generation ends."""

    owner: WatchDependencies
    files: set[Path] = field(default_factory=set)
    symlink_events: set[Path] = field(default_factory=set)
    failed: bool = False
    polling_fingerprints: dict[Path, tuple[int, int, int]] | None = None


@dataclass(frozen=True, slots=True)
class _DependencySnapshot:
    """An immutable dependency graph safely shared with the watcher thread."""

    files: frozenset[Path]
    directories: frozenset[Path]
    event_paths: frozenset[Path]
    output: Path | None
    outputs: dict[Path, bool]
    recovery_paths: frozenset[Path]
    fingerprints: dict[Path, tuple[int, int, int]]
    watch_roots: tuple[Path, ...]


@dataclass(slots=True)
class _StaticDependencies:
    """One bounded static candidate awaiting generation publication."""

    files: set[Path] = field(default_factory=set)
    directories: set[Path] = field(default_factory=set)
    symlink_events: set[Path] = field(default_factory=set)
    outputs: dict[Path, bool] = field(default_factory=dict)


_current_collector: ContextVar[_CollectedGeneration | None] = ContextVar("watch_dependencies", default=None)
_MISSING_PATH_FINGERPRINT = (-1, -1, -1)


def _path_variants(path: Path) -> frozenset[Path]:
    """Keep lexical and resolved locations so symlink retargeting remains observable."""
    lexical_path = lexical(path)
    try:
        parent_resolved_path = concrete(lexical_path)
        resolved_path = resolved(lexical_path)
    except (OSError, ValueError):
        return frozenset({lexical_path})
    return frozenset({lexical_path, parent_resolved_path, resolved_path})


def _symlink_event_paths(path: Path) -> frozenset[Path]:
    """Return symlink ancestors and parents whose events can repoint a lexical path."""
    event_paths: set[Path] = set()
    current = lexical(path)
    while current != current.parent:
        try:
            if current.is_symlink():
                parent = current.parent
                if parent != parent.parent:
                    event_paths.update(_path_variants(current))
                    event_paths.update(_path_variants(parent))
        except OSError:
            break
        current = current.parent
    return frozenset(event_paths)


def _resolved_path(path: Path) -> Path:
    return resolved(lexical(path))


def _is_written_output(
    path: Path,
    path_variants: frozenset[Path],
    outputs: Mapping[Path, bool],
    files: frozenset[Path],
    recovery_paths: frozenset[Path],
) -> bool:
    """Return whether a path is one the run writes, so no change to it is the user's.

    That is an output, such as a lock the run updates, or a path in an output directory that is no dependency file. A
    recovery candidate, a file a failed generation read, never is: the next generation must notice its repair.
    """
    if path_variants & recovery_paths:
        return False
    try:
        location = resolved(path)
    except (OSError, ValueError):
        location = path
    return any(
        location == output or (is_directory and location.is_relative_to(output) and not path_variants & files)
        for output, is_directory in outputs.items()
    )


def _read_files(files: frozenset[Path], outputs: Mapping[Path, bool], recovery_paths: frozenset[Path]) -> set[Path]:
    """Return the dependency files whose fingerprints count: those the run does not write itself."""
    return {
        path for path in files if not _is_written_output(path, _path_variants(path), outputs, files, recovery_paths)
    }


def _path_fingerprint(path: Path) -> tuple[int, int, int]:
    try:
        status = path.stat()
    except OSError:
        return _MISSING_PATH_FINGERPRINT
    return status.st_ino, status.st_mtime_ns, status.st_size


def _is_directory(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _configured_path(config_values: Mapping[str, Any], field_name: str, fallback: str | Path | None) -> Path | None:
    value = config_values.get(field_name, fallback)
    if isinstance(value, (str, Path)):
        return Path(value) if names_file(field_name, value) else None
    return Path(fallback) if isinstance(fallback, str) else fallback


def _logical_working_directory() -> Path:
    physical = working_directory()
    logical = expand_user(Path(os.environ.get("PWD", physical)))
    try:
        return logical if same_file(logical, physical) else physical
    except OSError:
        return physical


def _nearest_existing_directory(path: Path) -> Path:
    return existing_ancestor(path)


def _holds_output(directory: Path, outputs: Iterable[Path]) -> bool:
    """Return whether writing an output can change a dependency directory's own fingerprint."""
    return any(
        output.is_relative_to(variant) or variant.is_relative_to(output)
        for variant in _path_variants(directory)
        for output in outputs
    )


def _watch_roots(
    files: frozenset[Path], directories: frozenset[Path], event_paths: frozenset[Path], *, polling: bool
) -> tuple[Path, ...]:
    """Return minimal existing roots covering every dependency and recovery event.

    A polling watcher rescans each root by its path, so its roots are the existing dependencies themselves: it keeps
    scanning a root that vanished, and the dependency fingerprints notice a missing one appearing. Native events stop at
    a vanished root, so they watch the parents, where creation, removal and recreation are reported.
    """
    if polling:
        roots = {resolved(path) for path in files | directories if path.exists()}
    else:
        roots = {_nearest_existing_directory(path.parent) for path in files}
        # Keep configured directory roots stable when the directory itself is
        # removed and recreated. Its parent still receives the relevant event.
        roots.update(_nearest_existing_directory(path.parent) for path in directories)
        roots.update(_nearest_existing_directory(path) for path in event_paths)
        roots = {path for path in roots if path.is_dir()}
    watch_roots: list[Path] = []
    for root in sorted(roots, key=lambda path: (len(path.parts), path.as_posix())):
        if not any(root.is_relative_to(ancestor) for ancestor in watch_roots):
            watch_roots.append(root)
    return tuple(watch_roots)


@dataclass(slots=True)
class WatchDependencies(_Weakrefable):
    """Path-only dependency state for one persistent watch session."""

    _static_files: set[Path] = field(default_factory=set)
    _static_directories: set[Path] = field(default_factory=set)
    _static_symlink_events: set[Path] = field(default_factory=set)
    _generation_files: set[Path] = field(default_factory=set)
    _generation_symlink_events: set[Path] = field(default_factory=set)
    _outputs: dict[Path, bool] = field(default_factory=dict)
    _verified_remote_locks: set[Path] = field(default_factory=set)
    _pending_static: _StaticDependencies | None = None
    _failed_static: _StaticDependencies | None = None
    _failed_generation_files: set[Path] = field(default_factory=set)
    _failed_generation_symlink_events: set[Path] = field(default_factory=set)
    _polling_fingerprints_enabled: bool = False
    _lock: RLock = field(default_factory=RLock)
    _snapshot: _DependencySnapshot = field(init=False)

    def __post_init__(self) -> None:
        """Publish the initial empty immutable graph."""
        self._snapshot = self._create_snapshot()

    def _create_snapshot(self) -> _DependencySnapshot:
        static_files = self._static_files.copy()
        static_directories = self._static_directories.copy()
        static_symlink_events = self._static_symlink_events.copy()
        candidate = self._pending_static or self._failed_static
        if candidate is not None:
            static_files |= candidate.files
            static_directories |= candidate.directories
            static_symlink_events |= candidate.symlink_events
        failed_generation_symlink_events = self._failed_generation_symlink_events
        files = frozenset(static_files | self._generation_files | self._failed_generation_files)
        directories = frozenset(static_directories)
        event_paths = frozenset(
            files | static_symlink_events | self._generation_symlink_events | failed_generation_symlink_events
        )
        watch_roots = _watch_roots(files, directories, event_paths, polling=self._polling_fingerprints_enabled)
        outputs = self._outputs.copy()
        if candidate is not None:
            outputs.update(candidate.outputs)
        recovery_paths = frozenset(
            (candidate.files if candidate is not None else set()) | self._failed_generation_files
        )
        collector = _current_collector.get()
        generation_fingerprints = (
            collector.polling_fingerprints if collector is not None and collector.owner is self else None
        ) or {}
        fingerprints = {
            path: generation_fingerprints[path] if path in generation_fingerprints else _path_fingerprint(path)
            for path in _read_files(files, outputs, recovery_paths) | directories
        }
        output = next(iter(self._outputs)) if len(self._outputs) == 1 else None
        return _DependencySnapshot(
            files,
            directories,
            event_paths,
            output,
            outputs,
            recovery_paths,
            fingerprints,
            watch_roots,
        )

    def _publish(self) -> None:
        self._snapshot = self._create_snapshot()

    def enable_polling_fingerprints(self) -> None:
        """Judge events and polls by the fingerprints every generation records, as a polling watcher needs."""
        with self._lock:
            if not self._polling_fingerprints_enabled:
                self._polling_fingerprints_enabled = True
                self.refresh_watch_roots()

    @staticmethod
    def _add_path(
        path: Path,
        paths: set[Path],
        symlink_events: set[Path],
        fingerprints: dict[Path, tuple[int, int, int]] | None = None,
    ) -> None:
        try:
            path_variants = _path_variants(path)
            paths.update(path_variants)
            symlink_events.update(_symlink_event_paths(path))
        except (OSError, ValueError):
            return
        if fingerprints is not None:
            for dependency in path_variants:
                if dependency not in fingerprints:
                    fingerprints[dependency] = _path_fingerprint(dependency)

    @staticmethod
    def _add_output(path: Path | None, outputs: dict[Path, bool], *, is_directory: bool | None = None) -> None:
        """Record an output root with an explicit directory classification when known."""
        if path is None:
            return
        try:
            resolved_path = _resolved_path(path)
        except (OSError, ValueError):
            return
        if is_directory is None:
            try:
                is_directory = S_ISDIR(resolved_path.stat().st_mode)
            except OSError:
                is_directory = names_directory(resolved_path)
        outputs[resolved_path] = is_directory

    def _add_config(
        self,
        candidate: _StaticDependencies,
        config_values: Mapping[str, Any],
        config: _WatchConfig | None = None,
        pyproject_path: Path | None = None,
    ) -> None:
        """Add one configuration to a staged static dependency graph.

        A validated `config` supplies the paths `config_values` lacks, the outputs and the project file; without one,
        only the raw values count, before validation can fail.
        """
        fallbacks = {} if config is None else {name: getattr(config, name) for name in WATCHED_PATH_FIELDS}

        def add(path: Path | None, paths: set[Path]) -> None:
            if path is not None:
                self._add_path(path, paths, candidate.symlink_events)

        def read(name: str) -> Path | None:
            return _configured_path(config_values, name, fallbacks.get(name))

        input_path = read("input")
        add(input_path, candidate.directories if input_path is not None and input_path.is_dir() else candidate.files)
        if config is not None:
            add(pyproject_path or _nearest_pyproject_toml(_logical_working_directory()), candidate.files)
        for name in WATCHED_FILE_FIELDS:
            add(read(name), candidate.files)
        for name in WATCHED_DIRECTORY_FIELDS:
            add(read(name), candidate.directories)
        for name, is_directory in WATCHED_OUTPUT_FIELDS:
            self._add_output(
                read(name) if config is None else getattr(config, name, None),
                candidate.outputs,
                is_directory=is_directory,
            )

    def _set_pending(self, candidate: _StaticDependencies) -> None:
        with self._lock:
            self._pending_static = candidate
            self._publish()

    def configure(
        self,
        config: _WatchConfig,
        *,
        config_values: Mapping[str, Any],
    ) -> None:
        """Stage a static graph without exposing a generation-sized membership gap."""
        candidate = _StaticDependencies()
        self._add_config(candidate, config_values, config)
        self._set_pending(candidate)

    def configure_many(self, configs: Iterable[tuple[_WatchConfig, Mapping[str, Any], Path]]) -> None:
        """Stage the union of all validated batch-job dependency graphs."""
        candidate = _StaticDependencies()
        for config, config_values, pyproject_path in configs:
            self._add_config(candidate, config_values, config, pyproject_path)
        self._set_pending(candidate)

    def begin_raw_attempt(self) -> None:
        """Discard an older unvalidated candidate before recording the latest replan."""
        self._set_pending(_StaticDependencies())

    def add_recovery_file(self, path: Path) -> None:
        """Add an unvalidated input to the latest candidate's recovery graph."""
        with self._lock:
            candidate = self._pending_static or _StaticDependencies()
            self._add_path(path, candidate.files, candidate.symlink_events)
            self._pending_static = candidate
            self._publish()

    def stage_raw_config(self, config_values: Mapping[str, Any]) -> None:
        """Stage lexical raw paths before typed config validation can fail."""
        candidate = _StaticDependencies()
        self._add_config(candidate, config_values)
        self._set_pending(candidate)

    def _fail(self, collected: _CollectedGeneration) -> None:
        """Keep the candidate and the files a failed generation observed for recovery."""
        with self._lock:
            self._failed_static = self._pending_static
            self._pending_static = None
            self._failed_generation_files = collected.files
            self._failed_generation_symlink_events = collected.symlink_events
            self._publish()

    @contextmanager
    def generation(self) -> Generator[_CollectedGeneration]:
        """Collect one generation privately, publishing a complete graph only at its end."""
        collected = _CollectedGeneration(self)
        # A completed generation must acknowledge the inputs it observed, not later edits.
        snapshot = self._snapshot
        observed = _read_files(snapshot.files, snapshot.outputs, snapshot.recovery_paths) | {
            directory for directory in snapshot.directories if not _holds_output(directory, snapshot.outputs)
        }
        collected.polling_fingerprints = {path: _path_fingerprint(path) for path in observed}
        with context_values({_current_collector: collected}):
            try:
                yield collected
            except BaseException:
                self._fail(collected)
                raise
            else:
                with self._lock:
                    if collected.failed:
                        self._fail(collected)
                        return
                    if self._pending_static is not None:
                        self._static_files = self._pending_static.files
                        self._static_directories = self._pending_static.directories
                        self._static_symlink_events = self._pending_static.symlink_events
                        self._outputs = self._pending_static.outputs
                        self._pending_static = None
                    self._generation_files = collected.files
                    self._generation_symlink_events = collected.symlink_events
                    self._failed_static = None
                    self._failed_generation_files.clear()
                    self._failed_generation_symlink_events.clear()
                    self._publish()

    def _apply_remote_lock_plans(self, plans: Iterable[Any]) -> tuple[tuple[Any, ...], set[Path]]:
        """Return effective lock plans and intent for the current generation attempt."""
        plans = tuple(plans)
        with self._lock:
            current_paths = {plan.canonical_path for plan in plans}
            candidate_intent = self._verified_remote_locks.intersection(current_paths)
        effective_plans: list[Any] = []
        for plan in plans:
            effective_plan = plan
            if plan.policy == "verify":
                candidate_intent.add(plan.canonical_path)
            elif plan.policy == "inactive" and plan.canonical_path in candidate_intent:
                effective_plan = plan._replace(policy="locked")
            effective_plans.append(effective_plan)
        return tuple(effective_plans), candidate_intent

    def _commit_remote_lock_intent(self, intent: set[Path]) -> None:
        """Persist implicit lock verification only after a successful attempt."""
        with self._lock:
            self._verified_remote_locks = intent.copy()

    def _merge_remote_lock_intent(self, intent: set[Path]) -> None:
        """Retain lock paths verified by a failed candidate for fail-closed recovery."""
        with self._lock:
            self._verified_remote_locks.update(intent)

    def add_file(self, path: Path | None) -> None:
        """Add one static local file dependency."""
        if path is None:
            return
        with self._lock:
            if self._pending_static is None:
                self._add_path(path, self._static_files, self._static_symlink_events)
            else:
                self._add_path(path, self._pending_static.files, self._pending_static.symlink_events)
            self._publish()

    def add_directory(self, path: Path | None) -> None:
        """Add one recursively watched local directory dependency."""
        if path is None:
            return
        with self._lock:
            self._add_path(path, self._static_directories, self._static_symlink_events)
            self._publish()

    def exclude_file(self, path: Path) -> None:
        """Exclude one exact generated file from watch events."""
        with self._lock:
            outputs = self._outputs if self._pending_static is None else self._pending_static.outputs
            self._add_output(path, outputs, is_directory=False)
            self._publish()

    def record_file(self, path: Path) -> None:
        """Add a generated dependency to the private collector or current snapshot."""
        if (collector := _current_collector.get()) is not None and collector.owner is self:
            self._add_path(path, collector.files, collector.symlink_events, collector.polling_fingerprints)
            return
        with self._lock:
            self._add_path(path, self._generation_files, self._generation_symlink_events)
            self._publish()

    @property
    def files(self) -> frozenset[Path]:
        """All exact file dependencies from one immutable snapshot."""
        return self._snapshot.files

    @property
    def directories(self) -> frozenset[Path]:
        """Recursively watched dependency directories from one snapshot."""
        return self._snapshot.directories

    @property
    def output(self) -> Path | None:
        """The sole committed output path retained for legacy callers."""
        return self._snapshot.output

    @property
    def outputs(self) -> frozenset[Path]:
        """Every output path excluded from watch events."""
        return frozenset(self._snapshot.outputs)

    def watch_roots(self) -> tuple[Path, ...]:
        """Return existing roots cached when the dependency graph was published."""
        return self._snapshot.watch_roots

    def refresh_watch_roots(self) -> None:
        """Recompute the cached roots after one vanished before a watcher could start on it."""
        with self._lock:
            snapshot = self._snapshot
            self._snapshot = replace(
                snapshot,
                watch_roots=_watch_roots(
                    snapshot.files,
                    snapshot.directories,
                    snapshot.event_paths,
                    polling=self._polling_fingerprints_enabled,
                ),
            )

    @staticmethod
    def _includes_snapshot(snapshot: _DependencySnapshot, path_variants: frozenset[Path]) -> bool:
        if path_variants & snapshot.event_paths:
            return True
        return any(
            path_variant.is_relative_to(directory)
            for path_variant in path_variants
            for directory in snapshot.directories
        )

    @staticmethod
    def _dependencies_changed(snapshot: _DependencySnapshot, path_variants: frozenset[Path] | None = None) -> bool:
        return any(
            _path_fingerprint(dependency) != fingerprint
            for dependency, fingerprint in snapshot.fingerprints.items()
            if path_variants is None or any(dependency.is_relative_to(path_variant) for path_variant in path_variants)
        )

    def _changed_since_generation(self) -> bool:
        """Return whether a dependency differs from what the last generation read."""
        return self._dependencies_changed(self._snapshot)

    def _saw_changes(self, paths: Collection[str]) -> bool:
        """Return whether every changed path is as the last generation found it when it started.

        The dependency fingerprints record that state. They decide a path that is a dependency, an existing directory,
        whose entries report their own changes, and one below a dependency that was missing then: when no fingerprint
        changed since, such a path is unchanged. Any other path, and any path without fingerprints, may have changed.
        """
        if not self._polling_fingerprints_enabled:
            return not paths
        snapshot = self._snapshot
        fingerprints = snapshot.fingerprints
        return not self._dependencies_changed(snapshot) and all(
            _is_directory(Path(path))
            or any(
                path_variant in fingerprints
                or any(fingerprints.get(parent) == _MISSING_PATH_FINGERPRINT for parent in path_variant.parents)
                for path_variant in _path_variants(Path(path))
            )
            for path in paths
        )

    def includes(self, path: Path) -> bool:
        """Return whether an event belongs to the immutable current dependency graph."""
        return self._includes_snapshot(self._snapshot, _path_variants(path))

    def accepts_event(self, path: Path, *, accept_directory_events: bool = False) -> bool:
        """Accept dependency events, and optional directory events, except on paths the run writes."""
        snapshot = self._snapshot
        path_variants = _path_variants(path)
        if _is_written_output(path, path_variants, snapshot.outputs, snapshot.files, snapshot.recovery_paths):
            return False
        includes_dependency = self._includes_snapshot(snapshot, path_variants)
        if includes_dependency or not accept_directory_events:
            return includes_dependency
        if not _is_directory(path):
            return False
        has_dependency_below = any(
            dependency.is_relative_to(path_variant)
            for path_variant in path_variants
            for dependency in snapshot.event_paths
        )
        if not has_dependency_below:
            return False
        has_output_below = any(
            output.is_relative_to(path_variant) for path_variant in path_variants for output in snapshot.outputs
        )
        return not has_output_below or (
            self._polling_fingerprints_enabled and self._dependencies_changed(snapshot, path_variants)
        )


def collector_is_active() -> bool:
    """Return whether watch dependency collection is active without importing watch mode."""
    return _current_collector.get() is not None


def collector_identity() -> object | None:
    """Return the identity of the active generation collector."""
    return _current_collector.get()


def record_local_dependency(path: Path) -> None:
    """Record a local file when dependency collection is active."""
    if (collector := _current_collector.get()) is not None:
        collector.owner.record_file(path)


def record_module_dependency(module: object) -> Path | None:
    """Record an imported module's source file when generation collection is active."""
    module_file = getattr(module, "__file__", None)
    if module_file is None:
        return None
    module_path = Path(module_file)
    if module_path.suffix == ".pyc":
        with suppress(ValueError):
            module_path = Path(source_from_cache(str(module_path)))
    record_local_dependency(module_path)
    return module_path
