"""The generation core: one model generation run from its input to its output, and what it reads first.

It reads the input (type inference, directory and raw inputs), prepares the parser and its options, parses with
the reparse attempts, writes or returns the modules with their headers, and keeps the remote lock and model
metadata of the run. ``generate()`` (``_facade.py``), the server and client targets (``_api_generation.py``),
dynamic generation and the recommender run it; the package root re-exports its public names under their
historical module.
"""

from __future__ import annotations

import contextlib
import gc
import importlib
import io
import json
import os
import stat
import sys
import threading
from collections import defaultdict
from collections.abc import Generator, Iterable, Mapping
from dataclasses import fields, replace
from functools import lru_cache as _lru_cache
from functools import partial as _partial
from itertools import starmap
from pathlib import Path
from typing import (
    IO,
    TYPE_CHECKING,
    Any,
    Final,
    NamedTuple,
    TypeAlias,
    TypeVar,
    assert_never,
    cast,
)
from urllib.parse import ParseResult

from datamodel_code_generator._generation_timestamp import current_timestamp
from datamodel_code_generator._message_text import require_extra
from datamodel_code_generator._paths import (
    MODULAR_OUTPUT_FILE_ERROR,
    absolute_form,
    concrete,
    creation_root,
    existing_ancestor,
    expand_user,
    iter_input_files,
    layout_refusal,
    lexical,
    names_directory,
    output_layout,
    overlaps,
    resolved,
    same_file,
    working_directory,
)
from datamodel_code_generator._process_state import PROCESS_STATE_LOCK
from datamodel_code_generator._shared_types import (
    DefaultPutDict,
    Error,
    GeneratedModules,
    InvalidFileFormatError,
    LiteralType,
    _CollapseRootModelsRecursionError,
)
from datamodel_code_generator._source import DecodedInput as _DecodedInput
from datamodel_code_generator._source import (
    DirectoryInputFilter,
    _has_protobuf_declaration,
    _is_json_text,
    _is_protobuf_text,
    _is_xml_text,
    _load_json,
    _load_json_document,
    is_asyncapi,
    is_openapi,
    is_swagger_2,
    load_text_data,
    load_yaml,
)
from datamodel_code_generator._source import decoding_from as _decoding_from
from datamodel_code_generator._source import input_text as _input_text
from datamodel_code_generator._url_redaction import redact_url
from datamodel_code_generator._warning_control import held, quiet, warn_as_public
from datamodel_code_generator.enums import (
    AsyncAPIVersion,
    CustomFileHeaderMode,
    DataclassArguments,
    DataModelType,
    InputFileType,
    JsonSchemaVersion,
    OpenAPIScope,
    OpenAPIVersion,
    OpenEnums,
    ProtobufVersion,
    SchemaValidatorType,
    TargetPydanticVersion,
    XMLSchemaVersion,
)

if TYPE_CHECKING:
    import tempfile
    from contextlib import AbstractContextManager
    from enum import Enum

    from datamodel_code_generator._generation_contract import GenerationCaptureSession, TargetParserFactory
    from datamodel_code_generator._paths import OutputLayout
    from datamodel_code_generator._publication import PublicationAnchor
    from datamodel_code_generator._python_type_annotation import PythonTypeExpr
    from datamodel_code_generator._shared_types import GenerationInput as _GenerationInput
    from datamodel_code_generator._shared_types import ParserSource as _ParserSource
    from datamodel_code_generator._types import ParserConfigDict
    from datamodel_code_generator._user_keys import ModelNameKeys, ModelNameRecord
    from datamodel_code_generator.config import (
        GenerateConfig,
        ParserConfig,
    )
    from datamodel_code_generator.model import DataModelSet
    from datamodel_code_generator.model_metadata import GeneratedModelMetadata, ModelMetadata
    from datamodel_code_generator.parser.base import ParserRunContext, Result
    from datamodel_code_generator.remote_lock import RemoteReferenceLock


if TYPE_CHECKING:
    _ParserResults: TypeAlias = str | dict[tuple[str, ...], Result]
    _PythonTypeExpressions: TypeAlias = Mapping[str, PythonTypeExpr]

    class _SharedParserConfigDict(ParserConfigDict, closed=True):
        """Parser options every input type accepts, closed so they extend each closed parser config."""

    _PreparedParser: TypeAlias = tuple[
        DataModelSet,
        _ParserSource | Mapping[str, Any],
        bool,
        _SharedParserConfigDict,
        _PythonTypeExpressions | None,
    ]
    _ReparseCaches: TypeAlias = tuple[DefaultPutDict[str, str], Any | None, Path]
    _Attempt: TypeAlias = tuple[Any, _ParserResults]
    _ParsedGeneration: TypeAlias = tuple[_ParserResults, ModelMetadata | None, tuple[str, ...], str]
    _CodeAndMetadata: TypeAlias = tuple[str | GeneratedModules | None, ModelMetadata | None, tuple[str, ...]]


ParserConfigT = TypeVar("ParserConfigT", bound="ParserConfig")


# Measured on 2026-09-02: threshold0=100_000 made warm runs 4% to 11% faster
# without increasing tracemalloc peaks. Higher thresholds or gc.disable() raised peaks by 17%.
_GC_YOUNG_THRESHOLD: int = 100_000
_gc_tuning_lock = threading.Lock()
_gc_tuning_depth: list[int] = [0]
"""A one-slot holder that keeps the process-wide scope count mutable without allocating state per call."""
_gc_saved_threshold: tuple[int, int, int]


@contextlib.contextmanager
def _tuned_gc() -> Generator[None]:
    """Raise the young-generation GC threshold while one generation run is in progress.

    Process-global by nature: only the outermost concurrent caller changes and restores the
    threshold, nested or parallel calls are counted, and a host that disabled GC is left alone, as is a runtime
    such as PyPy whose gc module has no threshold API.
    """
    global _gc_saved_threshold  # noqa: PLW0603

    with _gc_tuning_lock:
        match _gc_tuning_depth[0]:
            case 0 if gc.isenabled() and hasattr(gc, "get_threshold"):
                _gc_saved_threshold = gc.get_threshold()
                gc.set_threshold(_GC_YOUNG_THRESHOLD, *_gc_saved_threshold[1:])
                _gc_tuning_depth[0] = 1
            case 0:
                # Negative depth records scopes entered while GC is disabled or its threshold is not tunable.
                _gc_tuning_depth[0] = -1
            case depth:
                _gc_tuning_depth[0] = depth + (1 if depth > 0 else -1)
    try:
        yield
    finally:
        with _gc_tuning_lock:
            match _gc_tuning_depth[0]:
                case 1:
                    _gc_tuning_depth[0] = 0
                    gc.set_threshold(*_gc_saved_threshold)
                case depth:
                    _gc_tuning_depth[0] = depth - (1 if depth > 0 else -1)


def get_version() -> str:
    """Return the version embedded by the build backend."""
    from datamodel_code_generator._version import __version__  # noqa: PLC0415

    return __version__


@contextlib.contextmanager
def chdir(path: Path | None) -> Generator[None]:
    """Change working directory and return to previous on exit; a missing directory is its nearest existing parent."""
    if path is None:
        yield
        return
    with PROCESS_STATE_LOCK:
        prev_cwd = working_directory()
        try:
            os.chdir(existing_ancestor(path if path.is_dir() else path.parent))
            yield
        finally:
            os.chdir(prev_cwd)


def _absolute_generation_path(path: Path | None, base_path: Path) -> Path | None:
    """Resolve a relative generation path against an explicit base."""
    if path is None or path.is_absolute():
        return path
    return base_path / path


def _absolute_config_paths(config: GenerateConfig, fields: tuple[str, ...], base_path: Path) -> GenerateConfig:
    """Return the config with its relative path ``fields`` made absolute against ``base_path``, or itself unchanged."""
    if updates := {
        field: absolute_path
        for field in fields
        if (absolute_path := _absolute_generation_path(getattr(config, field), base_path)) is not getattr(config, field)
    }:
        return config.model_copy(update=updates)
    return config


def _path_list_base_path(input_paths: list[Path], caller_cwd: Path) -> Path:
    """Choose a list-input base without changing caller-relative module paths."""
    if all(path.is_relative_to(caller_cwd) for path in input_paths):
        return caller_cwd
    return Path(os.path.commonpath(path.parent for path in input_paths))


def _settings_path_from(base_path: Path, settings_path: Path | None) -> Path:
    """Resolve formatter settings from one explicit context root."""
    if settings_path is None:
        return base_path
    if settings_path.is_absolute():
        return settings_path
    return base_path / settings_path


def _output_context_path(output: Path | None, caller_cwd: Path) -> Path:
    """Return the directory observed by legacy output-context consumers."""
    if output is None:
        return caller_cwd
    return (output if output.is_dir() else output.parent).resolve()


def _uses_legacy_process_state(config: GenerateConfig) -> bool:
    """Return whether generation may observe the process working directory."""
    return bool(
        config.custom_template_dir or getattr(config, "custom_class_name_generator", None) or config.custom_formatters
    )


JSON_SCHEMA_URLS: tuple[str, ...] = (
    "http://json-schema.org/",
    "https://json-schema.org/",
)


def is_schema(data: dict) -> bool:
    """Check if the data dict is a JSON Schema."""
    schema = data.get("$schema")
    if isinstance(schema, str) and any(schema.startswith(u) for u in JSON_SCHEMA_URLS):
        return True
    if isinstance(data.get("type"), str):
        return True
    from datamodel_code_generator._json_schema import COMBINATOR_POSITIONS  # noqa: PLC0415

    if any(isinstance(data.get(o), list) for o in COMBINATOR_POSITIONS):
        return True
    return isinstance(data.get("properties"), dict)


class _InputTypeRow(NamedTuple):
    """What generation does with one input type (`_INPUT_TYPES`)."""

    parser: str
    """The parser class, as ``module.Class`` of ``datamodel_code_generator.parser``."""
    schema_version: tuple[str, type[Enum], str] | str = ("jsonschema_version", JsonSchemaVersion, "JSON Schema")
    """The parser keyword of ``--schema-version`` with its enum and the label of its error, or why it is refused."""
    datetime_class: str | None = "AwareDatetime"
    """The ``DatetimeClassType`` value without ``--output-datetime-class``; None leaves it unset."""
    dict_refusal: str | None = None
    """Why ``generate()`` refuses a mapping input of the type; None accepts it."""
    genson: bool = False
    """Raw data whose JSON Schema Genson infers."""
    graphql: bool = False
    """GraphQL SDL: the GraphQL models, with their scalar and union types, and raw text."""
    api_parser: str | None = None
    """The parser class of the ``api`` OpenAPI scope."""
    skips_root_model: bool = False
    """Every run skips root models, after the shared options."""


def _text_only_dict_refusal(name: str) -> str:
    return (
        f"Dict input is not supported for {name}. Use InputFileType.Dict to generate schema from dict data, "
        f"or provide text/file input for {name} format."
    )


_JSON_SCHEMA_ROW = _InputTypeRow("jsonschema.JsonSchemaParser")
_INPUT_TYPES: Final[dict[InputFileType, _InputTypeRow]] = {
    InputFileType.Auto: _JSON_SCHEMA_ROW._replace(
        dict_refusal=(
            "input_file_type=Auto is not supported for dict input. "
            "Please specify input_file_type explicitly (e.g., InputFileType.JsonSchema)."
        )
    ),
    InputFileType.OpenAPI: _InputTypeRow(
        "openapi.OpenAPIParser",
        ("openapi_version", OpenAPIVersion, "OpenAPI"),
        api_parser="openapi_scope.ApiOpenAPIParser",
    ),
    InputFileType.AsyncAPI: _InputTypeRow("asyncapi.AsyncAPIParser", ("asyncapi_version", AsyncAPIVersion, "AsyncAPI")),
    InputFileType.JsonSchema: _JSON_SCHEMA_ROW,
    InputFileType.MCPTools: _JSON_SCHEMA_ROW,
    InputFileType.XMLSchema: _InputTypeRow(
        "xmlschema.XMLSchemaParser",
        ("xmlschema_version", XMLSchemaVersion, "XML Schema"),
        datetime_class=None,
        dict_refusal="Dict input is not supported for xmlschema. Provide XSD text, file path, or URL input.",
    ),
    InputFileType.Protobuf: _InputTypeRow(
        "protobuf.ProtobufParser",
        ("protobuf_version", ProtobufVersion, "Protobuf"),
        dict_refusal="Dict input is not supported for protobuf. Provide .proto text, file path, or URL input.",
        skips_root_model=True,
    ),
    InputFileType.Avro: _InputTypeRow(
        "avro.AvroParser",
        "--schema-version is not supported for avro because Avro schemas do not carry a version marker",
    ),
    InputFileType.Json: _JSON_SCHEMA_ROW._replace(dict_refusal=_text_only_dict_refusal("json"), genson=True),
    InputFileType.Yaml: _JSON_SCHEMA_ROW._replace(dict_refusal=_text_only_dict_refusal("yaml"), genson=True),
    InputFileType.Dict: _JSON_SCHEMA_ROW._replace(genson=True),
    InputFileType.CSV: _JSON_SCHEMA_ROW._replace(dict_refusal=_text_only_dict_refusal("csv"), genson=True),
    InputFileType.GraphQL: _InputTypeRow(
        "graphql.GraphQLParser",
        "--schema-version is not supported for graphql",
        datetime_class="datetime",
        dict_refusal="Dict input is not supported for GraphQL. GraphQL requires text input (SDL format).",
        graphql=True,
    ),
}

