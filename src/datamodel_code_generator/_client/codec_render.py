"""Render the codecs of one client package's model backend, with thin field maps for a stdlib backend."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import starmap
from typing import TYPE_CHECKING, Final

from datamodel_code_generator._client._compiled_templates import model_bindings as model_bindings_template
from datamodel_code_generator._client.codec_plan import (
    CODEC_RUNTIMES,
    Choice,
    Class,
    Fixed,
    Items,
    Values,
)
from datamodel_code_generator._client.naming import numbered
from datamodel_code_generator._openapi_codec_plan import EXTRAS, REQUIRED, codec_module
from datamodel_code_generator._python_syntax import (
    call_text,
    escape_docstring,
    from_import,
    keyword_argument,
    subscript_text,
    tuple_display,
)
from datamodel_code_generator._target_contract import OperationId
from datamodel_code_generator._target_module import TargetModule
from datamodel_code_generator._target_templates import templated
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from datamodel_code_generator._client.codec_plan import ClientCodecs, Shape
    from datamodel_code_generator._target_contract import TypeUseId
    from datamodel_code_generator._target_module import TypeNames
    from datamodel_code_generator._target_templates import Templated

_NAMES: Final = (
    "Class",
    "Items",
    "Fixed",
    "Values",
    "Choice",
    "Field",
    "Model",
    "MODELS",
    EXTRAS.serializer,
    REQUIRED.serializer,
    "Fields",
    *(runtime.codec for runtime in CODEC_RUNTIMES.values()),
)


@dataclass(frozen=True, slots=True)
class UseAccessors:
    """The generated names that serve one planned use."""

    use: TypeUseId
    codec: str

    def reference(self, module: TargetModule) -> str:
        return f"{module.local('_generated', 'model_bindings')}.{self.codec}"


@dataclass(frozen=True, slots=True)
class RenderedBindings:
    """The `_generated/model_bindings.py` module and the accessors of every planned use."""

    source: Templated
    uses: tuple[UseAccessors, ...]


@dataclass(frozen=True, slots=True)
class ModelEntry:
    """The stdlib field map of one model: the model's type and its `Model` record."""

    type: str
    value: str


@dataclass(frozen=True, slots=True)
class Codec:
    """The codec of one planned use: its name, its type, its constructor, and the docstring naming the use."""

    name: str
    annotation: str
    value: str
    description: str


def _description(use: TypeUseId) -> str:
    owner = use.owner.use_site.pointer if isinstance(use.owner, OperationId) else use.owner.pointer
    selectors = "".join(f" {part}" for part in (use.location, use.name, use.status, use.media) if part)
    return escape_docstring(f"Codec of {owner} {use.role} ({use.direction}{selectors}).") or ""


class _Renderer:
    def __init__(self, plan: ClientCodecs, types: TypeNames) -> None:
        self.plan = plan
        self.module = TargetModule(
            types, (*_NAMES, *(numbered("codec", index) for index in range(len(plan.uses)))), level=1
        )
        self.records: set[str] = set()

    def call(self, name: str, *values: str, **keywords: str) -> str:
        self.records.add(name)
        return call_text(name, (*values, *starmap(keyword_argument, keywords.items())))

    def shape(self, shape: Shape) -> str:
        if isinstance(shape, Class):
            return self.module.hint(shape.type, static=False)
        if isinstance(shape, Items):
            return self.call(
                "Items", self.shape(shape.item), *((stable_repr(shape.kind),) if shape.kind != "list" else ())
            )
        if isinstance(shape, Fixed):
            return self.call("Fixed", tuple_display(self.shape(item) for item in shape.items))
        if isinstance(shape, Values):
            return self.call("Values", self.shape(shape.value))
        if isinstance(shape, Choice):
            kinds = tuple_display(f"({stable_repr(kind)}, {self.shape(item)})" for kind, item in shape.kinds)
            tags = tuple_display(f"({stable_repr(tag)}, {self.module.symbol(symbol)})" for tag, symbol in shape.tags)
            return self.call("Choice", kinds, *((stable_repr(shape.tag), tags) if shape.tag is not None else ()))
        return "None"

    def render(self) -> RenderedBindings:
        runtime, extras = self.plan.runtime, self.plan.extras
        models: list[ModelEntry] = []
        if runtime.mapped and self.plan.uses:
            for model in self.plan.models:
                name = self.module.symbol(model.symbol)
                fields = tuple_display(
                    self.call(
                        "Field",
                        stable_repr(field.wire),
                        stable_repr(field.name),
                        *((self.shape(field.shape),) if field.shape is not None else ()),
                        **({"omit_none": "True"} if field.omit_none else {}),
                    )
                    for field in model.fields
                )
                models.append(ModelEntry(name, self.call("Model", fields)))
        if extras is REQUIRED:
            models.extend(
                ModelEntry(self.module.symbol(key), stable_repr(names)) for key, names in self.plan.required.items()
            )
        table = "dict[type, Model]" if runtime.mapped else "dict[type, Fields]"
        annotation = subscript_text(self.module.name("typing", "Final"), (table,)) if models else ""
        registry = "MODELS" if models else "{}"
        accessors = []
        entries = []
        for index, use in enumerate(self.plan.uses):
            codec = runtime.codec
            static = self.module.hint(use.type)
            arguments = (
                (self.shape(use.shape), registry) if runtime.mapped else (self.module.hint(use.type, static=False),)
            )
            if use.extras and extras is REQUIRED:
                codec, arguments = REQUIRED.serializer, (*arguments, registry)
            else:
                self.records.add(codec)
                arguments = (*arguments, EXTRAS.serializer) if use.extras else arguments
            name = numbered("codec", index)
            entries.append(
                Codec(
                    name,
                    subscript_text(self.module.name("typing", "Final"), (subscript_text(codec, (static,)),)),
                    call_text(codec, arguments),
                    _description(use.use),
                )
            )
            accessors.append(UseAccessors(use.use, name))
        imports = [from_import(f"..{codec_module(runtime.module)}", sorted(self.records))] if self.records else []
        if extras is not None:
            imports.append(
                from_import(f"..{extras.module}", (*(("Fields",) if extras is REQUIRED else ()), extras.serializer))
            )
        source = templated(
            "model_bindings.jinja2",
            model_bindings_template.render_with_scope,
            imports=self.module.imports(),
            codec_imports=imports,
            models_annotation=annotation,
            models=models,
            codecs=entries,
        )
        return RenderedBindings(source, tuple(accessors))


def render_model_bindings(plan: ClientCodecs, types: TypeNames) -> RenderedBindings:
    return _Renderer(plan, types).render()
