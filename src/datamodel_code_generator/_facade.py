"""``generate()``, the public entry point: a server or client target, or the models of one generation run.

It hands a selected target to ``_target_selection.py``, whose targets run the models through
``_generation.py``, so it lives apart from that core. ``generate_with_metadata()`` returns the models of one run with
their model metadata. The package root re-exports both under its historical module.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import (
    TYPE_CHECKING,
    Any,
    Unpack,
)

from datamodel_code_generator._generation import (
    _generate_in_memory_with_metadata,
    _generate_with_atomic_remote_update,
    _models_by_source_ref,
    _prepare_generate_facade_config,
    _run_generation,
    _uses_legacy_process_state,
)
from datamodel_code_generator._paths import working_directory
from datamodel_code_generator._process_state import PROCESS_STATE_LOCK

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path
    from urllib.parse import ParseResult

    from datamodel_code_generator._shared_types import GeneratedModules, GenerationInput
    from datamodel_code_generator._types.generate_config_dict import GenerateConfigDict
    from datamodel_code_generator.config import (
        GenerateConfig,
    )
    from datamodel_code_generator.model_metadata import GeneratedModelMetadata, ModelMetadata


def _facade_config(config: GenerateConfig | None, options: GenerateConfigDict) -> GenerateConfig:
    """Return the config of a facade call given either ``config`` or the options, refusing both."""
    if config is not None and options:
        msg = "Cannot specify both 'config' and keyword arguments. Use one or the other."
        raise ValueError(msg)
    if config is not None:
        return config
    from datamodel_code_generator.config import GenerateConfig, _rebuild_generate_config  # noqa: PLC0415

    _rebuild_generate_config()
    return GenerateConfig.model_validate(options)


def generate(
    input_: Path | str | ParseResult | Mapping[str, Any] | list[Any],
    *,
    config: GenerateConfig | None = None,
    **options: Unpack[GenerateConfigDict],
) -> str | GeneratedModules | None:
    """Generate Python data models from schema definitions or structured data.

    This is the main entry point for code generation. Supports OpenAPI, AsyncAPI,
    JSON Schema, GraphQL, XML Schema, Protocol Buffers, Avro, and raw data formats
    (JSON, YAML, Dict, CSV) as input.

    HTTP(S) URL inputs and references select their backend lazily on first use. The default ``HTTPBackend.AUTO``
    policy selects stable `httpx` when its client module is installed and selects experimental `httpx2` only when
    that module is absent. Explicit choices and paired dependency errors do not fall back. File URL reference
    joining uses a dependency-free local fast path.

    ``generate_server`` or ``generate_client`` also generates a server or client package with the models (experimental),
    configured by the ``server_*`` or ``client_*`` options; they take the values of their command-line options, with
    JSON options as mappings. Without the selector those options have no effect.

    Args:
        input_: The input source (Path file input, string content, URL, dict,
            list of file paths, or MCP tools list when input_file_type is
            InputFileType.MCPTools).
        config: A GenerateConfig object with all options. Cannot be used together with **options.
        **options: Individual options matching GenerateConfig fields. Cannot be used together with config.

    Returns:
        - When output is a Path: None (writes to file system)
        - When output is None and single module: str (generated code)
        - When output is None and multiple modules: GeneratedModules (dict mapping
          module path tuples to generated code strings)
        - When output is None and a server or client is generated: GeneratedModules with every model and package
          file, each under the path its import path implies

    Raises:
        ValueError: If both config and **options are provided.
    """
    config = _facade_config(config, options)
    if config.generate_server is not None or config.generate_client is not None:
        from datamodel_code_generator._target_selection import generate_selected_target  # noqa: PLC0415

        return generate_selected_target(input_, config)
    config = _prepare_generate_facade_config(config)

    from datamodel_code_generator._lock_plan import owns_lock_update  # noqa: PLC0415

    atomic_remote_update = owns_lock_update(config) and (
        config.output is not None or config.emit_model_metadata is not None
    )
    if config.output is not None and _uses_legacy_process_state(config):
        with PROCESS_STATE_LOCK:
            return (_generate_with_atomic_remote_update if atomic_remote_update else _run_generation)(
                input_, config, working_directory(), use_output_cwd=atomic_remote_update or config.output is not None
            )
    with PROCESS_STATE_LOCK:
        caller_cwd = working_directory()
    return (_generate_with_atomic_remote_update if atomic_remote_update else _run_generation)(
        input_, config, caller_cwd, use_output_cwd=False
    )


@dataclass(frozen=True, eq=False, slots=True, kw_only=True)
class GeneratedCode:
    """The code generate() returns without an output, with the model metadata of the same run.

    Experimental, like generate_with_metadata(): its attributes may change.
    """

    code: str | GeneratedModules | None
    """What generate() returns for the same input and options without ``output``: the module text, the modules of
    split output by path, or None for an OpenAPI document whose ``api`` scope has no models."""
    metadata: ModelMetadata
    """The model metadata that ``emit_model_metadata`` writes to a file, as a fresh payload (``version`` and
    ``models``)."""
    root_model: GeneratedModelMetadata | None
    """The metadata entry of the model generated for the document itself (location ``#``), or None. Its
    ``class_name`` names a module attribute that is a class or a type alias."""
    models_by_source_ref: Mapping[str, GeneratedModelMetadata]
    """A read-only map from a schema location (the ``source_ref`` of a metadata entry) to the entry of the model
    generated from it; the values are the entries of ``metadata["models"]`` themselves, not copies."""


def generate_with_metadata(
    input_: GenerationInput,
    *,
    config: GenerateConfig | None = None,
    **options: Unpack[GenerateConfigDict],
) -> GeneratedCode:
    """Generate Python data models like generate() without an output, and return them with their model metadata.

    Experimental: its parameters and the GeneratedCode attributes may change.

    The code is what generate() returns for the same input and options, so it can be checked and stored before it is
    run. The metadata is what ``emit_model_metadata`` writes; the root model and the model of each schema location
    follow the rule of generate_dynamic_module(), and a root written as a type alias is reported too.

    Args:
        input_: The input source, as generate() takes it.
        config: A GenerateConfig object with all options. Cannot be used together with **options.
        **options: Individual options matching GenerateConfig fields. Cannot be used together with config.

    Returns:
        The code, the model metadata, the root model and the model of each schema location.

    Raises:
        ValueError: If both config and **options are provided, or the config sets ``output``,
            ``emit_model_metadata``, ``generate_server`` or ``generate_client``.
    """
    config = _facade_config(config, options)
    if config.output is not None:
        msg = (
            "generate_with_metadata() writes no files and does not take 'output'; "
            "call generate(output=..., emit_model_metadata=...) to write the models and their metadata."
        )
        raise ValueError(msg)
    if config.emit_model_metadata is not None:
        msg = (
            "generate_with_metadata() returns the model metadata and does not take 'emit_model_metadata'; "
            'write dump_model_metadata(result.metadata) + "\\n" (datamodel_code_generator.model_metadata) '
            "to get the file it writes."
        )
        raise ValueError(msg)
    if config.generate_server is not None or config.generate_client is not None:
        msg = (
            "generate_with_metadata() generates models only and does not take 'generate_server' or "
            "'generate_client'; call generate() to generate a server or client package."
        )
        raise ValueError(msg)
    code, metadata, identities = _generate_in_memory_with_metadata(input_, config)
    metadata = metadata if metadata is not None else {"version": 1, "models": []}
    models_by_source_ref = _models_by_source_ref(metadata, identities)
    return GeneratedCode(
        code=code,
        metadata=metadata,
        root_model=models_by_source_ref.get("#"),
        models_by_source_ref=MappingProxyType(models_by_source_ref),
    )


_ROOT_MODULE = "datamodel_code_generator"
generate.__module__ = _ROOT_MODULE
generate_with_metadata.__module__ = _ROOT_MODULE
GeneratedCode.__module__ = _ROOT_MODULE