RAW_DATA_TYPES: list[InputFileType] = [kind for kind, row in _INPUT_TYPES.items() if row.genson or row.graphql]


def _written_paths(
    output: Path | None, model_metadata: Path | None, lockfile: Path | None
) -> tuple[tuple[str, Path | None], ...]:
    """Return each path a generation writes with the label its refusals name it by, in the order they are checked."""
    return (("Output", output), ("Model metadata", model_metadata), ("Remote lock", lockfile))


def _validate_generation_path_conflicts(  # noqa: PLR0912
    input_: _GenerationInput,
    output: Path | None,
    model_metadata: Path | None,
    lockfile: Path | None = None,
) -> None:
    if output is None and model_metadata is None and lockfile is None:
        return

    targets = [
        (label, path, lexical(path), resolved(path))
        for label, path in _written_paths(output, model_metadata, lockfile)
        if path is not None
    ]

    for target_index, (label, _, absolute_path, resolved_path) in enumerate(targets):
        for other_label, _, other_absolute_path, resolved_other_path in targets[target_index + 1 :]:
            if (
                absolute_path == other_absolute_path
                or resolved_path == resolved_other_path
                or same_file(absolute_path, other_absolute_path)
            ):
                if (label, other_label) == ("Output", "Model metadata"):
                    msg = f"Output and model metadata paths must be different: {absolute_path}"
                else:
                    msg = f"{label} and {other_label} paths must be different: {absolute_path}"
                raise Error(msg)
            if "Remote lock" not in {label, other_label}:
                continue
            if overlaps(absolute_path, other_absolute_path) or overlaps(resolved_path, resolved_other_path):
                msg = f"{label} and {other_label} paths must not overlap: {absolute_path}"
                raise Error(msg)

    match input_:
        case Path() as input_path:
            input_paths = (input_path,)
        case [Path(), *_] as input_paths:
            pass
        case _:
            return

    for input_path in input_paths:
        absolute_input = lexical(input_path)
        resolved_input = resolved(input_path)
        input_is_directory = absolute_input.is_dir() or resolved_input.is_dir()
        for label, _, target, resolved_target in targets:
            if input_is_directory:
                if label == "Remote lock" and (
                    target.is_relative_to(absolute_input) or resolved_target.is_relative_to(resolved_input)
                ):
                    msg = f"{label} path must not be inside an input directory: {target}"
                    raise Error(msg)
                continue
            if (target == absolute_input and input_path.exists()) or same_file(target, input_path):
                msg = f"{label} path must not overwrite an input path: {target}"
                raise Error(msg)


def _refuse_uncreatable_paths(
    output: Path | None, model_metadata: Path | None, lockfile: Path | None, caller_cwd: Path
) -> None:
    """Refuse a path a generation writes whose missing parents cannot be created, naming the path that stops them.

    Their deepest existing ancestor is a regular file, or a root that does not exist (a missing drive).
    """
    for label, path in _written_paths(output, model_metadata, lockfile):
        if path is None:
            continue
        try:
            creation_root(lexical(path, caller_cwd).parent)
        except OSError as exc:
            msg = f"{label} path cannot be created: {exc.strerror}: {exc.filename}"
            raise Error(msg) from exc


def _refuse_written_path_conflicts(
    input_: _GenerationInput,
    output: Path | None,
    model_metadata: Path | None,
    lockfile: Path | None,
    caller_cwd: Path,
) -> None:
    """Refuse the paths a generation writes that conflict with each other or the input, then one that cannot be made.

    The command line checks only the conflicts (``_validate_generation_path_conflicts``) before the generation does.
    """
    _validate_generation_path_conflicts(input_, output, model_metadata, lockfile)
    _refuse_uncreatable_paths(output, model_metadata, lockfile, caller_cwd)


_COMMENT_ONLY_HEADER_FAST_PATH_LIMIT = 4096


def get_first_file(path: Path, encoding: str = "utf-8") -> Path:
    """Find and return the first file in a path: the path itself unless it is a directory, else its first file.

    A directory is read shallowest files first, each depth in file-name order (files of one name in path order), so a
    single top-level file comes first; its hidden files are read as text in ``encoding`` (``is_hidden_binary``).
    A path that does not exist raises ``FileNotFoundError("File not found: <path>")``, a directory without a file
    ``FileNotFoundError("No file found in: <path>")``.
    """
    if path.is_dir():
        if (first := next(iter_input_files(path, encoding=encoding, order="shallow"), None)) is not None:
            return first
        msg = f"No file found in: {path}"
    elif path.exists():
        return path
    else:
        msg = f"File not found: {path}"
    raise FileNotFoundError(msg)


def _read_once_input(input_: _GenerationInput, input_file_type: InputFileType) -> tuple[Path, bytes] | None:
    """Return a path input with its bytes when it can be read only once: neither a directory nor a regular file.

    A pipe or a device yields its bytes to the first read only, so generation reads it before anything else and every
    later read of the input takes these bytes. CSV input is read once, up to its first row, by its reader alone.
    """
    if not isinstance(input_, Path) or input_file_type == InputFileType.CSV:
        return None
    try:
        mode = input_.stat().st_mode
    except OSError:
        return None
    if stat.S_ISDIR(mode) or stat.S_ISREG(mode):
        return None
    return input_, input_.read_bytes()


def _is_comment_only_source(source: str) -> bool:
    """Return whether every physical line is blank or a comment.

    Split only at CR/LF: ``splitlines()`` adds Unicode boundaries the tokenizer does not treat as line breaks.
    """
    from datamodel_code_generator._python_syntax import normalize_newlines  # noqa: PLC0415

    return all(
        not (content := line.lstrip(" \t\f")) or content.startswith("#")
        for line in normalize_newlines(source).split("\n")
    )


def _find_future_import_insertion_point(header: str) -> int:  # noqa: PLR0911, PLR0912, PLR0915
    """Find the future-import position without crossing into target-version syntax.

    ``generate_tokens`` uses the running Python tokenizer; it is not a parser for
    the requested target Python version. Scan only the leading header boundary
    and never consume later statements, which may use newer target-only syntax.

    The bounded fast path recognizes only physical blank and comment lines. It
    must stay target-syntax agnostic; all statement-shaped input belongs to the
    conservative tokenizer path below.

    Python 3.11 tokenizes a backslash-continued blank line as NEWLINE with no statement before it; the scan skips it.
    """
    header_size = len(header)
    if header_size <= _COMMENT_ONLY_HEADER_FAST_PATH_LIMIT:
        first_content = 0
        while first_content < header_size and header[first_content] in " \t\f\r\n":
            first_content += 1
        if first_content == header_size:
            return header_size
        # Keep the speculative scan bounded: a comment-prefixed code header
        # must not pay an unbounded second pass before runtime tokenization.
        if header[first_content] == "#" and _is_comment_only_source(header):
            return header_size

    import tokenize  # noqa: PLC0415

    line_end_positions = [0]

    def line_end_pos(line_num: int) -> int:
        return line_end_positions[line_num]

    def is_docstring_token(token: tokenize.TokenInfo) -> bool:
        quote_index = min((index for quote in "\"'" if (index := token.string.find(quote)) >= 0), default=0)
        return token.string[:quote_index].lower() in {"", "r", "u"}

    statement_start_line: int | None = None
    statement_end_line = 0
    parenthesis_depth = 0
    has_docstring = False
    trailing_semicolon_end: tuple[int, int] | None = None
    with io.StringIO(header, newline="") as source:

        def readline() -> str:
            line = source.readline()
            if not line:
                return ""
            line_end_positions.append(line_end_positions[-1] + len(line))
            if line.endswith("\r\n"):
                return f"{line[:-2]}\n"
            if line.endswith("\r"):
                return f"{line[:-1]}\n"
            return line

        try:
            for token in tokenize.generate_tokens(readline):  # pragma: no branch
                match token.type:
                    case tokenize.COMMENT | tokenize.NL:
                        continue
                    case _ if trailing_semicolon_end and token.type not in {tokenize.NEWLINE, tokenize.ENDMARKER}:
                        semicolon_line, semicolon_column = trailing_semicolon_end
                        if token.start[0] == semicolon_line:
                            return line_end_pos(semicolon_line - 1) + semicolon_column
                        return 0
                    case tokenize.STRING:
                        statement_start_line = statement_start_line or token.start[0]
                        if not is_docstring_token(token):
                            return line_end_pos(statement_start_line - 1)
                        has_docstring = True
                        statement_end_line = token.end[0]
                    case tokenize.OP if token.string == "(":
                        statement_start_line = statement_start_line or token.start[0]
                        if has_docstring:
                            return line_end_pos(statement_start_line - 1)
                        parenthesis_depth += 1
                    case tokenize.OP if token.string == ")" and parenthesis_depth:
                        parenthesis_depth -= 1
                        statement_end_line = token.end[0]
                    case tokenize.OP if token.string == ";" and has_docstring and not parenthesis_depth:
                        trailing_semicolon_end = token.end
                        statement_end_line = token.end[0]
                    case tokenize.NEWLINE | tokenize.ENDMARKER:
                        if statement_start_line is None:
                            if token.type == tokenize.ENDMARKER:
                                return len(header)
                            continue
                        if has_docstring and not parenthesis_depth:
                            statement_end_line = max(statement_end_line, token.start[0])
                            # This is the header boundary. Do not request another token:
                            # later statements may use syntax only the target runtime accepts.
                            break
                        return line_end_pos(statement_start_line - 1)
                    case _:
                        statement_start_line = statement_start_line or token.start[0]
                        return line_end_pos(statement_start_line - 1)
        except (SyntaxError, tokenize.TokenError):
            return 0

    pos = line_end_pos(statement_end_line)
    while pos < len(header):
        cr_index = header.find("\r", pos)
        lf_index = header.find("\n", pos)
        if cr_index < 0:
            line_break = lf_index
        elif lf_index < 0:
            line_break = cr_index
        else:
            line_break = min(cr_index, lf_index)
        content_end = len(header) if line_break < 0 else line_break
        if header[pos:content_end].strip():
            break
        if line_break < 0:
            return len(header)
        pos = line_break + (2 if header.startswith("\r\n", line_break) else 1)
    return pos


def _format_file_header(
    header_prefix: str,
    header_suffix: str | None,
    filename: str | None,
) -> str:
    """Format a per-file header, skipping all work for replace mode."""
    if header_suffix is None:
        return header_prefix
    from datamodel_code_generator._python_syntax import comment_line_text  # noqa: PLC0415

    safe_filename = comment_line_text(redact_url(filename)) if filename else ""
    return f"{header_prefix}{safe_filename}{header_suffix}"


def _build_file_header_parts(custom_file_header: str | None, config: GenerateConfig) -> tuple[str, str | None]:
    """Build shared file-header parts, using a None suffix for replace mode.

    The header's line breaks end as the file's other lines do: a CR or CRLF in it is written as the file's newline.
    """
    if custom_file_header:
        from datamodel_code_generator._python_syntax import normalize_newlines  # noqa: PLC0415

        custom_file_header = normalize_newlines(custom_file_header)
    match config.custom_file_header_mode:
        case CustomFileHeaderMode.Replace if custom_file_header:
            return custom_file_header, None

    generated_marker = "@generated" if config.enable_generated_header_marker else "generated"
    header_prefix = f"""\
# {generated_marker} by datamodel-codegen:
#   filename:  """
    header_suffix = ""
    if not config.disable_timestamp:
        timestamp = config._generation_timestamp or current_timestamp()  # noqa: SLF001
        header_suffix += f"\n#   timestamp: {timestamp}"
    if config.enable_version_header:
        header_suffix += f"\n#   version:   {get_version()}"
    if config.enable_command_header and config.command_line:
        from datamodel_code_generator._python_syntax import comment_line_text  # noqa: PLC0415

        header_suffix += f"\n#   command:   {comment_line_text(config.command_line)}"
    if custom_file_header:
        custom_header = custom_file_header.rstrip("\n")
        header_prefix = f"{custom_header}\n#\n{header_prefix}"
    return header_prefix, header_suffix


