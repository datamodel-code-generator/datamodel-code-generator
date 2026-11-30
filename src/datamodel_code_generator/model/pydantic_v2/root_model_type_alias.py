"""Pydantic v2 RootModel type alias implementation.

Generates RootModel as type alias format: `Foo = RootModel[type]`
instead of class inheritance format: `class Foo(RootModel[type]): root: type`

This improves mypy type inference for RootModel constructors.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from typing_extensions import override

from datamodel_code_generator._caches import cached_path_exists
from datamodel_code_generator.model.base import _root_constraint_keywords, overrides_builtin_templates
from datamodel_code_generator.model.pydantic_v2.base_model import _holds_arbitrary_type, _needs_model_regex_engine
from datamodel_code_generator.model.pydantic_v2.imports import IMPORT_ROOT_MODEL
from datamodel_code_generator.model.pydantic_v2.root_model import RootModel
from datamodel_code_generator.types import NONE

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from datamodel_code_generator.imports import Import
    from datamodel_code_generator.model._decisions.hashability import SetItemHash
    from datamodel_code_generator.model.base import DataModelFieldBase


def _constrained_root_model(fields: list[DataModelFieldBase]) -> type[RootModel] | None:
    """Keep what the alias template cannot write (constraints, an engine, arbitrary types) on a root class.

    A root of an ``x-python-type`` text on an object schema (``DataType.is_object_python_type_root``) stays a class as
    in 0.105.0, which assumed it holds an arbitrary type; it is ``RootModel[<class>]`` where Pydantic builds the class.
    """
    if len(fields) == 1 and (data_type := fields[0].data_type).type == NONE and not data_type.is_custom_type:
        return None
    if (
        any(map(_root_constraint_keywords, fields))
        or _needs_model_regex_engine(fields)
        or _holds_arbitrary_type(fields)
        or any(field.data_type.is_object_python_type_root for field in fields)
    ):
        return RootModel
    return None


def _root_model_constraints_fallback(
    custom_template_dir: Path | None,
) -> Callable[[list[DataModelFieldBase]], type[RootModel] | None] | None:
    """Resolve an alias template once without inspecting or replacing custom templates."""
    if (
        custom_template_dir is not None
        and (
            cached_path_exists(custom_template_dir / RootModelTypeAlias.TEMPLATE_FILE_PATH)
            or cached_path_exists(custom_template_dir / RootModelTypeAlias.TEMPLATE_FILE_PATH.rsplit("/", 1)[-1])
        )
        and overrides_builtin_templates(custom_template_dir)
    ):
        return None
    return _constrained_root_model


class RootModelTypeAlias(RootModel):
    """DataModel for Pydantic v2 RootModel as type alias.

    Generates: Foo = RootModel[type]
    instead of: class Foo(RootModel[type]): root: type

    This format is better understood by mypy for constructor argument inference.
    """

    TEMPLATE_FILE_PATH: ClassVar[str] = "pydantic_v2/RootModelTypeAlias.jinja2"
    IS_ALIAS: ClassVar[bool] = True
    ROOT_MODEL_CONSTRAINTS_FALLBACK = staticmethod(_root_model_constraints_fallback)
    DOCSTRING_INDENT: ClassVar[int] = 0
    FIELD_DOCSTRING_INDENT: ClassVar[int] = 0
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = (IMPORT_ROOT_MODEL,)

    @override
    def _class_hash(self, generic_base_config: Mapping[str, Any] | None) -> SetItemHash:
        """Return ``never``: the alias has no class body, yet class code or templates may hash it by identity."""
        return self._compared_class_hash()
