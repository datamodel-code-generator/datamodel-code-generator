"""Input model loading and schema transformation for --input-model option."""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from collections import ChainMap, Counter, OrderedDict, defaultdict, deque
from collections.abc import (
    Mapping as ABCMapping,
)
from collections.abc import (
    MutableMapping as ABCMutableMapping,
)
from collections.abc import (
    MutableSequence as ABCMutableSequence,
)
from collections.abc import (
    MutableSet as ABCMutableSet,
)
from collections.abc import (
    Sequence as ABCSequence,
)
from collections.abc import (
    Set as AbstractSet,
)
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import is_dataclass
from enum import Enum as PyEnum
from functools import partial
from hashlib import sha256
from operator import itemgetter, methodcaller
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Literal,
    NamedTuple,
    TypeAlias,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
)

from pydantic import BaseModel
from pydantic.errors import PydanticInvalidForJsonSchema
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaValue
from pydantic_core import core_schema
from typing_extensions import Self, Sentinel, TypeIs, override

from datamodel_code_generator._all_or_none import all_or_none
from datamodel_code_generator._context_scope import context_values
from datamodel_code_generator._free_names import first_free
from datamodel_code_generator._graph import reach
from datamodel_code_generator._input_model_transport import BuiltPythonImport, PythonTypeExpressionCollector
from datamodel_code_generator._json_schema import (
    MODEL_VALUE_POSITIONS,
    SCHEMA_MAP_KEYS,
    SCHEMA_VALUE_KEYS,
    _rewrite_schema_refs,
    definition_ref,
    json_nodes,
)
from datamodel_code_generator._paths import working_directory
from datamodel_code_generator._process_state import ABSENT, PROCESS_STATE_LOCK, restore_entry
from datamodel_code_generator._python_type_annotation import (
    PythonTypeEllipsis,
    PythonTypeExpr,
    PythonTypeName,
    PythonTypeOpaqueText,
    PythonTypeQualifiedName,
    PythonTypeRuntimeSymbol,
    PythonTypeSubscript,
    PythonTypeUnion,
    render_python_type_expr,
    rewrite_python_type_expr,
)
from datamodel_code_generator._shared_types import Error as GenerationError
from datamodel_code_generator.enums import (
    InputFileType,
    InputModelRefStrategy,
    _extends_pydantic_model,
    _get_output_model_family,
    _OutputModelFamily,
)
from datamodel_code_generator.input_model_result import PythonModelBases
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Iterator, Sequence

    from datamodel_code_generator.enums import DataModelType
    from datamodel_code_generator.input_model_result import LoadedInputModelSchema


class Error(Exception):
    """Error raised during input model loading."""


_ModuleRestoreState = tuple[str, object]
_ParentSchema = tuple[dict[str, object], dict[str, object], frozenset[str], dict[str, object]]
_CoreSchemaField = (
    core_schema.ModelField | core_schema.DataclassField | core_schema.TypedDictField | core_schema.ComputedField
)
_CoreSchemaOrField = core_schema.CoreSchema | _CoreSchemaField
"""What Pydantic's ``GenerateJsonSchema.generate_inner`` takes: a core schema or one of the fields of a class."""


def _path_is_within(path: str | Path, directory: Path) -> bool:
    try:
        return Path(path).resolve().is_relative_to(directory)
    except OSError:
        return False


def _module_is_from_directory(
    module: object,
    directory: Path,
    excluded_directory: Path | None = None,
) -> bool:
    if not isinstance(module, types.ModuleType):
        return False

    def is_owned_path(path: str | Path) -> bool:
        return _path_is_within(path, directory) and (
            excluded_directory is None or not _path_is_within(path, excluded_directory)
        )

    if isinstance(module_file := getattr(module, "__file__", None), str):
        return is_owned_path(module_file)
    return any(is_owned_path(path) for path in getattr(module, "__path__", ()))


def _remove_local_module(module_name: str, module: types.ModuleType) -> None:
    if sys.modules.get(module_name) is not module:
        return
    sys.modules.pop(module_name, None)
    parent_name, separator, child_name = module_name.rpartition(".")
    if (
        separator
        and isinstance(parent := sys.modules.get(parent_name), types.ModuleType)
        and vars(parent).get(child_name) is module
    ):
        vars(parent).pop(child_name, None)


def _remove_input_model_path(cwd_entry: str) -> None:
    if (index := next((index for index, entry in enumerate(sys.path) if entry is cwd_entry), None)) is not None:
        sys.path.pop(index)


@contextmanager
def _cwd_import_scope(cwd_entry: str) -> Generator[None]:
    """Import from the working directory, then drop the modules imported from there."""
    directory = Path(cwd_entry).resolve()
    environment_directory = Path(sys.prefix).resolve()
    importer_cache_entry = sys.path_importer_cache.get(cwd_entry, ABSENT)
    baseline_modules = sys.modules.copy()
    sys.path.insert(0, cwd_entry)
    try:
        yield
    finally:
        current_modules = sys.modules.copy()
        local_module_names = sorted(
            (
                module_name
                for module_name, module in current_modules.items()
                if module_name not in baseline_modules
                and _module_is_from_directory(module, directory, environment_directory)
            ),
            key=methodcaller("count", "."),
            reverse=True,
        )
        for module_name in local_module_names:
            _remove_local_module(module_name, current_modules[module_name])
        _remove_input_model_path(cwd_entry)
        restore_entry(sys.path_importer_cache, cwd_entry, importer_cache_entry)


_READ_DATACLASS_FIELDS_BY_ALIAS: ContextVar[bool] = ContextVar("_READ_DATACLASS_FIELDS_BY_ALIAS", default=False)
"""Whether a load reads the fields of a Pydantic dataclass, as a model's, by the names of their properties."""
_KEEP_TYPED_ROOT_PYTHON_TYPES: ContextVar[bool] = ContextVar("_KEEP_TYPED_ROOT_PYTHON_TYPES", default=False)
"""Whether a load writes a dataclass or TypedDict root as a Pydantic model root, with its Python types kept."""
_MODEL_KEY: ContextVar[Literal["identity", "legacy-input-model-classes-by-name"]] = ContextVar(
    "_MODEL_KEY", default="legacy-input-model-classes-by-name"
)
"""What a load of one root tells the classes of its definitions apart by; a load of several roots does by identity."""
_IMPORTED_TYPES: ContextVar[set[type] | None] = ContextVar("_IMPORTED_TYPES", default=None)
"""The classes the Python types of fields name by their import, collected under --reuse-every-reached-input-model-type.

None without the option; the descent of reuse follows the fields of every model kind, not of models only, while set.
"""


def _load_model_schema_isolated(
    input_models: list[str],
    input_file_type: InputFileType,
    ref_strategy: InputModelRefStrategy | None,
    output_model_type: DataModelType | None,
    expression_collector: PythonTypeExpressionCollector | None = None,
    *,
    read_dataclass_fields_by_alias: bool = False,
    reuse_every_reached_type: bool = False,
    keep_typed_root_python_types: bool = False,
    read_models_by_identity: bool = False,
) -> dict[str, object]:
    """Load a schema while restoring cwd-local import state afterwards."""
    with (
        PROCESS_STATE_LOCK,
        context_values({
            _READ_DATACLASS_FIELDS_BY_ALIAS: read_dataclass_fields_by_alias,
            _KEEP_TYPED_ROOT_PYTHON_TYPES: keep_typed_root_python_types,
            _MODEL_KEY: "identity" if read_models_by_identity else "legacy-input-model-classes-by-name",
            _IMPORTED_TYPES: set() if reuse_every_reached_type else None,
        }),
    ):
        cwd_entry = str(working_directory())
        with nullcontext() if cwd_entry in sys.path else _cwd_import_scope(cwd_entry):
            return _load_model_schema(
                input_models, input_file_type, ref_strategy, output_model_type, expression_collector
            )


def _restore_path_module(state: _ModuleRestoreState) -> None:
    module_name, previous_module = state
    restore_entry(sys.modules, module_name, previous_module)


def _get_path_module_name(file_path: Path) -> str:
    module_name = file_path.stem
    previous_module = sys.modules.get(module_name)
    if not isinstance(previous_module, types.ModuleType):
        return module_name
    if not (module_file := getattr(previous_module, "__file__", None)):
        return module_name
    try:
        previous_file = Path(module_file).resolve()
    except OSError:
        return module_name
    if previous_file == file_path:
        return module_name

    digest = sha256(str(file_path).encode()).hexdigest()[:16]
    return f"_datamodel_code_generator_input_model_{digest}"