def _extract_leading_future_imports(body: str, future_imports: str, header: str) -> tuple[str, str]:
    """Extract generated future imports after leading comments or a module docstring.

    A body docstring stays the module docstring under a comment-only header, so nothing is extracted then.
    """
    future_start = 0
    while (
        not body.startswith("from __future__ import ", future_start)
        and (line_end := body.find("\n", future_start)) >= 0
    ):
        if (leading_line := body[future_start:line_end].lstrip()) and not leading_line.startswith("#"):
            if (insertion_point := _find_future_import_insertion_point(body)) > future_start and (
                _is_comment_only_source(header)
            ):
                return body, ""
            future_start = insertion_point
            break
        future_start = line_end + 1
    if not body.startswith("from __future__ import ", future_start):
        return body, future_imports

    future_end = future_start
    while body.startswith("from __future__ import ", future_end):
        future_end = body.find("\n", future_end) + 1 or len(body)
    if not future_imports:
        future_imports = body[future_start:future_end].rstrip()
    body_without_future = (f"{body[:future_start]}{body[future_end:]}" if future_start else body[future_end:]).lstrip(
        "\n"
    )
    return body_without_future, future_imports


def _build_module_content(
    body: str,
    header: str,
    *,
    has_custom_file_header: bool,
    future_imports: str = "",
) -> str:
    """Build module content by combining header and body.

    Handles future imports extraction and placement when custom_file_header is provided.
    """
    if not body:
        return header
    if not has_custom_file_header:
        return f"{header}\n\n{body.rstrip()}"

    # Custom formatters may add comments or a module docstring before the import.
    body_without_future, extracted_future = _extract_leading_future_imports(body, future_imports, header)

    if not extracted_future:
        return f"{header}\n\n{body.rstrip()}"

    return f"{_build_header_with_future_imports(header, extracted_future)}\n\n{body_without_future.rstrip()}"


def _build_header_with_future_imports(header: str, future_imports: str) -> str:
    """Insert future imports at the same boundary when rendering or recognizing output."""
    insertion_point = _find_future_import_insertion_point(header)
    header_before = header[:insertion_point].rstrip()
    header_after = header[insertion_point:].strip()
    if header_after:
        prefix = f"{header_before}\n" if header_before else ""
        return prefix + future_imports + "\n\n" + header_after
    prefix = f"{header_before}\n\n" if header_before else ""
    return prefix + future_imports


@_lru_cache(maxsize=1)
def _get_internal_parser_config_model() -> type[Any]:
    """Return the historical permissive parser config for private callers."""
    from pydantic import BaseModel, ConfigDict  # noqa: PLC0415

    class _InternalParserConfig(BaseModel):
        model_config = ConfigDict(extra="allow", arbitrary_types_allowed=True)

    return _InternalParserConfig


_INTERNAL_PARSER_CONFIG_DEFAULTS: dict[str, Any] = {
    "allow_responses_without_content": False,
    "apply_default_values_for_required_fields": False,
    "base_path": None,
    "custom_class_name_generator": None,
    "default_field_extras": None,
    "default_value_overrides": None,
    "defer_formatting": False,
    "dump_resolve_reference_action": None,
    "force_optional_for_required_fields": False,
    "known_third_party": None,
    "remote_text_cache": None,
    "repair_invalid_dotted_stdout": False,
    "forced_invalid_dotted_stdout_repair_modules": (),
    "target_date_class": None,
    "target_datetime_class": None,
}


def _generate_config_values(generate_config: GenerateConfig) -> dict[str, Any]:
    values = vars(generate_config).copy()
    if not (fields := getattr(type(generate_config), "model_fields", None)):
        return values

    values.update({
        field_name: getattr(generate_config, field_name) for field_name in fields if field_name not in values
    })
    if (remote_lock := generate_config.remote_lock) is not None:
        values["remote_lock"] = remote_lock
    return values


def _warn_if_input_string_points_to_existing_path(
    input_: _GenerationInput,
) -> None:
    match input_:
        case str() as input_text if input_text and "\n" not in input_text and "\r" not in input_text:
            pass
        case _:
            return
    try:
        path = expand_user(Path(input_text))
        path_exists = path.exists()
    except (OSError, RuntimeError, ValueError):
        return
    if not path_exists:
        return

    with contextlib.suppress(Warning):
        warn_as_public(
            "`input_` strings are treated as schema text. "
            "The value also resolves to an existing path; pass a `Path` object to read it as a file.",
            UserWarning,
            stacklevel=3,
        )


@contextlib.contextmanager
def _warn_on_input_string_path_failure(
    input_: _GenerationInput,
) -> Generator[None]:
    try:
        yield
    except Exception:
        _warn_if_input_string_points_to_existing_path(input_)
        raise


def _create_parser_config(
    generate_config: GenerateConfig,
    additional_options: ParserConfigDict,
    decoded_input: _DecodedInput | None = None,
) -> Any:
    """Create the lightweight config for already-validated generation options."""
    return _create_typed_parser_config(
        generate_config, _get_internal_parser_config_model(), additional_options, decoded_input
    )


def _configure_parser_config_context(
    parser_config: ParserConfigT,
    values: Mapping[str, Any],
    generate_config: GenerateConfig,
    decoded_input: _DecodedInput | None = None,
) -> ParserConfigT:
    """Attach neutral source and retry policies without importing typed config models."""
    from datamodel_code_generator._parser_context import ParserSourceContext  # noqa: PLC0415

    parser_config._source_context = ParserSourceContext.of(  # noqa: SLF001
        values,
        generate_config.remote_lock,
        generate_config._directory_input_filter,  # noqa: SLF001
        decoded_input,
    )
    if type(parser_config) is _get_internal_parser_config_model():
        return parser_config
    parser_config._repair_invalid_dotted_stdout = values.get("repair_invalid_dotted_stdout", False)  # noqa: SLF001
    parser_config._forced_invalid_dotted_stdout_repair_modules = values.get(  # noqa: SLF001
        "forced_invalid_dotted_stdout_repair_modules", ()
    )
    return parser_config


def _create_typed_parser_config(
    generate_config: GenerateConfig,
    parser_config_type: type[ParserConfigT],
    additional_options: ParserConfigDict,
    decoded_input: _DecodedInput | None = None,
) -> ParserConfigT:
    """Create a parser config from GenerateConfig with additional options.

    ``generate_config`` is already validated by the CLI or public generate()
    entrypoint. Public Parser(..., **options) still validates separately.

    Only fields declared by the selected parser config are copied.  Generation
    and CLI-only options remain owned by ``GenerateConfig`` instead of leaking
    into an ``extra=allow`` parser bag.
    """
    values: dict[str, Any] = {**_INTERNAL_PARSER_CONFIG_DEFAULTS, **_generate_config_values(generate_config)}
    values.update(dict(additional_options))
    # ``extra="forbid"`` makes model_construct ignore non-parser generation
    # fields without allocating a second filtered dictionary.
    parser_config = parser_config_type.model_construct(**values)
    return _configure_parser_config_context(parser_config, values, generate_config, decoded_input)


def _resolve_schema_version(input_file_type: InputFileType, schema_version: str | None) -> dict[str, Enum | None]:
    """Return the parser keyword of the type's ``--schema-version`` with the version, None where it is not given.

    A type without the keyword takes none, and refuses a version that is given.
    """
    given = schema_version is not None and schema_version not in {"", "auto"}
    if isinstance(version := _INPUT_TYPES[input_file_type].schema_version, str):
        if given:
            raise Error(version)
        return {}
    keyword, enum_type, label = version
    if not given:
        return {keyword: None}
    try:
        return {keyword: enum_type(schema_version)}
    except ValueError:
        valid = [v.value for v in enum_type]
        msg = f"Invalid {label} version: {schema_version}. Valid values: {valid}"
        raise Error(msg) from None


def _require_genson() -> None:
    """Require Genson, which infers a schema from raw data, then announce that it becomes optional."""
    from datamodel_code_generator.deprecations import warn_undeclared_extra  # noqa: PLC0415

    require_extra("genson", "generate from JSON, YAML, CSV or dict data")
    warn_undeclared_extra("dependency.genson-optional", "genson")


def _normalize_raw_input(  # noqa: PLR0912
    input_: _GenerationInput,
    input_text: str | None,
    input_file_type: InputFileType,
    config: GenerateConfig,
    read_once_data: bytes | None,
) -> str | None:
    if not _INPUT_TYPES[input_file_type].genson:
        return input_text

    _require_genson()
    try:
        if isinstance(input_, Path) and input_.is_dir():
            msg = f"Input must be a file for {input_file_type}"
            raise Error(msg)  # noqa: TRY301
        obj: Any
        if input_file_type == InputFileType.CSV:
            import csv  # noqa: PLC0415

            def get_header_and_first_line(csv_file: IO[str]) -> dict[str, Any]:
                csv_reader = csv.DictReader(csv_file)
                if csv_reader.fieldnames is None:
                    msg = "CSV file has no header row"
                    raise ValueError(msg)  # noqa: TRY301
                try:
                    first_row = next(csv_reader)
                except StopIteration:
                    msg = "CSV file has no data rows"
                    raise ValueError(msg) from None
                return {key: value for key, value in first_row.items() if key is not None}

            if isinstance(input_, Path) and read_once_data is None:
                with input_.open(encoding=config.encoding) as f:
                    obj = get_header_and_first_line(f)
            else:
                import io  # noqa: PLC0415

                text = _input_text(input_, config.encoding, read_once_data) if isinstance(input_, Path) else input_text
                obj = get_header_and_first_line(io.StringIO(text))
        elif input_file_type == InputFileType.Dict and isinstance(input_, Mapping):
            obj = input_
        elif input_file_type in {InputFileType.Yaml, InputFileType.Json, InputFileType.Dict}:
            text = _input_text(input_, config.encoding, read_once_data) if isinstance(input_, Path) else input_text
            assert text is not None
            if input_file_type == InputFileType.Yaml:
                obj = load_yaml(text)
            elif input_file_type == InputFileType.Json:
                obj = _load_json(text)
            else:
                import ast  # noqa: PLC0415

                obj = ast.literal_eval(text)
        else:  # pragma: no cover - not proven unreachable
            msg = f"Unsupported input file type: {input_file_type}"
            raise Error(msg)  # noqa: TRY301

        from genson import SchemaBuilder  # noqa: PLC0415

        builder = SchemaBuilder()
        builder.add_object(obj)
        return json.dumps(builder.to_schema())
    except Error:
        raise
    except Exception as exc:
        raise InvalidFileFormatError(exc, input_file_type) from exc


def _convert_mcp_tools(
    input_: _GenerationInput,
    input_text: str | None,
    config: GenerateConfig,
    remote_text_cache: DefaultPutDict[str, str],
    read_once_data: bytes | None,
) -> tuple[Mapping[str, Any] | None, InputFileType, bool]:

    from datamodel_code_generator.parser.mcp import convert_mcp_tools_to_jsonschema  # noqa: PLC0415

    def load_mcp_tools_data() -> Any:
        match input_:
            case Mapping() | list():
                return input_
            case Path():
                return load_text_data(_input_text(input_, config.encoding, read_once_data), mapping=False)
        assert input_text is not None
        return load_text_data(input_text, mapping=False)

    try:
        mcp_tools_jsonschema = convert_mcp_tools_to_jsonschema(load_mcp_tools_data())
    except Error:
        raise
    except Exception as exc:
        raise InvalidFileFormatError(exc, InputFileType.MCPTools) from exc

    if isinstance(input_, ParseResult) and (input_url := input_.geturl()):
        remote_text_cache[input_url] = json.dumps(mcp_tools_jsonschema)
        source_override = None
    else:
        source_override = mcp_tools_jsonschema
    return source_override, InputFileType.JsonSchema, True


def _validate_mapping_input(
    input_: _GenerationInput,
    input_file_type: InputFileType,
) -> None:
    """Reject mapping inputs for formats that require text or a file."""
    if isinstance(input_, Mapping) and (refusal := _INPUT_TYPES[input_file_type].dict_refusal) is not None:
        raise Error(refusal)


def _uses_pydantic_v2_schema_validator(config: GenerateConfig) -> bool:
    if (schema_validator_type := config.schema_validator_type) is None:
        return False

    match schema_validator_type:
        case SchemaValidatorType.PydanticV2:
            if config.output_model_type == DataModelType.PydanticV2BaseModel:
                return True
            msg = "schema_validator_type='pydantic-v2' is only supported for pydantic_v2.BaseModel"
            raise Error(msg)
    assert_never(schema_validator_type)


