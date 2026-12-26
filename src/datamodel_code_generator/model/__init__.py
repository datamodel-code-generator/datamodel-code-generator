"""Model generation module.

Provides factory functions and classes for generating different output formats
(Pydantic, dataclasses, TypedDict, msgspec) based on configuration.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Final, Literal, NamedTuple, TypeAlias

from datamodel_code_generator._format_types import NEWEST_TARGET as NEWEST_TARGET
from datamodel_code_generator._format_types import PythonVersion as PythonVersion
from datamodel_code_generator._option_rules import implied_options as implied_options
from datamodel_code_generator._requirements import pydantic_target_meets as pydantic_target_meets
from datamodel_code_generator._requirements import python_target_meets as python_target_meets
from datamodel_code_generator.enums import _PYDANTIC_MODEL_TYPES, DataModelType

from .base import UNDEFINED, ConstraintsBase, DataModel, DataModelFieldBase, _rebuild_model_with_datamodel_namespace

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from datamodel_code_generator.enums import TargetPydanticVersion
    from datamodel_code_generator.types import DataTypeManager as DataTypeManagerABC

try:
    DEFAULT_TARGET_PYTHON_VERSION = PythonVersion(f"{sys.version_info.major}.{sys.version_info.minor}")
except ValueError:
    DEFAULT_TARGET_PYTHON_VERSION = NEWEST_TARGET


class DataModelSet(NamedTuple):
    """Collection of model types needed for a specific output format."""

    data_model: type[DataModel]
    root_model: type[DataModel]
    field_model: type[DataModelFieldBase]
    data_type_manager: type[DataTypeManagerABC]
    dump_resolve_reference_action: Callable[[Iterable[str]], str] | None
    scalar_model: type[DataModel]
    union_model: type[DataModel]
    known_third_party: list[str] | None = None


def get_data_model_types(  # noqa: PLR0912, PLR0917
    data_model_type: DataModelType,
    target_python_version: PythonVersion = DEFAULT_TARGET_PYTHON_VERSION,
    use_type_alias: bool = False,  # noqa: FBT001, FBT002
    use_root_model_type_alias: bool = False,  # noqa: FBT001, FBT002
    include_graphql_models: bool = True,  # noqa: FBT001, FBT002
    use_type_alias_type: bool = False,  # noqa: FBT001, FBT002
    target_pydantic_version: TargetPydanticVersion | None = None,
) -> DataModelSet:
    """Get the model types for the output format, target Python version, and target Pydantic version."""

    def get_auxiliary_model_types() -> tuple[type[DataModel], type[DataModel], type[DataModel]]:
        from . import scalar, type_alias, union  # noqa: PLC0415

        if python_target_meets("python.type_statement", target_python_version.version_key):
            return type_alias.TypeStatement, scalar.DataTypeScalarTypeStatement, union.DataTypeUnionTypeStatement
        if use_type_alias_type or data_model_type in _PYDANTIC_MODEL_TYPES:
            return type_alias.TypeAliasTypeBackport, scalar.DataTypeScalarTypeBackport, union.DataTypeUnionTypeBackport
        return type_alias.TypeAlias, scalar.DataTypeScalar, union.DataTypeUnion

    def aliased_model_set(
        data_model: type[DataModel],
        field_model: type[DataModelFieldBase],
        data_type_manager: type[DataTypeManagerABC],
        *,
        root_model: type[DataModel] | None = None,
        known_third_party: list[str] | None = None,
    ) -> DataModelSet:
        type_alias_class, scalar_class, union_class = get_auxiliary_model_types()
        return DataModelSet(
            data_model=data_model,
            root_model=type_alias_class if root_model is None else root_model,
            field_model=field_model,
            data_type_manager=data_type_manager,
            dump_resolve_reference_action=None,
            scalar_model=scalar_class,
            union_model=union_class,
            known_third_party=known_third_party,
        )

    match data_model_type:
        case DataModelType.PydanticV2BaseModel:
            from . import pydantic_v2  # noqa: PLC0415

            uses_alias = use_type_alias or "use_type_alias" in implied_options({
                "use_type_alias_type": use_type_alias_type
            })
            root_model_class: type[DataModel]
            if uses_alias or include_graphql_models or use_root_model_type_alias:
                type_alias_class, scalar_class, union_class = get_auxiliary_model_types()
                if uses_alias:
                    root_model_class = type_alias_class
                elif use_root_model_type_alias:
                    root_model_class = pydantic_v2.RootModelTypeAlias
                else:
                    root_model_class = pydantic_v2.RootModel
            else:
                scalar_class = union_class = root_model_class = pydantic_v2.RootModel
            return DataModelSet(
                data_model=pydantic_v2.BaseModel,
                root_model=root_model_class,
                field_model=pydantic_v2.DataModelField,
                data_type_manager=pydantic_v2.DataTypeManager,
                dump_resolve_reference_action=pydantic_v2.dump_resolve_reference_action,
                scalar_model=scalar_class,
                union_model=union_class,
            )
        case DataModelType.PydanticV2Dataclass:
            from . import pydantic_v2  # noqa: PLC0415
            from .pydantic_v2 import dataclass as pydantic_v2_dataclass  # noqa: PLC0415

            compatible_alias: type[DataModel] | None = None
            if not pydantic_target_meets("pydantic.model_type_alias", target_pydantic_version):
                from .pydantic_v2.type_alias import TypeAlias as CompatibleTypeAlias  # noqa: PLC0415

                compatible_alias = CompatibleTypeAlias
            return aliased_model_set(
                pydantic_v2_dataclass.DataClass,
                pydantic_v2_dataclass.DataModelField
                if pydantic_target_meets("pydantic.dataclass_alias", target_pydantic_version)
                else pydantic_v2_dataclass.DataModelFieldBackport,
                pydantic_v2.DataTypeManager,
                root_model=compatible_alias,
            )
        case DataModelType.DataclassesDataclass:
            from . import dataclass  # noqa: PLC0415

            return aliased_model_set(dataclass.DataClass, dataclass.DataModelField, dataclass.DataTypeManager)
        case DataModelType.TypingTypedDict:
            from . import typed_dict  # noqa: PLC0415
            from .types import DataTypeManager  # noqa: PLC0415

            if python_target_meets("python.typed_dict_read_only", target_python_version.version_key):
                typed_dict_field_model: type[DataModelFieldBase] = typed_dict.DataModelField
            elif python_target_meets("python.typed_dict_not_required", target_python_version.version_key):
                typed_dict_field_model = typed_dict.DataModelFieldReadOnlyBackport
            else:
                typed_dict_field_model = typed_dict.DataModelFieldBackport
            return aliased_model_set(typed_dict.TypedDict, typed_dict_field_model, DataTypeManager)
        case DataModelType.MsgspecStruct:
            from . import msgspec  # noqa: PLC0415

            return aliased_model_set(
                msgspec.Struct, msgspec.DataModelField, msgspec.DataTypeManager, known_third_party=["msgspec"]
            )
        case DataModelType.PanderaDataFrameModel:
            from . import pandera  # noqa: PLC0415
            from .types import DataTypeManager  # noqa: PLC0415

            return aliased_model_set(
                pandera.DataFrameModel, pandera.DataModelField, DataTypeManager, known_third_party=["pandera"]
            )
    msg = f"{data_model_type} is unsupported data model type"
    raise ValueError(msg)


_BuiltinInheritance: TypeAlias = Literal["pydantic", "ordinary", "typed_dict", "struct"]
_BUILTIN_INHERITANCE: Final[dict[str, _BuiltinInheritance]] = {
    "datamodel_code_generator.model.pydantic_v2.base_model": "pydantic",
    "datamodel_code_generator.model.pydantic_v2.dataclass": "ordinary",
    "datamodel_code_generator.model.dataclass": "ordinary",
    "datamodel_code_generator.model.typed_dict": "typed_dict",
    "datamodel_code_generator.model.msgspec": "struct",
}


def _builtin_inheritance(data_model_type: type[DataModel]) -> _BuiltinInheritance | None:
    """Return how Python creates the classes of a backend's model class, None for a class of no backend here.

    The parser rejects the inheritance Python would refuse only for the classes of the package's backends: a pydantic
    model, an ordinary class (a dataclass), a ``TypedDict`` or a msgspec ``Struct``. The class is read by its module,
    so a subclass from outside the package is none of them, and no backend package is imported to ask.
    """
    return _BUILTIN_INHERITANCE.get(data_model_type.__module__)


__all__ = [
    "DEFAULT_TARGET_PYTHON_VERSION",
    "UNDEFINED",
    "ConstraintsBase",
    "DataModel",
    "DataModelFieldBase",
    "DataModelSet",
    "_rebuild_model_with_datamodel_namespace",
    "get_data_model_types",
]