def _load_module_from_path(file_path: Path, modname: str) -> tuple[types.ModuleType, _ModuleRestoreState]:
    module_name = _get_path_module_name(file_path)
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    if spec is None or spec.loader is None:
        msg = f"Cannot load module from {stable_repr(modname)}"
        raise Error(msg)

    previous_module = sys.modules.get(module_name, ABSENT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        _restore_path_module((module_name, previous_module))
        raise
    return module, (module_name, previous_module)


def _split_input_model(input_model: str) -> tuple[str, str]:
    modname, separator, qualname = input_model.rpartition(":")
    if separator and modname:
        return modname, qualname

    msg = (
        f"Invalid --input-model format: {stable_repr(input_model)}. Expected 'module:Object' or "
        "'path/to/file.py:Object'."
    )
    raise Error(msg)


def _is_path_input_model_module(modname: str) -> bool:
    return "/" in modname or "\\" in modname or (modname.endswith(".py") and Path(modname).exists())


def _load_input_model_module(modname: str) -> tuple[types.ModuleType, _ModuleRestoreState | None]:
    if _is_path_input_model_module(modname):
        file_path = Path(modname).resolve()
        if not file_path.exists():
            msg = f"File not found: {stable_repr(modname)}"
            raise Error(msg)
        return _load_module_from_path(file_path, modname)

    try:
        if importlib.util.find_spec(modname) is None:
            msg = f"Cannot find module {stable_repr(modname)}"
            raise Error(msg)
        return importlib.import_module(modname), None
    except ImportError as e:
        msg = f"Cannot import module {stable_repr(modname)}: {e}"
        raise Error(msg) from e


def _load_input_model_object(
    input_model: str,
    loaded_modules: dict[str, types.ModuleType],
    path_module_states: list[_ModuleRestoreState],
) -> tuple[str, object]:
    """Return the qualname and object of one import path, importing each module once."""
    modname, qualname = _split_input_model(input_model)
    if (module := loaded_modules.get(modname)) is None:
        module, module_state = _load_input_model_module(modname)
        if module_state is not None:
            path_module_states.append(module_state)
        loaded_modules[modname] = module
    try:
        return qualname, getattr(module, qualname)
    except AttributeError as e:
        msg = f"Module {stable_repr(modname)} has no attribute {stable_repr(qualname)}"
        raise Error(msg) from e


def _require_json_schema_input(input_file_type: InputFileType, source: str) -> None:
    """Refuse an --input-file-type other than jsonschema for a model source."""
    if input_file_type not in {InputFileType.Auto, InputFileType.JsonSchema}:
        msg = (
            f"--input-file-type must be 'jsonschema' (or omitted) "
            f"when --input-model points to {source}, "
            f"got '{input_file_type.value}'"
        )
        raise Error(msg)


def _is_input_model_base_schema(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    return bool(cast("dict[str, object]", value).get("x-is-base-class"))


_PRESERVED_TYPE_ORIGINS: dict[type, str] = {
    set: "set",
    frozenset: "frozenset",
    defaultdict: "defaultdict",
    OrderedDict: "OrderedDict",
    Counter: "Counter",
    deque: "deque",
    ChainMap: "ChainMap",
    AbstractSet: "AbstractSet",
    ABCMutableSet: "MutableSet",
    ABCMapping: "Mapping",
    ABCMutableMapping: "MutableMapping",
    ABCSequence: "Sequence",
    ABCMutableSequence: "MutableSequence",
}
"""Origins whose type JSON Schema loses, keyed to the name x-python-type spells them with."""

_VARIADIC_TUPLE_ARGS = 2

# Marker for types that Pydantic cannot serialize to JSON Schema
_UNSERIALIZABLE_MARKER = "x-python-unserializable"
_UNION_BRANCH_MARKER = "x-python-union-branch"
_UNSERIALIZABLE_SCHEMA_KEYS = SCHEMA_VALUE_KEYS.intersection(MODEL_VALUE_POSITIONS)
"""The positions Pydantic writes the schema of a type expression at: branches and items, no named members."""
_UNSERIALIZABLE_PART_KEYS = _UNSERIALIZABLE_SCHEMA_KEYS.difference(("anyOf", "oneOf"))
"""Those positions without the union branches: the items, the additional properties and the ``allOf`` parts."""
_FIELD_SCHEMA_NAME = "x-datamodel-code-generator-field-name"
_MISSING_FIELD_SCHEMA_NAME = Sentinel("_MISSING_FIELD_SCHEMA_NAME")


class _FieldSchemaOwner(int):
    """Owned scalar metadata survives Pydantic's recursive schema remapping.

    ``duplicate`` marks a property whose name more than one field of a class with a validation alias writes, which
    is the only owner row ``legacy-input-model-validation-alias-property`` reads (``_iter_owned_properties``).
    """

    field_name: str
    previous: Any
    duplicate: bool

    def __new__(cls, field_name: str, previous: Any, *, duplicate: bool) -> Self:
        owner = super().__new__(cls, 0)
        owner.field_name = field_name
        owner.previous = previous
        owner.duplicate = duplicate
        return owner

    def __deepcopy__(self, memo: dict[int, Any]) -> _FieldSchemaOwner:
        previous = self.previous
        if previous is not _MISSING_FIELD_SCHEMA_NAME:
            previous = deepcopy(previous, memo)
        return type(self)(self.field_name, previous, duplicate=self.duplicate)


_TYPE_FAMILY_ENUM = "enum"
_TYPE_FAMILY_OTHER = "other"
"""Source families beside the output families of ``_OutputModelFamily``."""


def _runtime_python_type_expr(tp: object, *, full_name: bool = False) -> PythonTypeExpr:
    """Bind a live type lazily so normal code-generation imports stay lightweight."""
    from datamodel_code_generator._python_type_runtime import (  # noqa: PLC0415
        python_type_expr_from_runtime,
        python_type_expr_from_runtime_full_name,
    )

    return python_type_expr_from_runtime_full_name(tp) if full_name else python_type_expr_from_runtime(tp)


def _transport_python_type_expr(
    expression: PythonTypeExpr,
    expression_collector: PythonTypeExpressionCollector | None,
    *,
    arbitrary_types: bool = False,
) -> str:
    """Keep the public text contract while tokenizing the private parser path."""
    if expression_collector is not None:

        def bind_runtime_symbol_to_syntax(item: PythonTypeExpr) -> PythonTypeExpr:
            match item:
                case PythonTypeRuntimeSymbol() as runtime_symbol:
                    module = runtime_symbol.module
                    parts = runtime_symbol.qualname_parts
                    if len(parts) != 1:
                        return item if module else PythonTypeQualifiedName(parts)
                    if module:
                        # A top-level runtime symbol has the same import semantics as
                        # its historical dotted text. Nested qualnames must retain
                        # runtime provenance: their outer classes are not modules.
                        return PythonTypeQualifiedName((*module.split("."), parts[0]))
                    return PythonTypeName(parts[0])
            return item

        return expression_collector.add(
            rewrite_python_type_expr(expression, bind_runtime_symbol_to_syntax), arbitrary_types=arbitrary_types
        )
    return render_python_type_expr(expression)


def _serialize_python_type_full(
    tp: object,
    expression_collector: PythonTypeExpressionCollector | None = None,
    *,
    arbitrary_types: bool = False,
) -> str:
    """Serialize ANY Python type to its string representation.

    ``arbitrary_types`` marks the type as one Pydantic builds only with ``arbitrary_types_allowed``, for the
    collector's token (``PythonTypeExpressionCollector.add``).
    """
    try:
        return _transport_python_type_expr(
            _runtime_python_type_expr(tp), expression_collector, arbitrary_types=arbitrary_types
        )
    except ValueError as exc:
        raise Error(str(exc)) from None


def _get_input_model_json_schema_class(
    definition_types: dict[str, type | str],
    *,
    preserve_type_identity: bool = False,
    keeps_identity: Callable[[type], object] | None = None,
    use_standard_schema: bool = False,
    several_roots: bool = False,
) -> type[GenerateJsonSchema]:
    """Get the InputModelJsonSchema class lazily."""

    class InputModelJsonSchema(GenerateJsonSchema):
        """Custom schema generator that handles ALL unserializable types."""

        _unserializable_count = 0

        def union_schema(self, schema: Any) -> dict[str, Any]:
            """Bind original choices only when this union needs annotation recovery.

            A union that holds a reference is kept, so a reference written in place later binds to its choice too
            (``_garbage_collect_definitions``).
            """
            before = self._unserializable_count
            references = len(self._references)
            result = super().union_schema(schema)
            if references != len(self._references):
                self._reference_unions.append((result, schema))
            if before == self._unserializable_count:
                return result
            _bind_union_choices(
                schema,
                {
                    item[_UNSERIALIZABLE_MARKER]: branch
                    for branch in result.get("anyOf", [result])
                    for item in _iter_schema_nodes(branch)
                    if item.get(_UNSERIALIZABLE_MARKER)
                },
            )
            return result

        has_field_schema_owners = False
        _references: dict[int, tuple[JsonSchemaValue, _CoreSchemaOrField]]
        _unwritable_refs: set[str]
        _reference_unions: list[tuple[JsonSchemaValue, core_schema.UnionSchema]]

        def generate(self, schema: Any, mode: Any = "validation") -> dict[str, Any]:
            self.has_field_schema_owners = False
            self._references = {}
            self._unwritable_refs = set()
            self._reference_unions = []
            result = super().generate(schema, mode=mode)
            type(self).has_field_schema_owners = self.has_field_schema_owners
            return result

        @override
        def generate_inner(self, schema: _CoreSchemaOrField) -> JsonSchemaValue:
            """Record each reference with the innermost core schema that wrote it, for its union to bind it."""
            result = super().generate_inner(schema)
            if len(result) == 1 and isinstance(result.get("$ref"), str):
                self._references.setdefault(id(result), (result, schema))
            return result

        @override
        def _garbage_collect_definitions(self, schema: JsonSchemaValue) -> None:
            """Drop the definitions nothing refers to once the classes with no JSON Schema are written in place."""
            self._write_classes_in_place(schema)
            super()._garbage_collect_definitions(schema)

        def _write_classes_in_place(self, schema: JsonSchemaValue) -> None:
            """Write each reference to the definition of a class with no JSON Schema in place.

            Such a definition is the marker written for the core schema of its ``ref`` (``_mark_unwritable``), so the
            class's own schema is the one Pydantic cannot write, which the output wrote as a class of no value.
            Once every definition is written, each reference to one, in the schema and in each definition, reads as
            Pydantic writes the class without a ``ref``, beside the reference's own keys, so the field takes the
            class it is annotated with; the definition, referenced nowhere then, goes with Pydantic's unused ones. A
            definition holding the class beside other schema keeps its references. A reference written in place in a
            union binds to its choice, like a marker the union holds (``union_schema``).
            """
            if not (
                classes := {
                    json_ref: definition
                    for json_ref, defs_ref in self.json_to_defs_refs.items()
                    if self.defs_to_core_refs[defs_ref][0] in self._unwritable_refs
                    and (definition := self.definitions.get(defs_ref)) is not None
                    and definition.get(_UNSERIALIZABLE_MARKER)
                }
            ):
                return
            in_place: dict[int, _CoreSchemaOrField] = {}
            for node in list(json_nodes([schema, *self.definitions.values()])):
                if not (isinstance(node, dict) and isinstance(ref := node.get("$ref"), str)):
                    continue
                if (definition := classes.get(ref)) is None:
                    continue
                keys = {key: value for key, value in node.items() if key != "$ref"}
                node.clear()
                node.update(deepcopy(definition))
                node.update(keys)
                if (reference := self._references.get(id(node))) is not None:
                    in_place[id(node)] = reference[1]
            for result, union in self._reference_unions:
                _bind_union_choices(
                    union,
                    {
                        id(in_place[id(item)]): branch
                        for branch in result.get("anyOf", [result])
                        for item in _iter_schema_nodes(branch)
                        if id(item) in in_place
                    },
                )

        def _named_required_fields_schema(self, named_required_fields: Any) -> dict[str, Any]:
            """Mark the properties Pydantic writes with the field it writes each for (``_FieldSchemaOwner``).

            A property is named as Pydantic names it, and its owner is the last field written under that name, as the
            last one's schema is the one Pydantic keeps; a field Pydantic omits writes nothing. ``duplicate`` marks one
            of several fields of its name in a class with a validation alias. Only where fields share a name does the
            write record which field each property last took (``_write_owned_fields``).
            """
            schema_names = {
                id(field): (name, self._get_alias_name(field, name) if self.by_alias else name)
                for name, _required, field in named_required_fields
            }
            shared = {name for name, count in Counter(name for _, name in schema_names.values()).items() if count > 1}
            duplicates = (
                shared
                if self.by_alias
                and any(field.get("validation_alias") is not None for _name, _required, field in named_required_fields)
                else set()
            )
            owners: dict[str, str] = {}
            if shared:
                result = self._write_owned_fields(named_required_fields, schema_names, owners)
            else:
                owners.update((schema_name, field_name) for field_name, schema_name in schema_names.values())
                result = super()._named_required_fields_schema(named_required_fields)
            properties = result["properties"]
            for schema_name, field_name in owners.items():
                if (prop := properties.get(schema_name)) is not None:
                    prop[_FIELD_SCHEMA_NAME] = _FieldSchemaOwner(
                        field_name,
                        prop.get(_FIELD_SCHEMA_NAME, _MISSING_FIELD_SCHEMA_NAME),
                        duplicate=schema_name in duplicates,
                    )
                    self.has_field_schema_owners = True
            return result

        def _write_owned_fields(
            self,
            named_required_fields: Sequence[tuple[str, bool, _CoreSchemaField]],
            schema_names: dict[int, tuple[str, str]],
            owners: dict[str, str],
        ) -> JsonSchemaValue:
            """Write the fields of a class, recording in ``owners`` the field each written property name last took."""
            previous_generate_inner = self.generate_inner
            previous_override = self.__dict__.get("generate_inner")

            def generate_owned_field(schema: Any) -> dict[str, Any]:
                result = previous_generate_inner(schema)
                if (names := schema_names.get(id(schema))) is not None:
                    field_name, schema_name = names
                    owners[schema_name] = field_name
                return result

            # Keep any definition-identity hook in the delegate, and intercept only
            # this field group. Remove the instance binding afterwards.
            self.__dict__["generate_inner"] = generate_owned_field
            try:
                return super()._named_required_fields_schema(named_required_fields)
            finally:
                if previous_override is None:
                    del self.__dict__["generate_inner"]
                else:
                    self.__dict__["generate_inner"] = previous_override

        def _mark_unwritable(self, schema: _CoreSchemaOrField) -> None:
            """Count a schema Pydantic cannot write, and record its ``ref``: the definition of a class of no schema."""
            self._unserializable_count += 1
            if (ref := schema.get("ref")) is not None:
                self._unwritable_refs.add(ref)

        def handle_invalid_for_json_schema(
            self,
            schema: Any,
            error_info: Any,  # noqa: ARG002
        ) -> dict[str, Any]:
            """Catch ALL types that Pydantic can't serialize to JSON Schema."""
            self._mark_unwritable(schema)
            return {
                "type": "object",
                _UNSERIALIZABLE_MARKER: (
                    _ArbitraryTypeMarker(id(schema)) if _needs_arbitrary_types(schema) else id(schema)
                ),
            }

        def callable_schema(
            self,
            schema: Any,
        ) -> dict[str, Any]:
            """Handle Callable types - these raise before handle_invalid_for_json_schema."""
            self._mark_unwritable(schema)
            return {
                "type": "string",
                _UNSERIALIZABLE_MARKER: id(schema),
            }

    class IdentifiedInputModelJsonSchema(
        cast("Any", GenerateJsonSchema if use_standard_schema else InputModelJsonSchema)
    ):
        """Retain Pydantic's definition-to-runtime-type correspondence when merging.

        ``merged_definition_names`` are the definitions of the last schema that Pydantic merged from distinct types,
        which name no one class.
        """

        merged_definition_names: frozenset[str] = frozenset()

        def generate_inner(self, schema: Any) -> dict[str, Any]:
            """Record the class of each reference; a validator that holds the schema of a class takes its reference."""
            if ref := schema.get("ref"):
                owner = schema
                while by_class and owner["type"].startswith("function-") and "ref" not in owner.get("schema", schema):
                    owner = owner["schema"]
                if (cls := owner.get("cls")) and not (by_class and owner["type"] == "is-subclass"):
                    core_types[ref] = cls
            return super().generate_inner(schema)

        def _build_definitions_remapping(self) -> Any:
            collision_names = (
                _colliding_type_names(
                    core_types.get(self.defs_to_core_refs[defs_ref][0], "") for defs_ref in self.definitions
                )
                if (preserve_type_identity or keeps_identity) and len(self.definitions) > 1
                else None
            )
            if collision_names and keeps_identity and not preserve_type_identity:
                collision_names.intersection_update(
                    model.__name__ for model in core_types.values() if keeps_identity(model)
                )
            if collision_names:
                owners: dict[str, type] = {}
                collisions: set[str] = set()
                for defs_ref in self.definitions:
                    core_ref, _mode = self.defs_to_core_refs[defs_ref]
                    if (model := core_types.get(core_ref)) is None or model.__name__ not in collision_names:
                        continue
                    for choice in self._prioritized_defsref_choices[defs_ref]:
                        if choice in owners and owners[choice] is not model:
                            collisions.add(choice)
                        else:
                            owners[choice] = model
                if collisions:
                    # Equal JSON schemas can still belong to different runtime
                    # types. Reuse needs separate refs before native deduplication.
                    for defs_ref, choices in self._prioritized_defsref_choices.items():
                        if not collisions.isdisjoint(choices):
                            self._prioritized_defsref_choices[defs_ref] = [
                                choice for choice in choices if choice not in collisions
                            ]
            remapping = super()._build_definitions_remapping()
            definition_types.clear()
            merged: set[str] = set()
            for defs_ref in self.definitions:
                core_ref, _mode = self.defs_to_core_refs[defs_ref]
                name, model = remapping.remap_defs_ref(defs_ref), core_types.get(core_ref, core_ref)
                if definition_types.setdefault(name, model) is not model:
                    merged.add(name)
                definition_types[name] = model
            type(self).merged_definition_names = frozenset(merged)
            return remapping

    core_types: dict[str, type] = {}
    by_class = _MODEL_KEY.get() == "identity" and not several_roots
    return IdentifiedInputModelJsonSchema


def _plain_class(tp: object) -> TypeIs[type]:
    """Return whether an annotation names a class itself, not a generic alias or another special form."""
    return get_origin(tp) is None and isinstance(tp, type)


def _model_class(tp: object) -> TypeIs[type[BaseModel]]:
    """Return whether an object is a Pydantic model class (`BaseModel` itself included)."""
    return isinstance(tp, type) and issubclass(tp, BaseModel)


def _annotation_nodes(annotation: object) -> Iterator[tuple[Any, tuple[int, ...]]]:
    """Yield an annotation, then each argument below it in written order, with the argument indexes that lead to it.

    Every walk of an annotation reads this descent (``get_args``); what it records of the nodes is its own.
    """
    pending: list[tuple[Any, tuple[int, ...]]] = [(annotation, ())]
    while pending:
        node, indexes = pending.pop()
        yield node, indexes
        if arguments := get_args(node):
            pending.extend(reversed([(argument, (*indexes, index)) for index, argument in enumerate(arguments)]))


def _reached_classes(
    annotations: Iterable[object], visited: set[type], *, every_kind: bool
) -> Iterator[tuple[type, str]]:
    """Yield each class the annotations name with its family, a followed class before the classes its fields reach.

    The family is read once for each class met. The walk follows a Pydantic model, with ``every_kind`` every class
    with typed fields (a dataclass, a TypedDict, a msgspec Struct), where it first meets it: in written order, right
    after the class itself. ``visited`` takes the classes followed, each of which is yielded once; any other class is
    yielded wherever an annotation names it.
    """
    for annotation in annotations:
        for node, _ in _annotation_nodes(annotation):
            if _plain_class(node) and node not in visited:
                family = _get_type_family(node)
                yield node, family
                # A class of no family has no fields to follow.
                if family != _TYPE_FAMILY_OTHER and (
                    _model_class(node) or (every_kind and _typed_fields_family(node) is not None)
                ):
                    visited.add(node)
                    yield from _reached_classes(_model_field_annotations(node).values(), visited, every_kind=every_kind)


def _colliding_type_names(definition_types: Iterable[type | str]) -> set[str]:
    """Find distinct runtime types sharing a short name in this schema only."""
    names: dict[str, type] = {}
    collisions: set[str] = set()
    for model in definition_types:
        if isinstance(model, type):
            if model.__name__ in names and names[model.__name__] is not model:
                collisions.add(model.__name__)
            else:
                names[model.__name__] = model
    return collisions


def _colliding_definition_types(definition_types: ABCMapping[str, type | str]) -> dict[str, type] | None:
    """Retain only identity corrections needed by a single root's reuse lookup."""
    if len(definition_types) <= 1 or not (collisions := _colliding_type_names(definition_types.values())):
        return None
    return {
        name: model
        for name, model in definition_types.items()
        if isinstance(model, type) and model.__name__ in collisions
    }


def _iter_schema_nodes(value: Any) -> Iterator[dict[str, Any]]:
    """Yield each schema of a type expression before its branches and items are visited."""
    if isinstance(value, dict):
        yield value
        for key, item in value.items():
            if key in _UNSERIALIZABLE_SCHEMA_KEYS:
                yield from _iter_schema_nodes(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_schema_nodes(item)


class _UnionBranchIndex(int):
    """Identify generated provenance while retaining a caller's same-named extension."""

    original: tuple[Any, ...] = ()


class _ArbitraryTypeMarker(int):
    """The marker of a node that Pydantic builds only with ``arbitrary_types_allowed`` (``_needs_arbitrary_types``)."""


def _consume_union_branch(schema: dict[str, Any]) -> int | None:
    """Consume only provenance produced by the schema generator."""
    if not isinstance(index := schema.get(_UNION_BRANCH_MARKER), _UnionBranchIndex):
        return None
    if index.original:
        schema[_UNION_BRANCH_MARKER] = index.original[0]
    else:
        schema.pop(_UNION_BRANCH_MARKER)
    return index


def _bind_union_choice(value: Any, targets: dict[int, dict[str, Any]], index: int) -> None:
    if not targets:
        return
    if (branch := targets.pop(id(value), None)) is not None:
        marker = _UnionBranchIndex(index)
        if _UNION_BRANCH_MARKER in branch:
            previous = branch[_UNION_BRANCH_MARKER]
            marker.original = previous.original if isinstance(previous, _UnionBranchIndex) else (previous,)
        branch[_UNION_BRANCH_MARKER] = marker
        return
    if isinstance(value, dict):
        for item in value.values():
            _bind_union_choice(item, targets, index)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _bind_union_choice(item, targets, index)


def _bind_union_choices(union: core_schema.UnionSchema, targets: dict[int, JsonSchemaValue]) -> None:
    """Bind each branch of a union's schema in ``targets``, keyed by a core schema its choice holds, to the choice."""
    for index, choice in enumerate(union["choices"]):
        _bind_union_choice(choice, targets, index)


def _needs_arbitrary_types(schema: dict[str, object]) -> bool:
    """Return whether a core schema is the instance check Pydantic builds only with ``arbitrary_types_allowed``.

    That is an ``is-instance`` node of a class other than ``type``, whose own schema Pydantic writes natively, and
    that names no ``__get_pydantic_core_schema__``: a class with that hook builds without the config.
    """
    return (
        schema.get("type") == "is-instance"
        and (cls := schema.get("cls")) is not type
        and not hasattr(cls, "__get_pydantic_core_schema__")
    )


def _has_unserializable_schema(value: Any) -> bool:
    return any(node.get(_UNSERIALIZABLE_MARKER) for node in _iter_schema_nodes(value))


def _names_arbitrary_type(value: object, expression_collector: PythonTypeExpressionCollector | None) -> bool:
    """Return whether the type written at a schema names a class Pydantic builds only with ``arbitrary_types_allowed``.

    That type covers every node of the schema: a node marked so (``_ArbitraryTypeMarker``) and a node, such as a union
    branch, whose ``x-python-type`` already spells such a type (``PythonTypeExpressionCollector.has_arbitrary_types``).
    """
    return any(
        isinstance(node.get(_UNSERIALIZABLE_MARKER), _ArbitraryTypeMarker)
        or (expression_collector is not None and expression_collector.has_arbitrary_types(node.get("x-python-type")))
        for node in _iter_schema_nodes(value)
    )


def _remove_unserializable_markers(value: Any) -> None:
    for node in _iter_schema_nodes(value):
        node.pop(_UNSERIALIZABLE_MARKER, None)
        _consume_union_branch(node)


def _remove_union_markers(prop: dict[str, object]) -> None:
    """Remove the markers of each union in a property that has another branch than ``None``."""
    for branches in [node.get("anyOf", node.get("oneOf", ())) for node in _iter_schema_nodes(prop)]:
        if sum(branch != {"type": "null"} for branch in branches) > 1:
            _remove_unserializable_markers(branches)


_CONTAINER_PARTS: dict[object, tuple[str, int]] = {
    **dict.fromkeys(
        (list, set, frozenset, deque, tuple, AbstractSet, ABCMutableSet, ABCSequence, ABCMutableSequence), ("items", 0)
    ),
    **dict.fromkeys((dict, defaultdict, OrderedDict, ABCMapping, ABCMutableMapping), ("additionalProperties", 1)),
}
"""The position Pydantic writes the items or the values of a container at, and the argument that types them, by the
container's origin; a tuple is one of a single item type (``tuple[X, ...]``)."""


def _part_annotations(prop: JsonSchemaValue, annotation: object) -> Iterator[tuple[JsonSchemaValue, object]]:
    """Pair each part of a container's schema with the annotation of what it holds.

    The parts are the items of a list, a set, a sequence or a tuple of one item type, the values of a mapping and each
    item of a tuple of fixed items. The schema an ``x-python-type`` of a container fits types the container's items
    from the item schemas, so an item that Pydantic cannot write takes the Python type of its own annotation there. A
    container of another class has no part.
    """
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    origin, args = get_origin(annotation), get_args(annotation)
    if origin is tuple and (len(args) != _VARIADIC_TUPLE_ARGS or args[1] is not Ellipsis):
        yield from zip(prop.get("prefixItems", ()), args, strict=False)
    elif (position := _CONTAINER_PARTS.get(origin)) is not None and isinstance(part := prop.get(position[0]), dict):
        yield part, args[position[1]]


def _process_unserializable_property(
    prop: dict[str, Any],
    annotation: object,
    expression_collector: PythonTypeExpressionCollector | None = None,
    *,
    in_union: bool = False,
    released_typed_root_forms: bool = False,
) -> None:
    """Process a single property, handling anyOf/oneOf/items structures.

    ``released_typed_root_forms`` leaves a ``type[...]`` annotation without its Python type.
    """
    if branches := prop.get("anyOf", prop.get("oneOf")):
        if not in_union and not _has_unserializable_schema(prop):
            return
        while (origin := get_origin(annotation)) is Annotated:
            annotation = get_args(annotation)[0]
        args = (
            tuple(arg for arg in get_args(annotation) if arg is not type(None))
            if origin is Union or origin is types.UnionType
            else ()
        )
        for item in branches:
            index = _consume_union_branch(item)
            branch_annotation = args[index] if args and index is not None else args[0] if len(args) == 1 else annotation
            _process_unserializable_property(
                item,
                branch_annotation,
                expression_collector,
                in_union=True,
                released_typed_root_forms=released_typed_root_forms,
            )
    elif prop.get(_UNSERIALIZABLE_MARKER):
        prop["x-python-type"] = _serialize_python_type_full(
            annotation, expression_collector, arbitrary_types=_names_arbitrary_type(prop, expression_collector)
        )
        prop.pop(_UNSERIALIZABLE_MARKER, None)
    elif not _UNSERIALIZABLE_PART_KEYS.isdisjoint(prop) and _has_unserializable_schema(prop):
        prop["x-python-type"] = _serialize_python_type_full(
            annotation, expression_collector, arbitrary_types=_names_arbitrary_type(prop, expression_collector)
        )
        for part, part_annotation in _part_annotations(prop, annotation):
            _process_unserializable_property(
                part, part_annotation, expression_collector, released_typed_root_forms=released_typed_root_forms
            )
        _remove_unserializable_markers(prop)
    elif not in_union and not released_typed_root_forms and get_origin(annotation) is type:
        prop["x-python-type"] = _serialize_python_type_full(annotation, expression_collector)


def _input_model_field_wire_name(field_name: str, field_info: Any) -> str:
    """Resolve the property name emitted by Pydantic's validation schema."""
    if (alias := field_info.validation_alias) is None:
        return field_name
    if isinstance(alias, str):
        return alias
    for path in alias.convert_to_aliases():
        if isinstance(path, list) and len(path) == 1 and isinstance(path[0], str):
            return path[0]
    return field_name


def _iter_owned_properties(
    properties: dict[str, Any], model_fields: dict[str, Any]
) -> Iterator[tuple[Any, dict[str, Any]]]:
    """Pair each field with its property, skipping a property that another field of the same wire name owns.

    The wire name is the one the validation alias predicts (``_input_model_field_wire_name``). The owner is the field
    the schema marks as one of several of the property's name (``_FieldSchemaOwner.duplicate``), else the last field
    of the wire name, whose schema Pydantic writes for the property.
    """
    wire_names = {name: _input_model_field_wire_name(name, field_info) for name, field_info in model_fields.items()}
    last_fields = {wire_name: name for name, wire_name in wire_names.items()}
    for field_name, field_info in model_fields.items():
        if (prop := properties.get(wire_name := wire_names[field_name])) is None:
            continue
        owner = prop.get(_FIELD_SCHEMA_NAME)
        if (
            owner.field_name if isinstance(owner, _FieldSchemaOwner) and owner.duplicate else last_fields[wire_name]
        ) == field_name:
            yield field_info, prop


def _add_python_type_for_unserializable(
    schema: dict[str, Any],
    model: type,
    schema_types: ABCMapping[str, type | str],
    expression_collector: PythonTypeExpressionCollector | None = None,
    *,
    released_typed_root_forms: bool = False,
) -> dict[str, Any]:
    """Add x-python-type to ALL fields marked as unserializable.

    The root is ``model``; a definition is the class the schema generation recorded for its name in ``schema_types``
    (``_get_input_model_json_schema_class``), whatever its kind and whatever other class shares its name. Each field is
    paired with the property the generator wrote for it (``_model_properties``), under whatever name Pydantic wrote it.
    A marker no field is paired with is removed: it never leaves the schema. Those are the fields of a generic
    dataclass or TypedDict, whose recorded class is the unspecialised one, with type variables in its annotations.

    ``released_typed_root_forms`` keeps the forms a dataclass or TypedDict root wrote on the reuse path before these
    types were added: a ``type[...]`` field stays ``Any``, and a union with another branch than ``None`` keeps its
    marked branches as written.
    """
    definitions = schema.get("$defs", {})
    classes = [
        (definition, definition_type)
        for name, definition in definitions.items()
        if isinstance(definition_type := schema_types.get(name), type)
        and (_model_class(definition_type) or not getattr(definition_type, "__parameters__", ()))
    ]
    for definition, definition_type in [(schema, model), *classes]:
        if properties := definition.get("properties"):
            for annotation, prop in _model_properties(properties, definition_type, "written"):
                if released_typed_root_forms:
                    _remove_union_markers(prop)
                _process_unserializable_property(
                    prop, annotation, expression_collector, released_typed_root_forms=released_typed_root_forms
                )
        elif _model_class(definition_type) and definition_type.__pydantic_root_model__:
            _process_unserializable_property(
                definition, definition_type.model_fields["root"].annotation, expression_collector
            )
    for definition in (schema, *definitions.values()):
        for node in (definition, *definition.get("properties", {}).values()):
            _remove_unserializable_markers(node)
    return schema


def _serialize_python_type(
    tp: type,
    expression_collector: PythonTypeExpressionCollector | None = None,
    generic_names: dict[type, str] | None = None,
    *,
    arbitrary_types: bool = False,
) -> str | None:
    """Serialize Python type to a string for x-python-type field.

    ``arbitrary_types`` keeps the mark of the ``x-python-type`` values the type replaces (``_names_arbitrary_type``).
    """
    expression = _preserved_python_type_expr(tp)
    if expression is not None and generic_names:
        expression = _preserved_python_type_expr(tp, generic_names)
    expression = expression or _variadic_tuple_expr(tp, generic_names)
    if expression is None:
        return None
    return _transport_python_type_expr(expression, expression_collector, arbitrary_types=arbitrary_types)


def _variadic_tuple_expr(tp: type, generic_names: dict[type, str] | None = None) -> PythonTypeExpr | None:
    """Spell a field typed as a variadic tuple, which JSON Schema writes as a list, for --use-x-python-type-as-written.

    Only the field itself is spelled: a tuple inside a union stays a list.
    """
    args = get_args(tp)
    if get_origin(tp) is not tuple or len(args) != _VARIADIC_TUPLE_ARGS or args[1] is not Ellipsis:
        return None
    item = _preserved_python_type_expr(args[0], generic_names) or _imported_python_type_expr(args[0])
    return PythonTypeSubscript(PythonTypeName("tuple"), (item, PythonTypeEllipsis()))


def _preserved_python_type_expr(tp: type, generic_names: dict[type, str] | None = None) -> PythonTypeExpr | None:  # ruff: ignore[too-many-return-statements]
    """Build IR only when JSON Schema loses relevant runtime type structure."""
    if generic_names and isinstance(tp, type) and (name := generic_names.get(tp)):
        return PythonTypeName(name)
    origin: type | None = get_origin(tp)
    args = get_args(tp)

    if origin is Union or origin is types.UnionType:
        return PythonTypeUnion(arguments) if (arguments := _with_full_fallback(args, generic_names)) else None

    if origin is Annotated:
        if args:
            return _preserved_python_type_expr(args[0], generic_names) or _imported_python_type_expr(args[0])
        return None  # pragma: no cover - not proven unreachable

    type_name: str | None = None
    if origin is not None:
        type_name = _PRESERVED_TYPE_ORIGINS.get(origin)
        if type_name is None and getattr(origin, "__module__", None) == "collections":
            type_name = _simple_type_name(origin)
    if type_name is not None:
        if arguments := _with_full_fallback(args, generic_names, optional=False):
            return PythonTypeSubscript(PythonTypeName(type_name), arguments)
        return PythonTypeName(type_name)

    if arguments := _with_full_fallback(args, generic_names):
        return PythonTypeSubscript(PythonTypeName(_simple_type_name(origin or tp)), arguments)
    return None


def _with_full_fallback(
    args: tuple[Any, ...], generic_names: dict[type, str] | None, *, optional: bool = True
) -> tuple[PythonTypeExpr, ...] | None:
    """Keep each preserved argument and spell the others with their full runtime name.

    With ``optional``, return None when no argument is preserved; otherwise resolve each argument before the next.
    """
    nested: Iterable[PythonTypeExpr | None] = (
        _preserved_python_type_expr(argument, generic_names) for argument in args
    )
    if optional:
        nested = tuple(nested)
        if all(expression is None for expression in nested):
            return None
    return tuple(
        expression or _imported_python_type_expr(argument) for expression, argument in zip(nested, args, strict=True)
    )


def _imported_python_type_expr(tp: object) -> PythonTypeExpr:
    """Spell a type of a field by its full runtime name, which the output imports, and note the classes it names."""
    if (imported := _IMPORTED_TYPES.get()) is not None:
        imported.update(node for node, _ in _annotation_nodes(tp) if _plain_class(node))
    return _runtime_python_type_expr(tp, full_name=True)


def _simple_type_name(tp: type) -> str:
    if tp is type(None):
        return "None"
    if get_origin(tp) is not None:
        return str(tp).replace("typing.", "")
    if hasattr(tp, "__name__"):
        return tp.__name__
    return str(tp).replace("typing.", "")  # pragma: no cover - not proven unreachable


def _full_type_name(tp: type) -> str:
    """Get a full qualified name representation of a type for type arguments.

    For generic types, keeps outer type as short name but FQN-izes the type arguments.
    For non-generic types, returns FQN for non-builtin types.
    """
    return render_python_type_expr(_runtime_python_type_expr(tp, full_name=True))


def _collect_nested_models(
    model: type, visited: set[type] | None = None, *, every_kind: bool = False
) -> dict[str, type]:
    """Collect by name the nested types (BaseModel, Enum, dataclass, TypedDict, msgspec Struct) a model's fields reach.

    The fields of nested models are followed; with ``every_kind`` those of dataclasses, TypedDicts and msgspec Structs
    too. Of two classes of one name the one the walk meets later stays. ``visited`` takes the model and the classes
    followed.
    """
    if visited is None:
        visited = set()
    visited.add(model)
    return {
        nested.__name__: nested
        for nested, family in _reached_classes(_model_field_annotations(model).values(), visited, every_kind=every_kind)
        if family != _TYPE_FAMILY_OTHER
    }


def _get_type_hints_safe(obj: type) -> dict[str, Any]:
    """Safely get type hints from a class, handling forward references."""
    try:
        return get_type_hints(obj)
    except Exception:  # noqa: BLE001  # pragma: no cover - get_type_hints of a class whose hints do not resolve
        return getattr(obj, "__annotations__", {})


def _pydantic_fields(model: object, *, dataclass_fields: bool = False) -> dict[str, Any] | None:
    """Return the fields Pydantic holds for a class by name, None for a class it holds none for.

    They are the ``model_fields`` of a model and, with ``dataclass_fields``, the fields of a Pydantic dataclass. A
    ``model_fields`` attribute of another class is no such fields: a dataclass may name a field of its own so.
    """
    if _model_class(model):
        return model.model_fields
    return getattr(model, "__pydantic_fields__", None) if dataclass_fields else None


def _model_field_annotations(model: type, *, raw: bool = False) -> dict[str, Any]:
    """Return the annotation of each field of a class: of the fields of a Pydantic model, else its type hints.

    ``raw`` reads the annotations as the class itself holds them, which is what a native field path evaluates: its
    own annotations only, ``Annotated`` kept, and strings under ``from __future__ import annotations``.
    """
    if (fields := _pydantic_fields(model)) is not None:
        return {name: field_info.annotation for name, field_info in fields.items()}
    return getattr(model, "__annotations__", {}) if raw else _get_type_hints_safe(model)


_PropertyPairing: TypeAlias = Literal["written", "legacy-input-model-validation-alias-property"]
"""How ``_model_properties`` pairs a field with its property: by the owner the generator wrote on the property, or as
the row predicts it."""


def _model_properties(
    properties: dict[str, Any], model: type, pairing: _PropertyPairing
) -> Iterator[tuple[type, dict[str, Any]]]:
    """Pair each field of a class with the property its schema writes, yielding the annotation and the property.

    A Pydantic model is read by its fields, a Pydantic dataclass too when the load reads dataclass fields by alias;
    any other class by its type hints, keyed by field name. ``written`` pairs a property with the field the generator
    marked it written for (``_FieldSchemaOwner``). Row ``legacy-input-model-validation-alias-property`` pairs the
    fields Pydantic holds with the property their validation alias names (``_iter_owned_properties``), and any other
    class's by field name, which misses the property of a field Pydantic writes under another name.
    """
    model_fields = _pydantic_fields(model, dataclass_fields=_READ_DATACLASS_FIELDS_BY_ALIAS.get())
    if pairing == "legacy-input-model-validation-alias-property":
        if model_fields is not None:
            for field_info, prop in _iter_owned_properties(properties, model_fields):
                yield field_info.annotation, prop
            return
        for field_name, annotation in _get_type_hints_safe(model).items():
            if (prop := properties.get(field_name)) is not None:
                yield annotation, prop
        return
    annotations = (
        {name: field_info.annotation for name, field_info in model_fields.items()}
        if model_fields is not None
        else _get_type_hints_safe(model)
    )
    for prop in properties.values():
        if isinstance(owner := prop.get(_FIELD_SCHEMA_NAME), _FieldSchemaOwner) and owner.field_name in annotations:
            yield annotations[owner.field_name], prop


def _clear_field_schema_names(schema: dict[str, Any]) -> None:
    """Remove temporary owners from schema positions, including custom inlined models."""
    pending: list[Any] = [schema]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            owner = node.get(_FIELD_SCHEMA_NAME)
            if isinstance(owner, _FieldSchemaOwner):
                if owner.previous is _MISSING_FIELD_SCHEMA_NAME:
                    del node[_FIELD_SCHEMA_NAME]
                else:
                    node[_FIELD_SCHEMA_NAME] = owner.previous
            for key, value in node.items():
                if key in SCHEMA_MAP_KEYS and isinstance(value, dict):
                    pending.extend(value.values())
                elif key in SCHEMA_VALUE_KEYS:
                    pending.append(value)
        elif isinstance(node, list):
            pending.extend(node)


def _add_python_type_to_model_properties(
    properties: dict[str, Any],
    model: type,
    expression_collector: PythonTypeExpressionCollector | None,
    generic_names: dict[type, str] | None,
) -> None:
    """Supplement one definition using the fields of its actual Python model."""
    for annotation, prop in _model_properties(properties, model, "legacy-input-model-validation-alias-property"):
        if serialized := _serialize_python_type(
            annotation,
            expression_collector,
            generic_names,
            arbitrary_types=_names_arbitrary_type(prop, expression_collector),
        ):
            prop["x-python-type"] = serialized


def _add_python_type_info(
    schema: dict[str, Any],
    model: type,
    expression_collector: PythonTypeExpressionCollector | None = None,
    generic_definitions: dict[str, type | str] | None = None,
    schema_types: dict[str, type | str] | None = None,
    *,
    clear_field_names: bool = False,
) -> dict[str, Any]:
    """Add Python type information to root properties and identified nested definitions."""
    generic_names = _generic_definition_names(generic_definitions)
    if properties := schema.get("properties"):
        _add_python_type_to_model_properties(properties, model, expression_collector, generic_names)

    if (definitions := schema.get("$defs")) and schema_types:
        for def_name, def_schema in definitions.items():
            if (
                isinstance(nested_model := schema_types.get(def_name), type)
                and (not _pydantic_generic_metadata(nested_model) or def_name == nested_model.__name__)
                and (properties := def_schema.get("properties"))
            ):
                _add_python_type_to_model_properties(properties, nested_model, expression_collector, generic_names)
    if clear_field_names:
        _clear_field_schema_names(schema)
    return schema


def _typed_fields_family(tp: object) -> _OutputModelFamily | None:
    """Return the family of a class with typed fields that is no Pydantic model, None for anything else.

    Such a class is a dataclass (one of Pydantic is of the Pydantic family), a TypedDict or a msgspec Struct. An
    instance of one is no class, as an instance of a Pydantic model is none.
    """
    if not isinstance(tp, type):
        return None
    if is_dataclass(tp):
        return _OutputModelFamily.PYDANTIC if hasattr(tp, "__pydantic_fields__") else _OutputModelFamily.DATACLASS
    if hasattr(tp, "__required_keys__"):
        return _OutputModelFamily.TYPEDDICT
    if hasattr(tp, "__struct_fields__"):
        return _OutputModelFamily.MSGSPEC
    return None


def _get_type_family(tp: type) -> str:
    """Determine the type family of a class: an enum, a Pydantic model, a class with typed fields or another."""
    if issubclass(tp, PyEnum):
        return _TYPE_FAMILY_ENUM
    if _model_class(tp):
        return _OutputModelFamily.PYDANTIC
    return _typed_fields_family(tp) or _TYPE_FAMILY_OTHER


def _qualified_type_export(nested_type: type) -> str | None:
    """Return the dotted qualname of a nested type when its module exports it only through its owners, else None.

    The static owner path must resolve to the same runtime type.
    """
    if "." not in (qualname := nested_type.__qualname__) or not issubclass(
        type(module := sys.modules.get(nested_type.__module__)), types.ModuleType
    ):
        return None
    namespace = vars(types.ModuleType)["__dict__"].__get__(module)
    if namespace.get(nested_type.__name__) is nested_type:
        return None
    owner_path, _, name = qualname.rpartition(".")
    parent: object = module
    try:
        for owner_name in owner_path.split("."):
            owner = namespace.get(owner_name)
            if not issubclass(type(owner), type) or getattr(parent, owner_name, None) is not owner:
                return None
            parent = owner
            namespace = type.__dict__["__dict__"].__get__(owner)
        return qualname if namespace.get(name) is nested_type and getattr(parent, name, None) is nested_type else None
    except Exception:  # ruff: ignore[catch-exception-or-base-exception]
        # A user attribute hook may reject this optional path while the short export still works.
        return None


def _pydantic_generic_metadata(tp: object) -> dict[str, Any] | None:
    """Read specialization metadata without executing a metaclass attribute hook."""
    if _plain_class(tp):
        metadata = type.__dict__["__dict__"].__get__(tp).get("__pydantic_generic_metadata__")
        if metadata and metadata.get("origin") is not None:
            return metadata
    return None


def _reused_by_identity(
    strategy: InputModelRefStrategy | None, family: _OutputModelFamily | None
) -> Callable[[type], object] | None:
    """Return which classes reuse keeps apart from an equal class: specialized models, by identity all it imports."""
    if not strategy or strategy is InputModelRefStrategy.RegenerateAll:
        return None
    if _MODEL_KEY.get() == "identity":
        return partial(_reuses_type, strategy=strategy, output_family=family)
    reuses_pydantic = strategy is InputModelRefStrategy.ReuseAll or family is _OutputModelFamily.PYDANTIC
    return _pydantic_generic_metadata if reuses_pydantic else None


def _generic_definition_names(definitions: dict[str, type | str] | None) -> dict[type, str] | None:
    """Resolve generic annotation leaves through the same definitions as JSON references."""
    if definitions is None:
        return None
    return {cast("type", model): name for name, model in definitions.items() if _pydantic_generic_metadata(model)}


def _prepare_reused_model_types(
    model: type, strategy: InputModelRefStrategy | None, family: _OutputModelFamily | None
) -> tuple[dict[str, type] | None, dict[str, type | str] | None]:
    """Capture generic definition identities only when referenced types are reused."""
    if not strategy or strategy == InputModelRefStrategy.RegenerateAll:
        return None, None
    visited: set[type] = set()
    nested = _collect_nested_models(model, visited, every_kind=_IMPORTED_TYPES.get() is not None)
    identities = (
        {}
        if (nested and (strategy is InputModelRefStrategy.ReuseAll or _MODEL_KEY.get() == "identity"))
        or (_reused_by_identity(strategy, family) and any(_pydantic_generic_metadata(item) for item in visited))
        else None
    )
    return nested, identities


def _add_reused_definitions(
    nested_models: dict[str, type] | None,
    definition_types: dict[str, type | str] | None,
    *,
    identify: bool = False,
) -> None:
    """Let reuse find the specialized types (and, when identifying, the same-named ones) of the definitions.

    Call it before another schema is generated: that refills ``definition_types``.
    """
    if nested_models is None or definition_types is None:
        return
    nested_models.update(
        (name, cast("type", model)) for name, model in definition_types.items() if _pydantic_generic_metadata(model)
    )
    if identify and (identified_types := _colliding_definition_types(definition_types)):
        nested_models.update(identified_types)


def _identify_reused_definitions(
    nested_models: dict[str, type] | None,
    schema_types: ABCMapping[str, type | str],
    merged_names: AbstractSet[str],
    renames: ABCMapping[str, str] | None = None,
) -> None:
    """Make each definition of the last schema that reuse finds by name the class the generation recorded for it.

    ``schema_types`` holds that class by identity, where the names hold the last class of a name the fields reach. A
    definition that Pydantic merged from distinct classes (``merged_names``) names no one class and keeps the name's.
    A definition renamed by its class (``renames``) is found by its new name.
    """
    if nested_models is not None:
        renames = renames or {}
        nested_models.update(
            (renames.get(name, name), model)
            for name, model in schema_types.items()
            if (name in nested_models or name in renames) and name not in merged_names and isinstance(model, type)
        )


def _reuses_type(
    nested_type: type, strategy: InputModelRefStrategy | None, output_family: _OutputModelFamily | None
) -> bool:
    """Return whether a reuse strategy imports a reached type instead of generating it.

    ReuseForeign reuses enums and the types of the output family, and under --reuse-every-reached-input-model-type
    also a type the Python type of a field names by its import.
    """
    return (
        strategy is InputModelRefStrategy.ReuseAll
        or _get_type_family(nested_type) in {_TYPE_FAMILY_ENUM, output_family}
        or ((imported := _IMPORTED_TYPES.get()) is not None and nested_type in imported)
    )


def _allocate_reused_definitions(
    schema: dict[str, object],
    *,
    definitions: _InputModelDefinitions,
    nested_models: dict[str, type],
    schema_generator: type[GenerateJsonSchema],
    reuses: Callable[[type], bool],
) -> dict[str, object]:
    """Name the imported definitions of one schema of a model and its parents by their class, then identify them.

    Two classes of one name that reuse imports get distinct definition names across the schemas
    (``_InputModelDefinitions``), so equal references name one class and an inherited field is one of the same class.
    A generated definition keeps its name, which is a class name of the output. ``reuses`` says whether reuse imports
    a class (``_reuses_type``).
    """
    merged_names = getattr(schema_generator, "merged_definition_names", frozenset())

    def imported(name: str, model: type | str) -> bool:
        return name in nested_models and isinstance(model, type) and reuses(model)

    schema, renames = definitions.identify(
        schema,
        lambda name, model: (
            name not in merged_names and imported(name, model) and imported(name, definitions.owners.get(name, model))
        ),
    )
    _identify_reused_definitions(nested_models, definitions.current_types, merged_names, renames)
    return schema


def _reused_python_type_expression(tp: object) -> PythonTypeExpr:
    """Retain specialized models and the actual export paths of their arguments."""
    if metadata := _pydantic_generic_metadata(tp):
        return PythonTypeSubscript(
            _reused_python_type_expression(metadata["origin"]),
            tuple(_reused_python_type_expression(argument) for argument in metadata["args"]),
        )
    expression = _runtime_python_type_expr(tp)
    if isinstance(tp, type) and isinstance(expression, PythonTypeRuntimeSymbol):
        parts = tuple(qualname.split(".")) if (qualname := _qualified_type_export(tp)) else (tp.__name__,)
        return PythonTypeRuntimeSymbol(tp.__module__, parts)
    replacements: dict[PythonTypeExpr, PythonTypeExpr] = {}
    arguments = _annotation_nodes(tp)
    next(arguments)  # the type itself
    for argument, _ in arguments:
        # Of two arguments that are spelled alike, the one written first gives the replacement.
        if isinstance(argument, type):
            replacements.setdefault(_runtime_python_type_expr(argument), _reused_python_type_expression(argument))
        elif isinstance(argument, PyEnum):
            owner = _reused_python_type_expression(type(argument))
            if not isinstance(owner, PythonTypeRuntimeSymbol):
                msg = (
                    f"Cannot safely reuse enum member {stable_repr(argument)}: no importable type expression. Use "
                    "regenerate-all."
                )
                raise Error(msg)
            replacements.setdefault(
                PythonTypeOpaqueText(str(argument)),
                PythonTypeRuntimeSymbol(owner.module, (*owner.qualname_parts, argument.name)),
            )
    return rewrite_python_type_expr(expression, lambda item: replacements.get(item, item))


def _has_annotated_generic_argument(tp: object) -> bool:
    """Detect arguments whose metadata cannot be reconstructed by the type serializer."""
    if get_origin(tp) is Annotated:
        return True
    metadata = _pydantic_generic_metadata(tp)
    return any(_has_annotated_generic_argument(arg) for arg in (metadata["args"] if metadata else get_args(tp)))


def _native_generic_field_paths(models: Sequence[type]) -> dict[type, dict[str, Any]]:
    """Capture only observed native model_fields paths, retaining exact specialization identity.

    A path is what generated code evaluates, so a class is read as that code reads it: by its raw annotations. The
    first path found stays: a class's own fields are read before those of the classes they name, the fields in their
    order and each field from its last argument to its first (row legacy-native-path-last-argument-first), and of
    the classes a class names the one found last is read first.
    """
    paths: dict[type, dict[str, Any]] = {}

    def visit(item: tuple[type, dict[str, Any]]) -> list[tuple[type, dict[str, Any]]]:
        model, path = item
        found: list[tuple[type, dict[str, Any]]] = []
        pydantic = _pydantic_fields(model) is not None
        for name, field_annotation in _model_field_annotations(model, raw=True).items():
            for annotation, indexes in reversed(tuple(_annotation_nodes(field_annotation))):
                if _plain_class(annotation):
                    field_path = {
                        **path,
                        "fields": [*path["fields"], {"name": name, "arguments": indexes, "pydantic": pydantic}],
                    }
                    if _pydantic_generic_metadata(annotation):
                        paths.setdefault(annotation, field_path)
                    found.append((annotation, field_path))
        return found

    reach(
        [
            (model, {"module": symbol.module, "qualname": ".".join(symbol.qualname_parts), "fields": []})
            for model in models
            if (symbol := _exported_runtime_symbol(model, [model.__module__])) is not None
        ],
        visit,
        key=itemgetter(0),
    )
    return paths


def _exported_runtime_symbol(tp: object, modules: list[str]) -> PythonTypeRuntimeSymbol | None:
    """Find a module export whose actual attribute access retains the supplied object."""
    for module_name in modules:
        module = sys.modules.get(module_name)
        if issubclass(type(module), types.ModuleType):
            for name, value in vars(module).items():
                if value is tp and name.isidentifier():
                    try:
                        exported = getattr(module, name)
                    except Exception:  # ruff: ignore[catch-exception-or-base-exception]
                        # A module hook can refuse an otherwise visible static export.
                        exported = None
                    if exported is tp:
                        return PythonTypeRuntimeSymbol(module_name, (name,))
    if _plain_class(tp) and (qualname := _qualified_type_export(tp)):
        return PythonTypeRuntimeSymbol(tp.__module__, tuple(qualname.split(".")))
    return None


def _exported_generic_expression(  # ruff: ignore[too-many-return-statements]
    tp: object, modules: list[str] | None
) -> PythonTypeExpr | None:
    """Try symbolic reuse, deferring metadata alias lookup until native paths are tried."""
    if not _has_annotated_generic_argument(tp):
        try:
            return _reused_python_type_expression(tp)
        except Error:
            return _exported_runtime_symbol(tp, modules) if modules is not None else None
    if modules is None:
        return None
    if exported := _exported_runtime_symbol(tp, modules):
        return exported
    if get_origin(tp) is Annotated:
        return None
    metadata = _pydantic_generic_metadata(tp)
    expression = _runtime_python_type_expr(tp) if metadata is None else None
    arguments = tuple(
        _exported_generic_expression(argument, modules) for argument in (metadata["args"] if metadata else get_args(tp))
    )
    if (resolved := all_or_none(arguments)) is None:
        return None
    if metadata:
        return PythonTypeSubscript(_reused_python_type_expression(metadata["origin"]), resolved)
    if isinstance(expression, PythonTypeUnion):
        return PythonTypeUnion(resolved)
    return PythonTypeSubscript(cast("PythonTypeSubscript", expression).base, resolved)


def _reused_definition(module: str, name: str, **fields: Any) -> dict[str, Any]:
    """Return the definition that reuses an importable type: its module and name, then how to locate or spell it."""
    return {"x-python-import": BuiltPythonImport(module=module, name=name, **fields)}


def _reused_generic_definition(
    origin: type,
    expression_collector: PythonTypeExpressionCollector | None,
    expression: PythonTypeExpr,
) -> dict[str, Any]:
    """Transport generic syntax and exact runtime leaves through the existing IR."""
    symbols: dict[str, dict[str, str]] = {}

    def remember_symbol(item: PythonTypeExpr) -> PythonTypeExpr:
        if isinstance(item, PythonTypeRuntimeSymbol) and len(item.qualname_parts) > 1:
            symbols[render_python_type_expr(item)] = {"module": item.module, "qualname": ".".join(item.qualname_parts)}
        return item

    rewrite_python_type_expr(expression, remember_symbol)
    return _reused_definition(
        origin.__module__,
        origin.__name__,
        **{"x-python-type": _transport_python_type_expr(expression, expression_collector), "symbols": symbols},
    )


def _filter_defs_by_strategy(  # ruff: ignore[too-many-positional-parameters]
    schema: dict[str, Any],
    nested_models: dict[str, type],
    output_family: _OutputModelFamily | None,
    strategy: InputModelRefStrategy,
    expression_collector: PythonTypeExpressionCollector | None = None,
    model_classes: Sequence[type] | None = None,
) -> dict[str, Any]:
    """Filter $defs of a reuse strategy, marking reused types with x-python-import.

    Only ReuseForeign reads the output family; it reuses enums and the types of that family, and under
    --reuse-every-reached-input-model-type also a type the Python type of a field names by its import, of which the
    output would otherwise hold an unused copy.
    """
    if "$defs" not in schema:
        return schema

    new_defs: dict[str, Any] = {}
    native_paths = None

    for def_name, def_schema in schema["$defs"].items():
        if def_name not in nested_models:
            new_defs[def_name] = def_schema
            continue

        nested_type = nested_models[def_name]

        if _reuses_type(nested_type, strategy, output_family):
            if metadata := _pydantic_generic_metadata(nested_type):
                if (expression := _exported_generic_expression(nested_type, None)) is None:
                    if native_paths is None:
                        native_paths = _native_generic_field_paths(model_classes or list(nested_models.values()))
                    if path := native_paths.get(nested_type):
                        new_defs[def_name] = _reused_definition(
                            path["module"], path["qualname"].split(".")[0], **{"native-field": path}
                        )
                        continue
                    modules = list(
                        dict.fromkeys([
                            metadata["origin"].__module__,
                            nested_type.__module__,
                            *(model.__module__ for model in model_classes or ()),
                        ])
                    )
                    expression = _exported_generic_expression(nested_type, modules)
                    if expression is None:
                        # Keep this definition and its references on the legacy schema path.
                        # Unreachable Python validators cannot be recovered from JSON Schema.
                        new_defs[def_name] = def_schema
                        continue
                new_defs[def_name] = _reused_generic_definition(metadata["origin"], expression_collector, expression)
                continue
            qualname = _qualified_type_export(nested_type)
            new_defs[def_name] = _reused_definition(
                nested_type.__module__, nested_type.__name__, **({"qualname": qualname} if qualname else {})
            )
        else:
            new_defs[def_name] = def_schema

    return {**schema, "$defs": new_defs}


_CONFIG_MODULE_MODELS = (
    frozenset({"GenerateConfig", "ParserConfig", "ParseConfig"}),
    ("DataModel", "DataModelFieldBase", "DataTypeManager", "StrictTypes", "UnionMode"),
)
_CONFIG_MODEL_NAMES: dict[str, tuple[frozenset[str], tuple[str, ...]]] = {
    "datamodel_code_generator.config": _CONFIG_MODULE_MODELS,
    "config": _CONFIG_MODULE_MODELS,
    "datamodel_code_generator.__main__": (frozenset({"Config"}), ("UnionMode", "StrictTypes")),
}
"""The deferred config models of each module and the config type names they are rebuilt with."""


def _try_rebuild_model(obj: type) -> None:
    """Try to rebuild a Pydantic model, handling config models specially."""
    classes, names = _CONFIG_MODEL_NAMES.get(getattr(obj, "__module__", ""), (frozenset(), ()))
    if getattr(obj, "__name__", "") in classes:
        from datamodel_code_generator.config import _config_types_namespace, _rebuild_config_model  # noqa: PLC0415

        _rebuild_config_model(obj, _config_types_namespace(*names))  # ty: ignore[invalid-argument-type]
    else:
        obj.model_rebuild()  # ty: ignore[missing-attribute]


class _PythonTypedSchema(NamedTuple):
    """The JSON Schema of a root class and the definitions Pydantic merged from distinct types while writing it."""

    schema: dict[str, Any]
    merged_names: frozenset[str]


def _model_schema_with_python_types(
    model: type,
    schema_generator: type[GenerateJsonSchema],
    expression_collector: PythonTypeExpressionCollector | None,
    generic_definitions: dict[str, type | str] | None,
    schema_types: dict[str, type | str],
) -> _PythonTypedSchema:
    """Generate the JSON Schema of a root class and add the Python types it cannot express.

    ``schema_generator`` is the input-model generator. A Pydantic model takes it, and so does a dataclass or TypedDict
    on the reuse path (``generic_definitions``), which keeps the forms it was released with
    (``_add_python_type_for_unserializable``). Any other dataclass or TypedDict takes Pydantic's standard generator, as
    released, and only a root that generator cannot write, which never generated, takes ``schema_generator``: the
    generation of a Pydantic model (row legacy-typed-root-standard-schema). Under
    ``--keep-typed-input-model-root-python-types`` (``_KEEP_TYPED_ROOT_PYTHON_TYPES``) every dataclass or TypedDict
    root takes ``schema_generator`` and keeps the Python types of a Pydantic model root on either path. The result
    names the definitions Pydantic merged from distinct types in the generation that wrote the schema.
    """
    if _model_class(model):
        write_schema = model.model_json_schema
    else:
        from pydantic import TypeAdapter  # noqa: PLC0415

        write_schema = TypeAdapter(model).json_schema
    generator, schema = schema_generator, None
    released_typed_root = not _model_class(model) and not _KEEP_TYPED_ROOT_PYTHON_TYPES.get()
    if generic_definitions is None and released_typed_root:
        standard = _get_input_model_json_schema_class(schema_types, use_standard_schema=True)
        try:
            schema = write_schema(schema_generator=standard)
        except PydanticInvalidForJsonSchema:
            schema_types.clear()
        else:
            generator = standard
    if schema is None:
        schema = _add_python_type_for_unserializable(
            write_schema(schema_generator=schema_generator),
            model,
            schema_types,
            expression_collector,
            released_typed_root_forms=generic_definitions is not None and released_typed_root,
        )
    return _PythonTypedSchema(
        _add_python_type_info(
            schema,
            model,
            expression_collector,
            generic_definitions,
            schema_types,
            clear_field_names=getattr(generator, "has_field_schema_owners", False),
        ),
        frozenset(getattr(generator, "merged_definition_names", frozenset())),
    )


def _get_base_model_parents(model_class: type) -> list[type[BaseModel]]:
    """Get parent classes that are BaseModel subclasses (excluding BaseModel itself)."""
    return [p for p in model_class.__bases__ if _model_class(p) and p is not BaseModel]


def _partition_inherited_fields(
    schema: dict[str, object],
    model_class: type[BaseModel],
    parent_fields: dict[str, Any],
    parent: _ParentSchema,
    released_schema: dict[str, object],
) -> tuple[dict[str, object], list[str], dict[str, str]]:
    """Keep effective replacements separate from unchanged inherited properties.

    ``released_schema`` and the last item of ``parent`` are the schemas of the model and of the parent as 0.100.0
    named their definitions, before reuse named them by class (``_allocate_reused_definitions``). A field they name by
    different definitions, which Pydantic does where the model reaches another class of the name, stays redeclared as
    in 0.100.0, so the module reaches the classes in the same order and binds each plain import name to the same class.
    """
    _, parent_properties, parent_required, released_parent_schema = parent
    original_props, released_props, released_parent_props = (
        cast("dict[str, object]", properties.get("properties", {}))
        for properties in (schema, released_schema, released_parent_schema)
    )
    original_required = cast("list[str]", schema.get("required", []))
    required_names = frozenset(original_required)
    inherited_names: set[str] = set()
    overrides: dict[str, str] = {}
    for field_name, parent_field in parent_fields.items():
        child_field = model_class.model_fields.get(field_name, parent_field)
        parent_wire = _input_model_field_wire_name(field_name, parent_field)
        child_wire = _input_model_field_wire_name(field_name, child_field)
        if child_wire in original_props and (
            parent_wire != child_wire
            or original_props[child_wire] != parent_properties.get(parent_wire)
            or released_props.get(child_wire) != released_parent_props.get(parent_wire)
            or (child_wire in required_names) != (parent_wire in parent_required)
        ):
            overrides[child_wire] = parent_wire
        else:
            inherited_names.add(child_wire)
    inherited_names -= overrides.keys()
    return (
        {k: v for k, v in original_props.items() if k not in inherited_names},
        [name for name in original_required if name not in inherited_names],
        overrides,
    )


def _transform_single_model_to_inheritance(  # noqa: PLR0917
    schema: dict[str, object],
    model_class: type[BaseModel],
    schema_generator: type[GenerateJsonSchema],
    processed_parents: dict[type[BaseModel], _ParentSchema] | None = None,
    expression_collector: PythonTypeExpressionCollector | None = None,
    definitions: _InputModelDefinitions | None = None,
    generic_definitions: dict[str, type | str] | None = None,
    *,
    schema_types: dict[str, type | str],
    identify_definitions: Callable[[dict[str, object]], dict[str, object]] | None = None,
    released_schema: dict[str, object] | None = None,
) -> dict[str, object]:
    """Transform a single model's schema to use allOf inheritance structure.

    ``identify_definitions`` names the definitions of each parent's schema as the root's are named;
    ``released_schema`` is ``schema`` before that (``_partition_inherited_fields``), ``schema`` when it is not given.
    By identity a schema without properties, the ``$ref`` to the definition of a recursive root, is returned as it is.
    """
    if getattr(model_class, "__pydantic_root_model__", False) or (
        _MODEL_KEY.get() == "identity" and "properties" not in schema
    ):
        return schema
    if processed_parents is None:
        processed_parents = {}

    direct_parents = _get_base_model_parents(model_class)

    if not direct_parents:
        return schema

    parent = direct_parents[0]
    parent_name = definitions.name(parent.__name__, parent) if definitions is not None else parent.__name__

    defs = dict(cast("dict[str, object]", schema.get("$defs", {})))

    if parent not in processed_parents:
        _try_rebuild_model(parent)
        parent_schema = _model_schema_with_python_types(
            parent, schema_generator, expression_collector, generic_definitions, schema_types
        ).schema
        released_parent_schema = parent_schema
        if identify_definitions is not None:
            parent_schema = identify_definitions(parent_schema)
        if definitions is not None:
            parent_schema = released_parent_schema = definitions.normalize(parent_schema, parent)
        parent_properties = cast("dict[str, object]", parent_schema.get("properties", {}))
        parent_required = frozenset(cast("list[str]", parent_schema.get("required", [])))
        parent_schema = _transform_single_model_to_inheritance(
            parent_schema,
            parent,
            schema_generator,
            processed_parents,
            expression_collector,
            definitions,
            generic_definitions,
            schema_types=schema_types,
            identify_definitions=identify_definitions,
            released_schema=released_parent_schema,
        )
        processed_parents[parent] = parent_schema, parent_properties, parent_required, released_parent_schema
    parent_schema = processed_parents[parent][0]

    if "$defs" in parent_schema:
        parent_defs = cast("dict[str, object]", parent_schema["$defs"])
        defs.update(parent_defs)

    parent_def = {k: v for k, v in parent_schema.items() if k != "$defs"}
    parent_def["x-is-base-class"] = True
    defs[parent_name] = parent_def

    child_props, child_required, overrides = _partition_inherited_fields(
        schema,
        model_class,
        parent.model_fields,
        processed_parents[parent],
        schema if released_schema is None else released_schema,
    )

    new_schema: dict[str, object] = {"$defs": defs, "allOf": [{"$ref": definition_ref("$defs", parent_name)}]}
    if child_props:
        new_schema["properties"] = child_props
    if child_required:
        new_schema["required"] = child_required
    new_schema["title"] = schema.get("title")
    new_schema["type"] = "object"
    if overrides:
        new_schema["allOf"] = PythonModelBases(definition_ref("$defs", parent_name), overrides)

    new_schema.update({
        key: value
        for key, value in schema.items()
        if key not in {"$defs", "properties", "required", "title", "type", "allOf"}
    })

    return new_schema


class _InputModelDefinitions:
    """Allocate merged definition names by runtime identity, preserving ordinary names."""

    def __init__(self, models: Sequence[type], current_types: dict[str, type | str] | None = None) -> None:
        self.current_types: dict[str, type | str] = {} if current_types is None else current_types
        self.nested_types: dict[str, type] = {}
        self.names: dict[type | str, str] = {}
        self.owners: dict[str, type | str] = {}
        self.next_positions: dict[str, int] | None = None
        self.reserved = {model.__name__ for model in models}
        for model in models:
            self.reserved.update(_collect_nested_models(model))
            self.reserved.update(parent.__name__ for parent in model.__mro__)

    def name(self, proposed: str, model: type | str) -> str:
        if name := self.names.get(model):
            return name
        name = proposed
        if name in self.owners:
            if self.next_positions is None:
                self.next_positions = {}
            name, position = first_free(
                proposed,
                lambda name: name in self.owners or name in self.reserved,
                "underscore-from-2",
                start=self.next_positions.get(proposed, 1),
            )
            # Owners and reservations only grow, so earlier suffixes stay occupied.
            self.next_positions[proposed] = position + 1
        self.names[model] = name
        self.owners[name] = model
        return name

    def identify(
        self, schema: dict[str, object], allocates: Callable[[str, type | str], bool] | None = None
    ) -> tuple[dict[str, object], dict[str, str]]:
        """Name the definitions of a schema by their runtime type and rewrite the references of the renamed ones.

        ``allocates`` picks the definitions named so (all by default); the others keep their name. Returns the schema
        and the renames.
        """
        if not (isinstance(defs := schema.get("$defs"), dict) and defs):
            return schema, {}
        self.reserved.update(defs)
        renames: dict[str, str] = {}
        for old_name in defs:
            if (model := self.current_types.get(old_name)) and (allocates is None or allocates(old_name, model)):
                name = self.name(old_name, model)
                if (
                    isinstance(model, type)
                    and (model.__name__.isidentifier() or _pydantic_generic_metadata(model))
                    and _get_type_family(model) != _TYPE_FAMILY_OTHER
                ):
                    self.nested_types[name] = model
                if old_name != name:
                    renames[old_name] = name
        if renames:
            # Only schema positions contain references: defaults/examples are user data.

            rewritten = _rewrite_schema_refs(schema, renames, set())
            rewritten["$defs"] = {renames.get(name, name): value for name, value in rewritten["$defs"].items()}
            return rewritten, renames
        return schema, renames

    def normalize(self, schema: dict[str, Any], model_class: type) -> dict[str, Any]:
        if not schema.get("$defs"):
            return schema
        schema, _ = self.identify(schema)
        if "$ref" in schema or "allOf" in schema:
            name = self.name(model_class.__name__, model_class)
            root_ref = {"$ref": definition_ref("$defs", name)}
            wrapper = {key: value for key, value in schema.items() if key != "$defs"}
            if wrapper in (root_ref, {"allOf": [root_ref]}) and isinstance(defs := schema["$defs"], dict):
                # A recursive root's wrapper must not overwrite its real definition.
                schema = {**defs[name], "$defs": defs}
        return schema


def _root_definitions(
    root: type,
    schema: dict[str, object],
    schema_types: dict[str, type | str],
    reuses: Callable[[type], object] | None,
    output_model_type: DataModelType | None,
) -> tuple[_InputModelDefinitions | None, dict[str, object]]:
    """Name the definitions of one root by their class under --read-input-models-by-identity, its name kept for it.

    A root that reuse imports and that extends a model of its name is written on its import: both keep their validators.
    """
    if _MODEL_KEY.get() == "legacy-input-model-classes-by-name":
        return None, schema
    definitions = _InputModelDefinitions([root], schema_types)
    name = definitions.name(root.__name__, root)
    schema, _ = definitions.identify(schema)
    _add_reused_definitions(definitions.nested_types, definitions.owners, identify=True)
    if (
        reuses
        and reuses(root)
        and not getattr(root, "__pydantic_root_model__", False)
        and any(_model_class(base) and base.__name__ == name for base in root.__mro__[1:])
    ):
        written = {key: schema[key] for key in ("title", "description") if key in schema}
        kind = {"type": "object"} if _extends_pydantic_model(output_model_type) else {}
        schema = {**written, **kind, "$defs": {name: {}}, "allOf": [{"$ref": definition_ref("$defs", name)}]}
    return definitions, schema


def load_model_schema(
    input_models: list[str],
    input_file_type: InputFileType,
    ref_strategy: InputModelRefStrategy | None = None,
    output_model_type: DataModelType | None = None,
    *,
    read_dataclass_fields_by_alias: bool = False,
    reuse_every_reached_type: bool = False,
) -> dict[str, object]:
    """Load and merge schemas from 'module.path:ObjectName' import paths with inheritance support.

    Several import paths merge into one schema whose anyOf references every root model.
    ``read_dataclass_fields_by_alias`` gives an aliased field of a Pydantic dataclass its Python type too.
    ``reuse_every_reached_type`` makes a reuse strategy reach types through the fields of every model kind and reuse a
    type the Python type of a field names by its import instead of writing a copy of it.
    """
    return _load_model_schema_isolated(
        input_models,
        input_file_type,
        ref_strategy,
        output_model_type,
        read_dataclass_fields_by_alias=read_dataclass_fields_by_alias,
        reuse_every_reached_type=reuse_every_reached_type,
    )


def _load_model_schema_with_python_type_expressions(
    input_models: list[str],
    input_file_type: InputFileType,
    ref_strategy: InputModelRefStrategy | None = None,
    output_model_type: DataModelType | None = None,
    *,
    read_dataclass_fields_by_alias: bool = False,
    reuse_every_reached_type: bool = False,
    keep_typed_root_python_types: bool = False,
    read_models_by_identity: bool = False,
) -> LoadedInputModelSchema:
    """Load the CLI-only schema transport without rendering runtime expressions."""
    expression_collector = PythonTypeExpressionCollector()
    schema = _load_model_schema_isolated(
        input_models,
        input_file_type,
        ref_strategy,
        output_model_type,
        expression_collector,
        read_dataclass_fields_by_alias=read_dataclass_fields_by_alias,
        reuse_every_reached_type=reuse_every_reached_type,
        keep_typed_root_python_types=keep_typed_root_python_types,
        read_models_by_identity=read_models_by_identity,
    )
    return expression_collector.loaded_schema(schema)


def _load_config_input_model(config: Any) -> LoadedInputModelSchema:
    """Load the ``--input-model`` schema of a command-line configuration, with the settings that change how it loads.

    An error loading it is a ``datamodel_code_generator.Error``.
    """
    try:
        return _load_model_schema_with_python_type_expressions(
            config.input_model,
            config.input_file_type,
            config.input_model_ref_strategy,
            config.output_model_type,
            read_dataclass_fields_by_alias=config.read_input_model_dataclass_fields_by_alias,
            reuse_every_reached_type=config.reuse_every_reached_input_model_type,
            keep_typed_root_python_types=config.keep_typed_input_model_root_python_types,
            read_models_by_identity=config.read_input_models_by_identity,
        )
    except Error as e:
        raise GenerationError(str(e)) from e


def _load_model_schema(  # noqa: PLR0914
    input_models: list[str],
    input_file_type: InputFileType,
    ref_strategy: InputModelRefStrategy | None,
    output_model_type: DataModelType | None,
    expression_collector: PythonTypeExpressionCollector | None = None,
) -> dict[str, object]:
    if len(input_models) == 1:
        return _load_single_model_schema(
            input_models[0],
            input_file_type,
            ref_strategy,
            output_model_type,
            expression_collector,
        )

    foreign = ref_strategy is InputModelRefStrategy.ReuseForeign
    output_family = _get_output_model_family(output_model_type) if foreign else None
    model_classes: list[type[BaseModel]] = []
    loaded_modules: dict[str, types.ModuleType] = {}
    path_module_states: list[_ModuleRestoreState] = []

    try:
        for input_model in input_models:
            _, obj = _load_input_model_object(input_model, loaded_modules, path_module_states)
            if not _model_class(obj):
                msg = f"Multiple --input-model only supports Pydantic v2 BaseModel classes, got {type(obj).__name__}"
                raise Error(msg)
            model_classes.append(obj)

        _require_json_schema_input(input_file_type, "Pydantic models")
        for model_class in model_classes:
            _try_rebuild_model(model_class)
        definitions = _InputModelDefinitions(model_classes)
        schema_generator = _get_input_model_json_schema_class(
            definitions.current_types,
            preserve_type_identity=ref_strategy is InputModelRefStrategy.ReuseAll,
            keeps_identity=_reused_by_identity(ref_strategy, output_family),
            several_roots=True,
        )
        generic_definitions = definitions.current_types if _reused_by_identity(ref_strategy, output_family) else None
        merged_defs: dict[str, object] = {}
        root_refs: list[dict[str, str]] = []
        processed_parents: dict[type[BaseModel], _ParentSchema] = {}

        for model_class in model_classes:
            schema = _model_schema_with_python_types(
                model_class, schema_generator, expression_collector, generic_definitions, definitions.current_types
            ).schema
            schema = definitions.normalize(schema, model_class)
            model_name = definitions.name(model_class.__name__, model_class)

            schema = _transform_single_model_to_inheritance(
                schema,
                model_class,
                schema_generator,
                processed_parents,
                expression_collector,
                definitions,
                generic_definitions,
                schema_types=definitions.current_types,
            )

            if "$defs" in schema:
                schema_defs = cast("dict[str, object]", schema["$defs"])
                for k, v in schema_defs.items():
                    if k not in merged_defs or (
                        _is_input_model_base_schema(v) and not _is_input_model_base_schema(merged_defs[k])
                    ):
                        merged_defs[k] = v

            model_def = {k: v for k, v in schema.items() if k != "$defs"}
            merged_defs[model_name] = model_def

            root_refs.append({"$ref": definition_ref("$defs", model_name)})

        final_schema: dict[str, object] = {"$defs": merged_defs, "anyOf": root_refs}

        if ref_strategy and ref_strategy != InputModelRefStrategy.RegenerateAll:
            final_schema = _filter_defs_by_strategy(
                final_schema, definitions.nested_types, output_family, ref_strategy, expression_collector, model_classes
            )

        return final_schema
    finally:
        for state in reversed(path_module_states):
            _restore_path_module(state)


def _load_single_model_schema(
    input_model: str,
    input_file_type: InputFileType,
    ref_strategy: InputModelRefStrategy | None,
    output_model_type: DataModelType | None,
    expression_collector: PythonTypeExpressionCollector | None = None,
) -> dict[str, object]:
    """Load the schema of one dict, Pydantic model, dataclass or TypedDict import path."""
    path_module_states: list[_ModuleRestoreState] = []
    try:
        qualname, obj = _load_input_model_object(input_model, {}, path_module_states)

        if isinstance(obj, dict):
            if input_file_type == InputFileType.Auto:
                msg = "--input-file-type is required when --input-model points to a dict"
                raise Error(msg)
            if expression_collector is None:
                return obj
            # Dict schemas contain no runtime IR. Preserve the former CLI JSON
            # round trip exactly: it both isolates module state and performs
            # JSON key coercion/validation before parser construction.

            return cast("dict[str, object]", json.loads(json.dumps(obj)))

        model = cast("type", obj)
        output_family = (
            _get_output_model_family(output_model_type) if ref_strategy is InputModelRefStrategy.ReuseForeign else None
        )
        reuses = _reused_by_identity(ref_strategy, output_family)
        if is_model := _model_class(obj):
            _require_json_schema_input(input_file_type, "a Pydantic model")
            _try_rebuild_model(obj)
        elif _typed_fields_family(obj) not in {None, _OutputModelFamily.MSGSPEC}:
            _require_json_schema_input(input_file_type, "a dataclass or TypedDict")
        else:
            msg = (
                f"{stable_repr(qualname)} is not a supported type. "
                "Supported: dict, Pydantic v2 BaseModel, dataclass, TypedDict"
            )
            raise Error(msg)
        nested_models, definition_types = _prepare_reused_model_types(model, ref_strategy, output_family)
        schema_types = definition_types if definition_types is not None else {}
        schema_generator = _get_input_model_json_schema_class(
            schema_types,
            preserve_type_identity=is_model and ref_strategy is InputModelRefStrategy.ReuseAll,
            keeps_identity=reuses if is_model or definition_types is not None else None,
        )
        schema, merged_names = _model_schema_with_python_types(
            model, schema_generator, expression_collector, definition_types, schema_types
        )
        _add_reused_definitions(nested_models, definition_types, identify=is_model)
        if not is_model:
            _identify_reused_definitions(nested_models, schema_types, merged_names)
        definitions, schema = _root_definitions(model, schema, schema_types, reuses, output_model_type)
        if _model_class(obj):
            identify_definitions = (
                None
                if nested_models is None or definitions
                else partial(
                    _allocate_reused_definitions,
                    definitions=_InputModelDefinitions([obj], schema_types),
                    nested_models=nested_models,
                    schema_generator=schema_generator,
                    reuses=partial(_reuses_type, strategy=ref_strategy, output_family=output_family),
                )
            )
            schema = _transform_single_model_to_inheritance(
                identify_definitions(schema) if identify_definitions else schema,
                obj,
                schema_generator,
                expression_collector=expression_collector,
                definitions=definitions,
                generic_definitions=definition_types,
                schema_types=schema_types,
                identify_definitions=identify_definitions,
                released_schema=schema,
            )

        if ref_strategy and nested_models is not None:
            nested_models = definitions.nested_types if definitions else nested_models
            if getattr(obj, "__name__", None) in cast("dict[str, object]", schema.get("$defs", {})):
                nested_models[model.__name__] = model
            schema = _filter_defs_by_strategy(
                schema, nested_models, output_family, ref_strategy, expression_collector, [model]
            )
        return schema
    finally:
        for state in path_module_states:
            _restore_path_module(state)