def _prepare_parser_common_options(
    prepared: _RunInput, *, remote_text_cache: DefaultPutDict[str, str]
) -> _PreparedParser:
    """Prepare the parser inputs of a run once, for each parser of it: a mapping source as given, no template data.

    Each parser copies a mapping source and takes its own template data (``_build_generation_parser``); nothing here
    reads what a parse again changes (the run context, ``model_name_map``, the stdout repair).
    """
    from datamodel_code_generator._option_rules import check_option_relations  # noqa: PLC0415

    config, input_, input_file_type = prepared.config, prepared.input_, prepared.input_file_type
    check_option_relations("parser-options", config, input_)
    default_field_extras = None if config.union_mode is None else {"union_mode": config.union_mode}

    generate_schema_validators = _uses_pydantic_v2_schema_validator(config)

    from datamodel_code_generator.model import get_data_model_types  # noqa: PLC0415

    data_model_types = get_data_model_types(
        config.output_model_type,
        config.target_python_version,
        use_type_alias=config.use_type_alias,
        use_type_alias_type=config.use_type_alias_type,
        use_root_model_type_alias=config.use_root_model_type_alias,
        include_graphql_models=_INPUT_TYPES[input_file_type].graphql,
        target_pydantic_version=config.target_pydantic_version,
    )

    python_type_expressions: _PythonTypeExpressions | None = None
    source: _ParserSource | Mapping[str, Any]
    if prepared.source_override is not None:
        source = prepared.source_override
    elif isinstance(input_, Mapping) and input_file_type not in RAW_DATA_TYPES:
        from datamodel_code_generator.input_model_result import LoadedInputModelSchema  # noqa: PLC0415

        if isinstance(input_, LoadedInputModelSchema):
            source = input_.schema
            python_type_expressions = input_.legacy_python_type_expressions
        else:
            source = input_
    else:
        source = prepared.text or input_
        assert not isinstance(source, Mapping)

    defer_formatting = config.output is not None and names_directory(config.output)

    target_datetime_class = config.output_datetime_class
    if target_datetime_class is None and (default := _INPUT_TYPES[input_file_type].datetime_class) is not None:
        from datamodel_code_generator._format_types import DatetimeClassType  # noqa: PLC0415

        target_datetime_class = DatetimeClassType(default)

    additional_options: _SharedParserConfigDict = {
        "data_model_type": data_model_types.data_model,
        "data_model_root_type": data_model_types.root_model,
        "data_model_field_type": data_model_types.field_model,
        "data_type_manager_type": data_model_types.data_type_manager,
        "dump_resolve_reference_action": data_model_types.dump_resolve_reference_action,
        "generate_schema_validators": generate_schema_validators,
        "base_path": input_.parent if isinstance(input_, Path) and input_.exists() and not input_.is_dir() else None,
        "remote_text_cache": remote_text_cache,
        "known_third_party": data_model_types.known_third_party,
        "default_field_extras": default_field_extras,
        "target_datetime_class": target_datetime_class,
        "target_date_class": config.output_date_class,
        "dataclass_arguments": prepared.dataclass_arguments,
        "defer_formatting": defer_formatting,
        "enum_field_as_literal": (
            config.enum_field_as_literal
            if config.enum_field_as_literal is not None
            else (LiteralType.All if config.output_model_type == DataModelType.TypingTypedDict else None)
        ),
        "set_default_enum_member": (
            True if config.output_model_type == DataModelType.DataclassesDataclass else config.set_default_enum_member
        ),
        "skip_root_model": prepared.skip_root_model,
    }
    return data_model_types, source, defer_formatting, additional_options, python_type_expressions


def _build_parser(
    input_file_type: InputFileType,
    source: Any,
    config: GenerateConfig,
    additional_options: _SharedParserConfigDict,
    data_model_types: DataModelSet,
    *,
    schema_version: Mapping[str, Enum | None],
    python_type_expressions: _PythonTypeExpressions | None = None,
    parser_factory: TargetParserFactory | None = None,
    decoded_input: _DecodedInput | None = None,
) -> Any:
    """Build the parser of an input type from its row of `_INPUT_TYPES`, or the target's parser for its input.

    The options of a type come before the shared ones, except those of a type that skips root models, which come after
    them. The parser reads the input as decoded (``decoded_input``) instead of decoding its text again.
    """
    row = _INPUT_TYPES[input_file_type]
    graphql = (
        {"data_model_scalar_type": data_model_types.scalar_model, "data_model_union_type": data_model_types.union_model}
        if row.graphql
        else {}
    )
    options = (
        {**additional_options, **schema_version, "skip_root_model": True}
        if row.skips_root_model
        else {**schema_version, **graphql, **additional_options}
    )
    parser_config = _create_parser_config(config, cast("ParserConfigDict", options), decoded_input)
    if parser_factory is not None:
        return parser_factory(source=source, config=parser_config)
    name = (
        row.api_parser
        if row.api_parser is not None and OpenAPIScope.Api in (config.openapi_scopes or ())
        else row.parser
    )
    module, _, class_name = name.rpartition(".")

    parser_class = getattr(importlib.import_module(f"datamodel_code_generator.parser.{module}"), class_name)
    if python_type_expressions is not None and row.parser == _JSON_SCHEMA_ROW.parser:
        return parser_class._from_python_type_expressions(  # noqa: SLF001
            source=source,
            python_type_expressions=python_type_expressions,
            config=parser_config,
        )
    return parser_class(source=source, config=parser_config)


def _module_texts(
    results: _ParserResults,
    input_filename: str | None,
    header_prefix: str,
    header_suffix: str | None,
    *,
    has_custom_file_header: bool,
) -> GeneratedModules:
    """Render each generated module with its header by module path, a single module under ``()``."""
    modules = (
        {(): (results, "", input_filename)}
        if isinstance(results, str)
        else {
            name: (
                result.body,
                result.future_imports,
                str(result.source.as_posix() if result.source else input_filename),
            )
            for name, result in sorted(results.items())
        }
    )
    return {
        name: _build_module_content(
            body,
            _format_file_header(header_prefix, header_suffix, filename),
            has_custom_file_header=has_custom_file_header,
            future_imports=future_imports,
        )
        for name, (body, future_imports, filename) in modules.items()
    }


_MODEL_METADATA_OUTPUT_DIRECTORY_ERROR = "Model metadata output requires a file path, not a directory"


def _refuse_output_layout(layout: OutputLayout | None, destination: Path, *, compares: bool = False) -> None:
    """Raise the refusal of an output of ``layout`` that cannot replace what ``destination`` holds, if not comparing."""
    if refusal := layout_refusal(layout, destination, compares=compares):
        raise Error(refusal)


def _ensure_file_output_path(path: Path, error_message: str) -> None:
    """Reject an existing directory where a generated file is required."""
    if not path.is_dir():
        return
    raise Error(error_message)


def _ensure_output_text_encodable(text: str, encoding: str) -> None:
    """Raise a clean error when output text cannot be encoded, before any destination is opened.

    An unknown encoding and a codec that is not a text encoding cannot encode even empty text.
    """
    try:
        text.encode(encoding)
    except (UnicodeError, LookupError) as exc:
        from datamodel_code_generator.python_literal import stable_repr  # noqa: PLC0415

        msg = f"Unable to encode output using encoding {stable_repr(encoding)}: {exc}"
        raise Error(msg) from exc


def _write_results_to_output(
    results: _ParserResults,
    output: Path,
    config: GenerateConfig,
    *,
    input_filename: str | None,
    header_prefix: str,
    header_suffix: str | None,
    has_custom_file_header: bool,
) -> list[Path]:
    """Write one file or a sorted collection of generated modules to disk, and return the files written."""
    if isinstance(results, str):
        _refuse_output_layout("module", output)
    elif not names_directory(output):
        raise Error(MODULAR_OUTPUT_FILE_ERROR)
    if config._logical_output is None and (isinstance(results, str) or output.is_dir()):  # noqa: SLF001
        from datamodel_code_generator._shadowed_modules import warn_shadowed_modules  # noqa: PLC0415

        warn_shadowed_modules([output] if isinstance(results, str) else starmap(output.joinpath, sorted(results)))

    module_texts = _module_texts(
        results, input_filename, header_prefix, header_suffix, has_custom_file_header=has_custom_file_header
    )
    for module_text in module_texts.values():
        _ensure_output_text_encodable(module_text, config.encoding)
    paths: list[Path] = []
    for name, module_text in module_texts.items():
        paths.append(path := output.joinpath(*name))
        if not path.parent.exists():
            path.parent.mkdir(parents=True)
        with path.open("wt", encoding=config.encoding) as file:
            file.write(module_text)
            file.write("\n")
    return paths


def _format_deferred_output(
    output: Path,
    config: GenerateConfig,
    data_model_types: DataModelSet,
    settings_path: Path,
    files: Iterable[Path],
) -> None:
    """Apply deferred Ruff formatting only when a Ruff formatter is configured, to the files written in the encoding.

    The paths are absolute where the working directory changes around the call (``_emit_results``).
    """
    if not config.formatters:
        return

    from datamodel_code_generator._format_types import RUFF_FORMATTERS  # noqa: PLC0415
    from datamodel_code_generator.format import CodeFormatter, _model_formatter_arguments  # noqa: PLC0415

    if not RUFF_FORMATTERS.intersection(config.formatters):
        return

    code_formatter = CodeFormatter(
        settings_path=settings_path,
        known_third_party=data_model_types.known_third_party,
        defer_formatting=True,
        **_model_formatter_arguments(
            config,
            custom_formatters=config.custom_formatters,
            backend=data_model_types.data_model,
            is_multi_module_output=True,
        ),
    )
    code_formatter.format_directory(output, files)


def _default_input_filename(input_: _GenerationInput) -> str:
    """Return the file name a header shows for an input that names none, such as a dict given directly."""
    match input_:
        case str():
            return "<stdin>"
        case ParseResult():
            return input_.geturl()
        case Path():
            return input_.name
        case _:
            pass
    return getattr(input_, "name", "<dict>")


def _read_custom_file_header(
    custom_file_header: str | None, custom_file_header_path: Path | None, encoding: str
) -> str | None:
    """Return the custom file header text, reading `custom_file_header_path` when no text is given."""
    if custom_file_header is not None or custom_file_header_path is None:
        return custom_file_header
    try:
        return custom_file_header_path.read_text(encoding=encoding)
    except (OSError, UnicodeDecodeError) as e:
        msg = f"Unable to read custom file header {custom_file_header_path}: {e}"
        raise Error(msg) from e


def _emit_results(
    results: _ParserResults,
    input_: _GenerationInput,
    config: GenerateConfig,
    *,
    defer_formatting: bool,
    data_model_types: DataModelSet,
    settings_path: Path,
    allow_empty_api: bool = False,
    models_not_found_hint: str = "",
    formatter_cwd: Path | None = None,
) -> str | GeneratedModules | None:
    input_filename = config.input_filename or _default_input_filename(input_)
    if not results:
        if allow_empty_api:
            return None
        msg = f"Models not found in the input data{models_not_found_hint}"
        raise Error(msg)

    custom_file_header = _read_custom_file_header(
        config.custom_file_header, config.custom_file_header_path, config.encoding
    )
    has_custom_file_header = bool(custom_file_header)
    header_prefix, header_suffix = _build_file_header_parts(custom_file_header, config)

    output = config.output
    if output is None:
        texts = _module_texts(
            results, input_filename, header_prefix, header_suffix, has_custom_file_header=has_custom_file_header
        )
        return texts[()] if isinstance(results, str) else texts

    try:
        written = _write_results_to_output(
            results,
            output,
            config,
            input_filename=input_filename,
            header_prefix=header_prefix,
            header_suffix=header_suffix,
            has_custom_file_header=has_custom_file_header,
        )
    except OSError as e:
        if isinstance(results, str) or (refusal := layout_refusal("package", output)) is None:
            raise
        raise Error(refusal) from e
    if defer_formatting:
        absolute_output, absolute_files = absolute_form(output), [absolute_form(file) for file in written]
        with chdir(formatter_cwd):
            _format_deferred_output(absolute_output, config, data_model_types, settings_path, absolute_files)

    return None


def _model_metadata_text(metadata: ModelMetadata | None, encoding: str) -> str:
    """Return the text of the model metadata file, refusing an encoding that cannot write it."""
    from datamodel_code_generator.model_metadata import dump_model_metadata  # noqa: PLC0415

    _ensure_output_text_encodable(text := f"{dump_model_metadata(metadata)}\n", encoding)
    return text


def _write_model_metadata(metadata_path: Path, text: str, encoding: str) -> None:
    _ensure_file_output_path(metadata_path, _MODEL_METADATA_OUTPUT_DIRECTORY_ERROR)
    metadata_path.parent.mkdir(parents=True, exist_ok=True)
    metadata_path.write_text(text, encoding=encoding)


