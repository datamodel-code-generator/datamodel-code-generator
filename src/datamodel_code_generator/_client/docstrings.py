"""The sections `--client-describe-arguments` adds to an operation method's docstring and to its tool's arguments.

An operation method documents its arguments (`Args:`), its success responses (`Returns:`) and its route (`HTTP:`)
from what the document declares of them: a parameter's description, else that of its schema; the request body's; and
each success response's. A tool argument's JSON schema takes the same description of its parameter.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from datamodel_code_generator._target_contract import fact, label, scalar_fact
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from datamodel_code_generator._client.plan import BodySpec, OperationSpec, ParameterSpec


def parameter_description(parameter: ParameterSpec) -> str:
    """Return what the document says of a parameter: its own description, else its schema's, else ""."""
    if text := parameter.description.strip():
        return text
    return "" if parameter.use is None else _text(scalar_fact(parameter.use.keywords, "description"))


def sections(spec: OperationSpec, names: Iterable[str], *, route: bool = True) -> str:
    """Return the Args, Returns and HTTP sections of an operation method that takes the keyword arguments `names`.

    An argument is listed when it stands for a parameter, the whole request body (`body`) or one of its fields; the
    call options a method takes beside them are not. Without `route`, for a docstring that already names it, no HTTP
    line is added.
    """
    taken = set(names)
    blocks = [
        block
        for block in (
            _block("Args", _arguments(spec, taken)),
            _block("Returns", _returns(spec)),
        )
        if block
    ]
    if fact(spec.contract, "deprecated") is True:
        blocks.append("Deprecated.")
    if route:
        blocks.append(f"HTTP: {label(spec.contract)}")
    return "\n\n".join(blocks)


def _arguments(spec: OperationSpec, taken: set[str]) -> Iterator[str]:
    for parameter in spec.parameters:
        if parameter.python_name not in taken:
            continue
        flags = ["deprecated"] if parameter.deprecated else []
        flags.extend(_sent_as(parameter.python_name, (parameter.wire_name,)))
        yield _item(_head(parameter.python_name, flags), parameter_description(parameter))
    fields = [name for name in spec.field_names if name in taken]
    if "body" in taken and spec.body is not None:
        flags = ["required unless its fields are given"] if fields and spec.body.required else []
        yield _item(_head("body", flags), _body_description(spec, spec.body))
    for name in fields:
        yield _field(spec, name)


def _body_description(spec: OperationSpec, body: BodySpec) -> str:
    """Return what the document says of the request body: its own description, else its first described schema's."""
    if (declared := spec.contract.request_body) is not None and (text := _text(fact(declared, "description"))):
        return text
    schemas = (_text(scalar_fact(media.use.keywords, "description")) for media in body.media if media.use is not None)
    return next(filter(None, schemas), "")


def _field(spec: OperationSpec, name: str) -> str:
    """Return the entry of a body field's argument, which stands for that field in each media that has it."""
    found = [[field for field in branch.fields if field.python_name == name] for branch in spec.fields]
    fields = [field for branch in found for field in branch]
    required = all(any(field.required for field in branch) for branch in found)
    optional = spec.body is not None and not spec.body.required
    flags = [f"required {'if any body field is given' if optional else 'without body'}"] if required else []
    flags.extend(_sent_as(name, dict.fromkeys(field.wire_name for field in fields)))
    return _item(_head(name, flags), next((text for field in fields if (text := field.description.strip())), ""))


def _head(name: str, flags: list[str]) -> str:
    """Return an argument's name with what the method's signature does not say of it."""
    return f"{name} ({', '.join(flags)})" if flags else name


def _sent_as(name: str, wire_names: Iterable[str]) -> Iterator[str]:
    """Yield the wire names of an argument when they are not just its own name."""
    if (names := tuple(wire_names)) != (name,):
        yield f"sent as {' or '.join(map(stable_repr, names))}"


def _returns(spec: OperationSpec) -> Iterator[str]:
    """Yield each success response: what the document says of it, then of the schema of its first media."""
    described = {response.name: _text(fact(response, "description")) for response in spec.contract.responses}
    for response in spec.responses:
        if not response.success:
            continue
        texts = [described.get(response.status, "")]
        if (use := next((media.use for media in response.media if media.use is not None), None)) is not None:
            texts.append(_text(scalar_fact(use.keywords, "description")))
        yield _item(response.status, "\n".join(dict.fromkeys(text for text in texts if text)))


def _block(title: str, items: Iterator[str]) -> str:
    lines = list(items)
    return f"{title}:\n" + "\n".join(lines) if lines else ""


def _item(head: str, text: str) -> str:
    """Return one entry of a section, its text indented under its head when it spans lines."""
    if not text:
        return f"    {head}"
    first, *rest = text.splitlines()
    continued = "".join(f"\n        {line}" if line.strip() else "\n" for line in rest)
    return f"    {head}: {first}{continued}"


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""