def _prepare_generate_facade_config(config: GenerateConfig) -> GenerateConfig:
    """Return the config `generate()` runs with: the `generate()` row of `_resolve_run_options`, in its order."""
    from datamodel_code_generator._option_stages import _resolve_run_options  # noqa: PLC0415

    _warn_facade_dependencies(config)
    config = _resolve_run_options(config, ("preset", "sentinel", "implied-model"))
    _check_facade_outputs(config)
    return config


def _warn_facade_dependencies(config: GenerateConfig) -> None:
    """Warn of a template directory, which needs Jinja2."""
    from datamodel_code_generator.deprecations import warn_deprecated  # ruff: ignore[import-outside-top-level]

    if config.custom_template_dir:
        warn_deprecated("dependency.jinja2-optional")


def _check_facade_outputs(config: GenerateConfig) -> None:
    """Refuse a metadata path that is a directory, then an unknown output encoding, before any input is read with it."""
    if (metadata_path := config.emit_model_metadata) is not None:
        _ensure_file_output_path(metadata_path, _MODEL_METADATA_OUTPUT_DIRECTORY_ERROR)
    _ensure_output_text_encodable("", config.encoding)


def _prepare_atomic_generation_remote_lock(
    input_: _GenerationInput, config: GenerateConfig, caller_cwd: Path
) -> tuple[GenerateConfig, Path, RemoteReferenceLock]:
    """Prepare the existing atomic update policy without resolving the original config."""
    from datamodel_code_generator._lock_plan import remote_lock_plan  # noqa: PLC0415
    from datamodel_code_generator.remote_lock import RemoteReferenceLock  # noqa: PLC0415

    config = _absolute_config_paths(config, ("output", "emit_model_metadata"), caller_cwd)
    canonical_lockfile = remote_lock_plan(config, config._pyproject_path, caller_cwd).canonical_path  # noqa: SLF001
    _refuse_written_path_conflicts(input_, config.output, config.emit_model_metadata, canonical_lockfile, caller_cwd)
    remote_lock = RemoteReferenceLock.open(canonical_lockfile, update=True, locked=False)
    return config, canonical_lockfile, remote_lock


def _generate_with_atomic_remote_update(
    input_: _GenerationInput,
    config: GenerateConfig,
    caller_cwd: Path,
    *,
    use_output_cwd: bool,
) -> str | GeneratedModules | None:
    """Generate into private staging and publish output, metadata, and update lock together."""
    from datamodel_code_generator._publication import (  # noqa: PLC0415
        StagingDirectory,
        artifact_roots,
        publish_staged_files,
        release_all,
        stage_outputs,
    )
    from datamodel_code_generator.remote_lock import _open_lock_staging, _staged_lock  # noqa: PLC0415

    config, canonical_lockfile, remote_lock = _prepare_atomic_generation_remote_lock(input_, config, caller_cwd)
    contexts: list[tempfile.TemporaryDirectory[str]] = []
    anchors: list[PublicationAnchor] = []
    lock_anchor: PublicationAnchor | None = None
    lock_staging: StagingDirectory | None = None
    try:
        output, metadata = config.output, config.emit_model_metadata
        staging = stage_outputs(output, metadata, artifact_roots(output, metadata), contexts, anchors)
        lock_anchor, lock_staging = _open_lock_staging(canonical_lockfile.parent)
        staged_config = config.model_copy(update=staging.updates)
        staged_config._logical_output = output  # noqa: SLF001
        staged_config._logical_model_metadata = metadata  # noqa: SLF001
        staged_config.resolve_remote_lock(remote_lock)
        generated = _run_generation(input_, staged_config, caller_cwd, use_output_cwd=use_output_cwd)
        if (artifact := staging.output) is not None:
            _refuse_output_layout(output_layout(artifact.staged), artifact.target)
        publish_staged_files([
            *staging.files(),
            _staged_lock(remote_lock, lock_staging, lock_anchor),
        ])
        remote_lock.mark_committed()
    except BaseException:
        with contextlib.suppress(OSError):
            remote_lock.discard_stage()
        raise
    else:
        return generated
    finally:
        release_all((lock_staging, lock_anchor, *anchors, *contexts))


def _prepare_generation_config(config: GenerateConfig, caller_cwd: Path) -> tuple[GenerateConfig, Path, Path]:
    """Resolve configuration paths before any process-relative generation work."""
    from datamodel_code_generator._config_fields import CALLER_RELATIVE_PATH_FIELDS  # noqa: PLC0415
    from datamodel_code_generator._option_rules import (  # noqa: PLC0415
        _validate_alias_generator,
        _validate_output_datetime_class,
    )
    from datamodel_code_generator._template_data import lift_template_data_imports  # noqa: PLC0415

    config = _absolute_config_paths(lift_template_data_imports(config), CALLER_RELATIVE_PATH_FIELDS, caller_cwd)
    logical_output = _absolute_generation_path(config._logical_output, caller_cwd)  # noqa: SLF001
    output_context_path = _output_context_path(logical_output or config.output, caller_cwd)
    if (http_local_ref_path := _absolute_generation_path(config.http_local_ref_path, output_context_path)) is not (
        config.http_local_ref_path
    ):
        config = config.model_copy(update={"http_local_ref_path": http_local_ref_path})

    _validate_output_datetime_class(config.output_model_type, config.output_datetime_class)
    _validate_alias_generator(config.output_model_type, config.alias_generator)
    emit_settings_path = _settings_path_from(caller_cwd, config.settings_path)
    return config, output_context_path, emit_settings_path


def _prepare_generation_extra_template_data(config: GenerateConfig) -> defaultdict[str, dict[str, Any]] | None:
    """Preserve facade dictionary defaults; the parser owns the nested copy."""
    data = config.extra_template_data
    if isinstance(data, defaultdict) and data.default_factory is not dict:
        return defaultdict(dict, data)
    return data


def _build_generation_parser(
    run: _GenerationRun, run_context: ParserRunContext, caches: _ReparseCaches | None = None
) -> Any:
    """Build one fresh parser of a run, with the settings of its parse: the first one, or one that parses again.

    Every parser takes its own copy of a mapping source and fresh template data (the parser copies the template data it
    is given and never writes it); a parse again takes the ``caches`` it is given (those of the parser before it,
    ``_reparse_caches``; the read-again of YAML 1.1-only numbers without its documents), the first parser those of
    the run and the input as decoded.
    """
    options = run.parser_options.copy()
    options["extra_template_data"] = _prepare_generation_extra_template_data(run.config)
    reference_cache = None
    if caches is not None:
        options["remote_text_cache"], reference_cache, options["base_path"] = caches
    build_parser = _build_parser
    if run.parser_factory is not None:
        build_parser = _partial(_build_parser, parser_factory=run.parser_factory)
    with _warn_on_input_string_path_failure(run.input_):
        parser = build_parser(
            run.input_file_type,
            dict(source) if isinstance(source := run.source, Mapping) else source,
            run.config,
            options,
            run.data_model_types,
            schema_version=run.schema_version,
            python_type_expressions=run.python_type_expressions,
            decoded_input=run.decoded_input if caches is None else None,
        )
    if reference_cache is not None and hasattr(parser, "remote_object_cache"):
        parser.remote_object_cache = reference_cache

    parser.configure_run_context(**{field.name: getattr(run_context, field.name) for field in fields(run_context)})
    return parser


def _prepare_directory_input(input_: _GenerationInput, config: GenerateConfig) -> GenerateConfig:
    """Identify configured artifacts only when generation overlaps a directory input."""
    if not isinstance(input_, Path) or not input_.is_dir():
        return config

    from datamodel_code_generator._python_syntax import normalize_newlines  # noqa: PLC0415

    output = config._logical_output or config.output  # noqa: SLF001
    metadata = config._logical_model_metadata or config.emit_model_metadata  # noqa: SLF001
    input_root = input_.resolve()
    files: set[Path] = set()
    output_directory = None
    for target, is_directory in ((output, output is not None and names_directory(output)), (metadata, False)):
        if target is None:
            continue
        paths = (target.resolve(),) if is_directory else (concrete(target), target.resolve())
        for location in paths:
            if not location.is_relative_to(input_root):
                continue
            source_path = input_ / location.relative_to(input_root)
            if is_directory:
                output_directory = source_path
            else:
                files.add(source_path)
    if output_directory is None and not files:
        return config

    config = config.model_copy()
    headers = ["# generated by datamodel-codegen:", "# @generated by datamodel-codegen:"]
    if output_directory is not None:
        custom_header = _read_custom_file_header(
            config.custom_file_header, config.custom_file_header_path, config.encoding
        )
        if custom_header is not config.custom_file_header:
            config.custom_file_header = custom_header
        if custom_header:
            recognition_header = (
                custom_header.rstrip("\r\n")
                if config.custom_file_header_mode == CustomFileHeaderMode.Prepend
                else custom_header
            )
            headers.extend((
                recognition_header,
                _build_header_with_future_imports(recognition_header, "from __future__ import annotations"),
            ))
    config._directory_input_filter = DirectoryInputFilter(  # noqa: SLF001
        frozenset(files),
        output_directory,
        tuple(normalize_newlines(header) for header in headers),
    )
    return config


def _resolve_generation_remote_lock(
    input_: _GenerationInput, config: GenerateConfig, caller_cwd: Path
) -> GenerateConfig:
    """Resolve the ordinary remote-lock policy, retaining identity when inactive."""
    remote_lock = config.remote_lock
    plan = None
    if config.remote_lock_resolved:
        lockfile = getattr(remote_lock, "path", None)
    else:
        from datamodel_code_generator._lock_plan import active_remote_lock_plan  # noqa: PLC0415

        plan = active_remote_lock_plan(config, config._pyproject_path, caller_cwd)  # noqa: SLF001
        lockfile = None if plan is None else plan.canonical_path
    _refuse_written_path_conflicts(input_, config.output, config.emit_model_metadata, lockfile, caller_cwd)
    if plan is not None:
        config = config.model_copy()
        from datamodel_code_generator.remote_lock import RemoteReferenceLock  # noqa: PLC0415

        remote_lock = RemoteReferenceLock.open(
            plan.canonical_path,
            update=config.update_lock,
            locked=config.locked,
        )
        config.resolve_remote_lock(remote_lock)
    return config


class _RunInput(NamedTuple):
    """The input of a generation run as its preparation leaves it, with the config the preparation resolved."""

    config: GenerateConfig
    input_: _GenerationInput
    text: str | None
    input_file_type: InputFileType
    dataclass_arguments: DataclassArguments
    source_override: Mapping[str, Any] | None
    diagnostic_source_path: Path | None
    prefetched_source: tuple[Path, bytes] | None
    skip_root_model: bool
    owned_remote_lock: RemoteReferenceLock | None
    decoded_input: _DecodedInput | None


class _GenerationRun(NamedTuple):
    """What one generation run prepared before its first parser, which every parser of the run is built from.

    The parser options are prepared once (``_prepare_parser_common_options``), each parser builds from them
    (``_build_generation_parser``), and every parse again goes through ``_parse_again``; a parse again that changes the
    config, or the class-key run of ``_parse_generation``, parses a copy of the run with its own config. The input as
    its type inference decoded it (``decoded_input``) is read by the first parser built, and decoded again by the rest.
    """

    config: GenerateConfig
    input_: _GenerationInput
    input_file_type: InputFileType
    source: _ParserSource | Mapping[str, Any]
    parser_options: _SharedParserConfigDict
    data_model_types: DataModelSet
    defer_formatting: bool
    python_type_expressions: _PythonTypeExpressions | None
    schema_version: Mapping[str, Enum | None]
    diagnostic_source_path: Path | None
    prefetched_source: tuple[Path, bytes] | None
    parser_settings_path: Path | None
    use_output_cwd: bool
    output_context_path: Path
    collect_model_metadata: bool
    capture: GenerationCaptureSession[object] | None
    parser_factory: TargetParserFactory | None
    emit_settings_path: Path
    owned_remote_lock: RemoteReferenceLock | None
    allow_empty_api: bool
    decoded_input: _DecodedInput | None


def _prepare_generation_input(  # noqa: PLR0912, PLR0914, PLR0915
    input_: _GenerationInput,
    config: GenerateConfig,
    caller_cwd: Path,
    remote_text_cache: DefaultPutDict[str, str],
    *,
    input_file_type: InputFileType,
    dataclass_arguments: DataclassArguments | None,
    skip_root_model: bool,
) -> _RunInput:
    """Normalize input, resolve the remote lock, and retain only parse-ready values."""
    if (
        isinstance(input_, list)
        and input_file_type != InputFileType.MCPTools
        and (not input_ or any(not isinstance(item, Path) for item in input_))
    ):
        msg = "List input is only supported for file path lists or input_file_type=InputFileType.MCPTools."
        raise Error(msg)

    match input_:
        case Path() as input_path if not input_path.is_absolute():
            input_ = resolved(input_path, caller_cwd)
        case [Path(), *_] as input_paths if input_file_type != InputFileType.MCPTools:
            input_paths = cast("list[Path]", input_paths)
            if any(not path.is_absolute() for path in input_paths):
                input_ = [path if path.is_absolute() else resolved(path, caller_cwd) for path in input_paths]

    remote_lock_resolved = config.remote_lock_resolved
    config = _resolve_generation_remote_lock(input_, config, caller_cwd)
    remote_lock = config.remote_lock
    owned_remote_lock = None if remote_lock_resolved else remote_lock
    response_observer = remote_lock.record_response if remote_lock is not None else None
    match input_:
        case str():
            input_text: str | None = input_
        case ParseResult():
            from datamodel_code_generator.http import _get_configured_body  # noqa: PLC0415

            input_text = remote_text_cache.get_or_put(
                input_.geturl(),
                default_factory=lambda url: _get_configured_body(url, config, response_observer=response_observer),
            )
        case _:
            input_text = None

    if dataclass_arguments is None:
        dataclass_arguments = DataclassArguments()
        if config.frozen_dataclasses:
            dataclass_arguments["frozen"] = True
        if config.keyword_only:
            dataclass_arguments["kw_only"] = True

    _validate_mapping_input(input_, input_file_type)
    config = _prepare_directory_input(input_, config)
    source_override: Mapping[str, Any] | None = None
    diagnostic_source_path: Path | None = None
    prefetched_source = _read_once_input(input_, input_file_type)
    read_once_data = None if prefetched_source is None else prefetched_source[1]
    decoded_input: _DecodedInput | None = None
    if input_file_type == InputFileType.Auto:
        try:
            match input_:
                case Path() as input_path if (input_filter := config._directory_input_filter) is not None:  # noqa: SLF001
                    detected_input = next(
                        input_filter.iter_files(
                            iter_input_files(input_path, encoding=config.encoding, order="shallow"), config.encoding
                        ),
                        None,
                    )
                    if detected_input is None:
                        msg = f"No file found in: {input_path}"
                        raise FileNotFoundError(msg)  # noqa: TRY301
                    detected_input_path, input_data = detected_input
                    if input_data is None:
                        input_data = detected_input_path.read_bytes()
                    prefetched_source = (detected_input_path, input_data)
                    input_text_ = input_data.decode(config.encoding)
                case Path() as input_path:
                    input_text_ = _input_text(
                        get_first_file(input_path, config.encoding), config.encoding, read_once_data
                    )
                case [Path(), *_] as input_paths:
                    detected_input_path = get_first_file(input_paths[0], config.encoding)
                    input_data = detected_input_path.read_bytes()
                    # Retain original bytes for parsing and content-based cache keys without another read.
                    prefetched_source = (detected_input_path, input_data)
                    input_text_ = input_data.decode(config.encoding)
                case _:
                    input_text_ = input_text
        except FileNotFoundError as exc:
            raise Error(str(exc)) from exc

        try:
            with _warn_on_input_string_path_failure(input_):
                assert isinstance(input_text_, str)
                input_file_type, swagger_2, decoded_input = _infer_input(input_text_)
        except Exception as exc:
            raise InvalidFileFormatError(exc) from exc
        else:
            print(  # noqa: T201
                inferred_message.format(input_file_type.value),
                file=sys.stderr,
            )
            if swagger_2:
                print(inferred_swagger_2_message, file=sys.stderr)  # noqa: T201
            # Reuse already-read text for single Path file to avoid re-reading
            # Only for OpenAPI/JsonSchema (RAW_DATA_TYPES are transformed by genson)
            if isinstance(input_, Path) and not input_.is_dir() and input_file_type not in RAW_DATA_TYPES:
                input_text = input_text_
                diagnostic_source_path = Path(input_.name)
            if isinstance(input_, list) or (isinstance(input_, Path) and input_.is_dir()):
                decoded_input = None

    with _warn_on_input_string_path_failure(input_), _decoding_from(decoded_input):
        input_text = _normalize_raw_input(input_, input_text, input_file_type, config, read_once_data)

    if config.open_enums is OpenEnums.Responses and input_file_type is not InputFileType.OpenAPI:
        msg = (
            f"--open-enums responses reads the operations of an OpenAPI document; the input is {input_file_type.value}"
        )
        raise Error(msg)
    if input_file_type == InputFileType.MCPTools:
        with _warn_on_input_string_path_failure(input_):
            source_override, input_file_type, skip_root_model = _convert_mcp_tools(
                input_,
                input_text,
                config,
                remote_text_cache,
                read_once_data,
            )

    if isinstance(input_, ParseResult) and input_file_type not in RAW_DATA_TYPES:
        input_text = None
    return _RunInput(
        config,
        input_,
        input_text,
        input_file_type,
        dataclass_arguments,
        source_override,
        diagnostic_source_path,
        prefetched_source,
        skip_root_model,
        owned_remote_lock,
        decoded_input,
    )


def _parse_with_disposal(run: _GenerationRun, parser: Any) -> _ParserResults:
    """Parse with one parser of a run and dispose it if parsing fails."""
    config = run.config
    try:
        with _warn_on_input_string_path_failure(run.input_):
            results = parser.parse(
                settings_path=run.parser_settings_path,
                disable_future_imports=config.disable_future_imports,
                all_exports_scope=config.all_exports_scope,
                all_exports_collision_strategy=config.all_exports_collision_strategy,
                module_split_mode=config.module_split_mode,
                collect_model_metadata=run.collect_model_metadata,
            )
    except BaseException as exc:
        try:
            match exc:
                case _CollapseRootModelsRecursionError():
                    parser.dispose()
                case _:
                    with contextlib.suppress(BaseException):
                        parser.dispose()
        finally:
            if (capture := run.capture) is not None:
                with contextlib.suppress(BaseException):
                    capture.discard_attempt(parser)
        raise
    return results


def _parse_collapse_root_models_retry(run: _GenerationRun, parser: Any) -> _ParserResults:
    """Parse the compatibility retry without repeating user-visible warnings."""
    try:
        return _parse_with_disposal(run, parser)
    except _CollapseRootModelsRecursionError as retry_exc:
        match retry_exc.__cause__:
            case RecursionError() as retry_cause:
                public_error = retry_cause
            case _:
                public_error = RecursionError(str(retry_exc))
        raise public_error from None


def _parse_again(
    run: _GenerationRun,
    run_context: ParserRunContext,
    caches: _ReparseCaches,
    *,
    ignored_warnings: type[Warning] | None = Warning,
    collapse_retry: bool = False,
    as_first: bool = False,
) -> _Attempt:
    """Parse once more with a fresh parser that reuses the ``caches`` of documents and base path of a parse before it.

    ``run_context`` holds the settings of the run, each reparse replacing those it sets. The values of nullable maps
    are untyped as earlier releases did (``untyped_nullable_maps``), or typed under given names (``yielding_names``).
    The values of nullable maps get models that give their names to every other model. Options keyed by class name are
    looked up while models are created, so a run whose map value models end under other names, which such options name,
    is parsed again with those models named as they end; one whose models renamed after L2 end under names such keys
    name is parsed again with those names as further names of their paths (``final_name_keys``), and one whose naming
    plan renamed a model such keys name, by either name, with every reference named as it ended (``planned_names``).

    A run keeps these values untyped when typing them changes where models are written, the files written, or the
    models a collapse keeps; the decision covers the whole run, so every input of a directory run is then untyped.
    It shows none of the L0 and L1 warnings and none of the settle diagnostics that a parse before it showed
    (``suppress_parse_warnings``), and ignores ``ignored_warnings`` (none are filtered when it is None); any other
    warning of a later pass is shown again. A parser that failed was disposed by its parse (``_parse_with_disposal``);
    the name rows dispose the parser before them, and the stdout repair freezes or disposes it, before they parse
    again, while the import-cycle seeds and the untyped-maps comparison dispose the parsers they do not keep once
    they chose the kept one. A ``collapse_retry`` parses through the root-model collapse retry. The roles of
    documents that an earlier attempt recorded after preparing them start the parse (``document_roles``); an attempt
    with such roles that fails after recording more of them parses once more with every role, until none is new.
    ``import_cycle_seeds`` lays out otherwise what an earlier attempt found to fail as its output is imported. A run
    that its YAML 1.1-only numbers refused reads them as text where a string is required
    (``read_yaml_numbers_where_strings_required``), in a parse that is a first parse of the run (``as_first``): a parse
    that fails parses again as the run's first parse does (``_parse_first``).
    """
    run_context = replace(run_context, suppress_parse_warnings=True)
    with (
        contextlib.nullcontext() if ignored_warnings is None else quiet(ignored_warnings),
        _yaml_numbers_reading(run_context),
    ):
        while True:
            parser = _build_generation_parser(run, run_context, caches)
            if as_first:
                return _parse_first(run, run_context, parser)
            try:
                return parser, (_parse_collapse_root_models_retry if collapse_retry else _parse_with_disposal)(
                    run, parser
                )
            except Error:
                if not run_context.document_roles or not (recorded := parser.document_roles_to_seed):
                    raise
                run_context = replace(run_context, document_roles=recorded)


def _yaml_numbers_reading(run_context: ParserRunContext) -> AbstractContextManager[None]:
    """Return the block in which a parse again reads the YAML 1.1-only numbers as ``run_context`` says.

    A run that they refused as numbers reads them as text where a string is required; any other keeps its reading.
    """
    if not run_context.read_yaml_numbers_where_strings_required:
        return contextlib.nullcontext()
    from datamodel_code_generator.parser.openapi import yaml_string_keywords  # noqa: PLC0415
    from datamodel_code_generator.util import yaml_numbers_read_where_strings_required  # noqa: PLC0415

    return yaml_numbers_read_where_strings_required(yaml_string_keywords())


def _parse_first(run: _GenerationRun, run_context: ParserRunContext, parser: Any) -> _Attempt:
    """Parse a first parse of a run with ``parser``, built under ``run_context``, and parse again where it fails.

    A collapse of root models that needs its circular-reference fallback parses again through that retry. A parse that
    fails after references held documents it had prepared as objects of other roles parses again with every role the
    failed attempt recorded (``hold_document_root``): such a document was prepared without the schemas its new role
    holds, so a reference to one failed. Its warnings are shown once: that parse reports none of the parse warnings the
    failed attempt reported, and every later one; where it needs the collapse fallback it parses through that retry
    with the same roles. The run's first parse is one, and so is its read-again of the YAML 1.1-only numbers
    (``_parse_yaml_numbers_again``).
    """
    try:
        return parser, _parse_with_disposal(run, parser)
    except _CollapseRootModelsRecursionError:
        return _parse_again(
            run,
            replace(run_context, preserve_circular_root_models=True),
            _reparse_caches(parser),
            ignored_warnings=None,
            collapse_retry=True,
        )
    except Error:
        if not (document_roles := parser.document_roles_to_seed):
            raise
        caches = _reparse_caches(parser)
        run_context = replace(run_context, document_roles=document_roles)
        try:
            return _parse_again(run, run_context, caches, ignored_warnings=None)
        except _CollapseRootModelsRecursionError:
            return _parse_again(
                run,
                replace(run_context, preserve_circular_root_models=True),
                caches,
                ignored_warnings=None,
                collapse_retry=True,
            )


def _parse_yaml_numbers_again(
    run: _GenerationRun, caches: _ReparseCaches, run_context: ParserRunContext
) -> _Attempt | None:
    """Parse again a refused run whose documents held YAML 1.1-only numbers, read as text where a string is required.

    Such a number is text in YAML 1.2, which OpenAPI names: ``pattern: 00:00:00.00`` reads 0.0 and a component named
    ``18_24`` reads 1824, which the run refuses. The parse again reads them as text as mapping keys and as the values of
    the keywords the document models read as strings, and as numbers anywhere else (``settle_yaml_numbers``). It is a
    first parse of the run (``_parse_first``), with a reference cache of its own, as the documents read again; its
    warnings are shown once, as after a parse with document roles, and only where it succeeds. A run whose documents
    held none, or that reads them as text already, is not parsed again; a parse again that fails gives None, so the
    refusal stays as it was.
    """
    from datamodel_code_generator.util import yaml_numbers_held  # noqa: PLC0415

    if not yaml_numbers_held():
        return None
    remote_text_cache, _, base_path = caches
    try:
        with held() as show_warnings:
            parsed = _parse_again(
                run,
                replace(run_context, read_yaml_numbers_where_strings_required=True),
                (remote_text_cache, None, base_path),
                ignored_warnings=None,
                as_first=True,
            )
    except Exception:  # noqa: BLE001
        return None
    show_warnings()
    return parsed


def _reparse_caches(parser: Any) -> _ReparseCaches:
    """Return the remote text cache, reference cache and base path a parse again of a parser's input reuses."""
    return parser.remote_text_cache, getattr(parser, "remote_object_cache", None), parser.base_path


def _parse_with_import_cycle_seeds(run: _GenerationRun, parsed: _Attempt, replaced: tuple[Any, ...] = ()) -> _Attempt:
    """Parse again, with the same run settings, while a parse's output has a module that fails to import.

    The parse seeds what it found (``import_cycle_seeds_to_apply``), which only grows, so this ends. The last parse is
    kept where every module of its output imports; otherwise, or where a parse again fails, the first one is, so a
    layout only changes where that makes it import. The first parse reported the warnings, so the parses again report
    none; the parses not kept are disposed once the kept one is bound, as they share loaded documents. A kept parse
    that holds the refusal of a class its package's submodule hides (``hidden_class_refusal``, which a parse keeps
    while it seeds a parse again) raises it once every parse is disposed,
    the parsers that the caller replaces by this run (``replaced``) included.
    """
    attempts = [parsed]
    with contextlib.suppress(Exception):
        while (seeds := (parser := attempts[-1][0]).import_cycle_seeds_to_apply) is not None:
            attempts.append(
                _parse_again(run, replace(parser.run_context, import_cycle_seeds=seeds), _reparse_caches(parser))
            )
    kept = attempts[0] if attempts[-1][0].fails_to_import else attempts[-1]
    if (refusal := kept[0].hidden_class_refusal) is not None:
        for disposed in (*(attempt[0] for attempt in attempts), *replaced):
            _dispose_capture_parser(disposed, run.capture, discard=True)
        raise Error(refusal)
    for attempt in attempts:
        if attempt is not kept:
            _dispose_capture_parser(attempt[0], run.capture, discard=True)
    return kept


def _same_model_placement(
    parser: Any, results: _ParserResults, other_parser: Any, other_results: _ParserResults
) -> bool:
    """Return whether two parses write the same modules with the same models other than typed map values."""
    return (
        isinstance(other_results, str) == isinstance(results, str)
        and (isinstance(results, str) or set(other_results) == set(results))
        and other_parser.model_placement == parser.model_placement
    )


def _dispose_capture_parser(parser: Any, capture: GenerationCaptureSession[object] | None, *, discard: bool) -> None:
    """Release a capture parser without replacing an active primary failure; without a capture, just dispose it."""
    if capture is None:
        parser.dispose()
        return
    if sys.exc_info()[0] is not None:
        with contextlib.suppress(BaseException):
            parser.dispose()
        with contextlib.suppress(BaseException):
            capture.discard_attempt(parser)
        return
    try:
        parser.dispose()
    except BaseException:
        with contextlib.suppress(BaseException):
            capture.discard_attempt(parser)
        raise
    if discard:
        capture.discard_attempt(parser)


def _parse_generation(run: _GenerationRun) -> _ParsedGeneration:
    """Parse, dispose, and retry narrow compatibility failures inside the output cwd.

    When ``--model-name-map`` has class-name keys, the input is first generated without them, quietly, and the keys
    are translated to the models that run names (``_user_keys.translate_class_keys``); a run without them that fails
    leaves the keys as written.
    """
    model_name_keys = None
    from datamodel_code_generator._user_keys import class_name_keys, translate_class_keys  # noqa: PLC0415

    if class_keys := class_name_keys(model_name_map := run.config.model_name_map or {}):
        from datamodel_code_generator.reference import unmatched_model_name_keys_unreported  # noqa: PLC0415

        without_class_keys = run.config.model_copy(
            update={"model_name_map": {key: value for key, value in model_name_map.items() if key not in class_keys}}
        )
        try:
            with quiet(), unmatched_model_name_keys_unreported():
                _, record = _parse_generation_run(
                    run._replace(config=without_class_keys, capture=None), records_model_names=True
                )
        except Exception:  # noqa: BLE001
            record = None
        if record is not None:
            model_name_keys = translate_class_keys(model_name_map, record)
        run = run._replace(decoded_input=None)
    return _parse_generation_run(run, model_name_keys=model_name_keys)[0]


def _parse_generation_run(  # noqa: PLR0912, PLR0914, PLR0915
    run: _GenerationRun, *, model_name_keys: ModelNameKeys | None = None, records_model_names: bool = False
) -> tuple[_ParsedGeneration, ModelNameRecord | None]:
    """Parse one generation run, applying ``model_name_keys`` or recording what it names (``records_model_names``).

    The run's settings are one ``ParserRunContext``; each parse again replaces the settings it changes in the context of
    the parse before it.
    """
    from datamodel_code_generator.parser.base import (  # noqa: PLC0415
        ParserRunContext,
        pydantic_floors_recorded,
        settle_diagnostics_reported_once,
    )

    capture = run.capture
    run_context = ParserRunContext(
        diagnostic_source_path=run.diagnostic_source_path,
        prefetched_source=run.prefetched_source,
        formatter_cwd=None if run.use_output_cwd else run.output_context_path,
        model_name_keys=model_name_keys,
        records_model_names=records_model_names,
    )
    # Phase 3: build before chdir so initial reference resolution keeps the caller's cwd.
    parser = _build_generation_parser(run, run_context)
    # Phase 4: initial parse, disposal, and the complete retry flow share the output cwd.
    with (  # noqa: PLR1702
        chdir(run.output_context_path if run.use_output_cwd else None),
        pydantic_floors_recorded() as floors,
        settle_diagnostics_reported_once(),
    ):
        try:
            parser, results = _parse_first(run, run_context, parser)
        except Error:
            if (read_again := _parse_yaml_numbers_again(run, _reparse_caches(parser), run_context)) is None:
                raise
            parser, results = read_again
        for names_of, field, cleared in (
            ("yielding_names_to_assign", "yielding_names", {}),
            ("planned_names_to_assign", "planned_names", {"yielding_names": ()}),
            ("final_name_keys_to_assign", "final_name_keys", {}),
        ):
            if names := getattr(parser, names_of):
                caches = _reparse_caches(parser)
                context = replace(parser.run_context, **cleared, **{field: names})
                _dispose_capture_parser(parser, capture, discard=True)
                del parser
                parser, results = _parse_again(run, context, caches)
        parser, results = _parse_with_import_cycle_seeds(run, (parser, results))
        discarded_parser = None
        if parser.typed_nullable_maps and parser.typed_map_values_may_move_models:
            try:
                untyped_parse = _parse_again(
                    run,
                    replace(parser.run_context, untyped_nullable_maps=True, yielding_names=()),
                    _reparse_caches(parser),
                )
            except BaseException:
                with contextlib.suppress(BaseException):
                    _dispose_capture_parser(parser, capture, discard=True)
                raise
            if _same_model_placement(parser, results, *untyped_parse):
                discarded_parser = untyped_parse[0]
            else:
                discarded_parser = parser
                parser, results = _parse_with_import_cycle_seeds(run, untyped_parse, (discarded_parser,))
        model_metadata, model_identities = parser.model_metadata, parser.model_metadata_identities
        parser.record_dropped_constraints()
        unmatched_type_override_keys = floors.unmatched_type_override_keys_of(parser)
        pydantic_floor = floors.of(parser)
        refused_bytes_patterns = floors.refused_bytes_patterns_of(parser)
        class_names = parser.generated_class_names
        models_not_found_hint: str = getattr(parser, "models_not_found_hint", "")
        retry_plan = None
        if repair_modules := parser.invalid_dotted_stdout_repair_modules:
            retry_plan = (
                repair_modules,
                parser.generated_model_inventory,
                parser.source_data_fingerprint,
                _reparse_caches(parser),
                replace(
                    parser.run_context,
                    untyped_nullable_maps=parser.run_context.untyped_nullable_maps or parser.typed_nullable_maps,
                    yielding_names=(),
                    import_cycle_seeds=run_context.import_cycle_seeds,
                ),
            )
        model_name_record = parser.model_resolver.model_name_record
        frozen_attempt = None
        if capture is None:
            parser.dispose()
        else:
            try:
                frozen_attempt = (capture, capture.freeze_attempt(parser, results))
            finally:
                _dispose_capture_parser(parser, capture, discard=False)
        del parser
        if discarded_parser is not None:
            _dispose_capture_parser(discarded_parser, capture, discard=True)
        floors.report_unmatched_type_override_keys(unmatched_type_override_keys)

        if retry_plan is not None:
            repair_modules, legacy_inventory, legacy_source_fingerprint, retry_caches, retry_context = retry_plan
            del retry_plan
            retry_run = run._replace(
                config=run.config.model_copy(
                    update={
                        "repair_invalid_dotted_stdout": False,
                        "forced_invalid_dotted_stdout_repair_modules": repair_modules,
                    }
                )
            )
            retry_parsed = None
            with contextlib.suppress(Exception):
                retry_parsed = _parse_again(retry_run, retry_context, retry_caches)

            retry_accepted = False
            if retry_parsed is not None:
                retry_parser, retry_results = retry_parsed
                # This is a compatibility repair: retain the completed legacy result if it cannot be proven safe.
                try:
                    if (
                        isinstance(retry_results, str)
                        and retry_results
                        and retry_parser.stdout_result_usable
                        and retry_parser.generated_model_inventory == legacy_inventory
                        and retry_parser.source_data_fingerprint == legacy_source_fingerprint
                    ):
                        if capture is not None:
                            frozen_attempt = (capture, capture.freeze_attempt(retry_parser, retry_results))
                        retry_accepted = True
                        results = retry_results
                        model_metadata, model_identities = (
                            retry_parser.model_metadata,
                            retry_parser.model_metadata_identities,
                        )
                        retry_parser.record_dropped_constraints()
                        pydantic_floor = floors.of(retry_parser)
                        refused_bytes_patterns = floors.refused_bytes_patterns_of(retry_parser)
                        class_names = retry_parser.generated_class_names
                finally:
                    _dispose_capture_parser(retry_parser, capture, discard=not retry_accepted)
                del retry_parser

            if capture is not None:
                capture.raise_if_failed()
            del retry_caches
    if frozen_attempt is not None:
        frozen_capture, candidate_attempt = frozen_attempt
        frozen_capture.raise_if_failed()
        frozen_capture.accept_attempt(candidate_attempt)
    from datamodel_code_generator._naming_hint import record_class_names  # noqa: PLC0415

    record_class_names(class_names)
    if pydantic_floor is not None:
        from datamodel_code_generator._requirements import pydantic_floor_message  # noqa: PLC0415

        warn_as_public(
            pydantic_floor_message(
                pydantic_floor,
                # Row `floor-target-from-by-value`: the source of the target is read from the values, so the
                # sentinel is named also where an option gave the 2.12 target.
                target_from="--use-missing-sentinel"
                if run.config.use_missing_sentinel and pydantic_floor.target == TargetPydanticVersion.V2_12.value
                else None,
            ),
            UserWarning,
            stacklevel=2,
        )
    if refused_bytes_patterns:
        from datamodel_code_generator._requirements import refused_bytes_pattern_message  # noqa: PLC0415

        warn_as_public(refused_bytes_pattern_message(refused_bytes_patterns), UserWarning, stacklevel=2)
    return (results, model_metadata, model_identities, models_not_found_hint), model_name_record


def _emit_generation(run: _GenerationRun, parsed: _ParsedGeneration) -> str | GeneratedModules | None:
    """Emit the generated artifacts of a parsed run and commit a generation-owned remote lock.

    The model metadata text is encoded before any model file is written, so an encoding that cannot write it writes
    nothing.
    """
    results, model_metadata, _, models_not_found_hint = parsed
    config = run.config
    metadata = None
    if (metadata_path := config.emit_model_metadata) is not None:
        metadata = metadata_path, _model_metadata_text(model_metadata, config.encoding)
    emit_results = _emit_results
    if run.allow_empty_api:
        emit_results = _partial(_emit_results, allow_empty_api=True)
    generated = emit_results(
        results,
        run.input_,
        config,
        defer_formatting=run.defer_formatting,
        data_model_types=run.data_model_types,
        settings_path=run.emit_settings_path,
        models_not_found_hint=models_not_found_hint,
        formatter_cwd=run.output_context_path if run.use_output_cwd else None,
    )
    if metadata is not None:
        _write_model_metadata(*metadata, config.encoding)
    if run.owned_remote_lock is not None:
        run.owned_remote_lock.commit()
    return generated


def _run_generation(
    input_: _GenerationInput,
    config: GenerateConfig,
    caller_cwd: Path,
    *,
    use_output_cwd: bool,
    capture: GenerationCaptureSession[object] | None = None,
) -> str | GeneratedModules | None:
    """Generate models after capturing all process-relative state."""
    return _run_generation_with_metadata(input_, config, caller_cwd, use_output_cwd=use_output_cwd, capture=capture)[0]


def _run_generation_with_metadata(
    input_: _GenerationInput,
    config: GenerateConfig,
    caller_cwd: Path,
    *,
    use_output_cwd: bool,
    capture: GenerationCaptureSession[object] | None = None,
    collect_model_metadata: bool = False,
) -> _CodeAndMetadata:
    """Generate models like ``_run_generation``, and return the model metadata and its identity paths beside them.

    They are collected when ``collect_model_metadata`` is set or the config emits the metadata; otherwise they are
    None and empty.
    """
    from datamodel_code_generator.util import yaml_number_reading  # noqa: PLC0415

    try:
        with _tuned_gc(), yaml_number_reading(as_text=config.read_yaml_1_1_numbers_as_text):
            run, parsed = _parse_run(
                input_,
                config,
                caller_cwd,
                use_output_cwd=use_output_cwd,
                remote_text_cache=DefaultPutDict(),
                collect_model_metadata=collect_model_metadata or config.emit_model_metadata is not None,
                capture=capture,
            )
            return _emit_generation(run, parsed), parsed[1], parsed[2]
    except BaseException:
        if capture is not None:
            with contextlib.suppress(BaseException):
                capture.close()
        raise


def _generate_in_memory_with_metadata(input_: _GenerationInput, config: GenerateConfig) -> _CodeAndMetadata:
    """Return the code generate() returns for ``config`` without an output, beside the model metadata of the run.

    ``config`` writes nothing and selects no server or client. The identity paths of the metadata models come last,
    in the same order.
    """
    config = _prepare_generate_facade_config(config)
    with PROCESS_STATE_LOCK:
        caller_cwd = working_directory()
    return _run_generation_with_metadata(input_, config, caller_cwd, use_output_cwd=False, collect_model_metadata=True)


def _models_by_source_ref(metadata: ModelMetadata, identities: tuple[str, ...]) -> dict[str, GeneratedModelMetadata]:
    """Map each schema location to the metadata entry of the model generated from it.

    ``identities`` are the reference paths the models of ``metadata`` were parsed under, in the same order. A location
    gets the one model at it, or else the one model among them parsed under the location itself, which is the model a
    ``$ref`` to it names; it gets no key when there is no such model, so a helper model never stands in for it. Paths
    that name a place inside a generated model, not in a document, are no locations.
    """
    from datamodel_code_generator.reference import _is_special_path  # noqa: PLC0415

    models_at: dict[str, list[tuple[str, GeneratedModelMetadata]]] = {}
    for model, identity in zip(metadata["models"], identities, strict=True):
        if not _is_special_path(source_ref := model["source_ref"]):
            models_at.setdefault(source_ref, []).append((identity, model))
    models: dict[str, GeneratedModelMetadata] = {}
    for source_ref, at in models_at.items():
        chosen = at if len(at) == 1 else [entry for entry in at if entry[0] == source_ref]
        if len(chosen) == 1:
            models[source_ref] = chosen[0][1]
    return models


def _parse_run(  # noqa: PLR0914
    input_: _GenerationInput,
    config: GenerateConfig,
    caller_cwd: Path,
    *,
    use_output_cwd: bool,
    remote_text_cache: DefaultPutDict[str, str],
    collect_model_metadata: bool,
    capture: GenerationCaptureSession[object] | None = None,
) -> tuple[_GenerationRun, _ParsedGeneration]:
    """Prepare one generation run and parse it up to its results and model metadata, writing nothing.

    Returns the run, which holds what emitting needs (the prepared input and config, the emit settings, remote lock and
    API-scope switch) and the input file type the run parsed, detected when it was auto; beside it the parse results
    and metadata, and whether paths bodies were typed inline that ``--openapi-as-definitions paths-bodies`` models.
    """
    config, output_context_path, emit_settings_path = _prepare_generation_config(config, caller_cwd)
    prepared = _prepare_generation_input(
        input_,
        config,
        caller_cwd,
        remote_text_cache,
        input_file_type=config.input_file_type,
        dataclass_arguments=config.dataclass_arguments,
        skip_root_model=config.skip_root_model,
    )
    data_model_types, source, defer_formatting, parser_options, python_type_expressions = (
        _prepare_parser_common_options(prepared, remote_text_cache=remote_text_cache)
    )
    if parser_options["base_path"] is None and not isinstance(source, Path):
        match prepared.input_:
            case [Path(), *_] as input_paths:
                parser_options["base_path"] = _path_list_base_path(cast("list[Path]", input_paths), caller_cwd)
            case _:
                parser_options["base_path"] = caller_cwd
    input_file_type = prepared.input_file_type
    schema_version = _resolve_schema_version(input_file_type, prepared.config.schema_version)
    settings_path = prepared.config.settings_path
    parser_settings_path = settings_path if use_output_cwd else _settings_path_from(output_context_path, settings_path)
    allow_empty_api = input_file_type is InputFileType.OpenAPI and OpenAPIScope.Api in (
        prepared.config.openapi_scopes or ()
    )
    parser_factory = None if capture is None else capture.parser_factory(input_file_type)
    if parser_factory is not None:
        allow_empty_api = allow_empty_api and getattr(parser_factory, "_supports_api_scope", False) is True
    run = _GenerationRun(
        config=prepared.config,
        input_=prepared.input_,
        input_file_type=input_file_type,
        source=source,
        parser_options=parser_options,
        data_model_types=data_model_types,
        defer_formatting=defer_formatting,
        python_type_expressions=python_type_expressions,
        schema_version=schema_version,
        diagnostic_source_path=prepared.diagnostic_source_path,
        prefetched_source=prepared.prefetched_source,
        parser_settings_path=parser_settings_path,
        use_output_cwd=use_output_cwd,
        output_context_path=output_context_path,
        collect_model_metadata=collect_model_metadata,
        capture=capture,
        parser_factory=parser_factory,
        emit_settings_path=emit_settings_path,
        owned_remote_lock=prepared.owned_remote_lock,
        allow_empty_api=allow_empty_api,
        decoded_input=prepared.decoded_input,
    )
    return run, _parse_generation(run)


def _collect_model_metadata(
    input_: _GenerationInput,
    config: GenerateConfig,
    *,
    remote_text_cache: DefaultPutDict[str, str],
) -> tuple[ModelMetadata | None, tuple[str, ...], InputFileType]:
    """Return the metadata of the models generate() would write for a config, writing nothing, and the input type.

    The run takes generate()'s preparation, parse and compatibility retries, so the class names are the names
    generation gives; formatting, every output, and a selected server or client are left out. The remote lock is
    checked, and with ``update_lock`` updated, in memory only: nothing commits it. Beside the metadata come the
    identity paths of its models, in the same order: internal keys that match a class across configurations, never
    written. The input type is the one the run parsed, detected when the config's is auto. Runs that share
    ``remote_text_cache`` fetch each remote document once.
    """
    from datamodel_code_generator.util import yaml_number_reading  # noqa: PLC0415

    config = _prepare_generate_facade_config(
        config.model_copy(
            update={
                "formatters": [],
                "custom_formatters": None,
                "emit_model_metadata": None,
                "generate_server": None,
                "generate_client": None,
            }
        )
    )
    use_output_cwd = config.output is not None and _uses_legacy_process_state(config)
    with (
        _tuned_gc(),
        PROCESS_STATE_LOCK if use_output_cwd else contextlib.nullcontext(),
        yaml_number_reading(as_text=config.read_yaml_1_1_numbers_as_text),
    ):
        with PROCESS_STATE_LOCK:
            caller_cwd = working_directory()
        run, parsed = _parse_run(
            input_,
            config,
            caller_cwd,
            use_output_cwd=use_output_cwd,
            remote_text_cache=remote_text_cache,
            collect_model_metadata=True,
        )
        return parsed[1], parsed[2], run.input_file_type


def infer_input_type(text: str) -> InputFileType:
    """Automatically detect the input file type from text content."""
    return _infer_input(text)[0]


def _infer_input(text: str) -> tuple[InputFileType, bool, _DecodedInput | None]:  # noqa: PLR0911, PLR0912
    """Detect the input file type from text content, and whether the input is a Swagger 2.0 document read as data.

    Beside them comes the document as decoded where the reader of the type decodes the text the same way: a mapping of
    OpenAPI, AsyncAPI, JSON Schema, JSON or YAML (the Avro parser reads its text as YAML, whatever the inference read).
    """
    from datamodel_code_generator.util import get_yaml_parse_errors, yaml_deprecated_bools_recorded  # noqa: PLC0415

    if _is_xml_text(text):
        from datamodel_code_generator._xmlschema_detection import is_xml_schema_text  # noqa: PLC0415

        if is_xml_schema_text(text):
            return InputFileType.XMLSchema, False, None

    protobuf_declaration = _has_protobuf_declaration(text)

    yaml_bools: list[str] = []
    if not (is_json_document := (data := _load_json_document(text)) is not None):
        try:
            with yaml_deprecated_bools_recorded() as yaml_bools:
                data = load_yaml(text)
        except get_yaml_parse_errors() as exc:
            if not _is_json_text(text) and _looks_like_csv_text(text):
                return InputFileType.CSV, False, None
            if protobuf_declaration:
                return InputFileType.Protobuf, False, None
            msg = _infer_input_type_error_message(parse_error=exc)
            raise Error(msg) from exc
    if isinstance(data, dict):
        decoded = _DecodedInput(text, data, "json" if is_json_document else "yaml", tuple(yaml_bools))
        if is_asyncapi(data):
            return InputFileType.AsyncAPI, False, decoded
        if is_openapi(data):
            return InputFileType.OpenAPI, False, decoded
        from datamodel_code_generator._avro_detection import is_avro_schema_data  # noqa: PLC0415

        if is_avro_schema_data(data):
            return InputFileType.Avro, False, None
        if is_schema(data):
            return InputFileType.JsonSchema, False, decoded
        return (InputFileType.Json if is_json_document else InputFileType.Yaml), is_swagger_2(data), decoded
    if _is_protobuf_text(text):
        return InputFileType.Protobuf, False, None
    if isinstance(data, list):
        from datamodel_code_generator._avro_detection import is_avro_schema_data  # noqa: PLC0415

        if is_avro_schema_data(data):
            return InputFileType.Avro, False, None
    if isinstance(data, str):
        if _looks_like_csv_text(text):
            return InputFileType.CSV, False, None
        if protobuf_declaration:
            return InputFileType.Protobuf, False, None
        from datamodel_code_generator._avro_detection import is_avro_schema_data  # noqa: PLC0415

        if is_avro_schema_data(data):
            return InputFileType.Avro, False, None
    msg = _infer_input_type_error_message()
    raise Error(msg)


def _infer_input_type_error_message(*, parse_error: Exception | None = None) -> str:
    message = "Can't infer input file type from the input data."
    hint = "Please specify the input file type explicitly with --input-file-type option."
    if parse_error is None:
        return f"{message} {hint}"
    return f"{message} YAML parser error: {type(parse_error).__name__}: {parse_error}. {hint}"


_MIN_CSV_NON_EMPTY_LINES = 2


def _looks_like_csv_text(text: str) -> bool:
    comma_count: int | None = None
    matched_lines = 0
    for raw_line in text.splitlines():
        if not (line := raw_line.strip()):
            continue
        if (current_comma_count := line.count(",")) == 0:
            return False
        match comma_count:
            case None:
                comma_count = current_comma_count
            case _ if current_comma_count != comma_count:
                return False
        matched_lines += 1
    return matched_lines >= _MIN_CSV_NON_EMPTY_LINES


inferred_message = (
    "The input file type was determined to be: {}\nThis can be specified explicitly with the "
    "`--input-file-type` option."
)
inferred_swagger_2_message = (
    "The input looks like a Swagger 2.0 document, which is read as data; "
    "its definitions are read as JSON Schema with `--input-file-type jsonschema`."
)


def detect_xmlschema_version(source: Any) -> XMLSchemaVersion:
    """Detect XML Schema version from XSD 1.1 versioning attributes and constructs."""
    from datamodel_code_generator.parser.xmlschema import (  # noqa: PLC0415
        detect_xmlschema_version as _detect_xmlschema_version,
    )

    return _detect_xmlschema_version(source)


_ROOT_MODULE = "datamodel_code_generator"
get_version.__module__ = _ROOT_MODULE
chdir.__module__ = _ROOT_MODULE
is_schema.__module__ = _ROOT_MODULE
get_first_file.__module__ = _ROOT_MODULE
infer_input_type.__module__ = _ROOT_MODULE
detect_xmlschema_version.__module__ = _ROOT_MODULE
