"""The sections `--use-schema-description` adds to an operation method's docstring.

An operation method documents its arguments (`Args:`) and its success responses (`Returns:`) from what the document
declares of them: a parameter's description, else that of its schema (`parameter_notes`); the request body's; and each
success response's.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from datamodel_code_generator._target_contract import fact, scalar_fact
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from datamodel_code_generator._client.plan import OperationSpec

_INSTEAD: Final = {
    "fields": "required unless its fields are given",
    "media_type": "required unless media_type selects its fields",
}


def sections(spec: OperationSpec, names: Iterable[str]) -> str:
    """Return the Args and Returns sections of an operation method that takes the keyword arguments `names`.

    An argument is listed when it stands for a parameter, the whole request body (`body`) or one of its fields; the
    call options a method takes beside them are not. A deprecated operation ends with `Deprecated.`.
    """
    taken = set(names)
    blocks = [
        f"{title}:\n" + "\n".join(items)
        for title, items in (("Args", list(_arguments(spec, taken))), ("Returns", list(_returns(spec))))
        if items
    ]
    if fact(spec.contract, "deprecated") is True:
        blocks.append("Deprecated.")
    return "\n\n".join(blocks)


def _arguments(spec: OperationSpec, taken: set[str]) -> Iterator[str]:
    """Yield the entries of the parameters, and of the request body and the body fields among the arguments `taken`.

    Every parameter is an argument of each method. The body's text is its own description, else its first described
    schema's; it says what a call gives instead of it when one without arguments sends no valid body
    (`BodySpec.alternative`). A field, which stands for that field in each media that has it, takes the first
    description of them; it is noted as required when a call without a body must give it, for the media types that
    require it when not every media type does.
    """
    for parameter in spec.parameters:
        flags = ["deprecated"] if parameter.deprecated else []
        yield _item(parameter.python_name, parameter.description, flags, (parameter.wire_name,))
    fields = [name for name in spec.field_names if name in taken]
    if "body" in taken and (body := spec.body) is not None:
        declared = spec.contract.request_body
        texts = (
            "" if declared is None else _text(fact(declared, "description")),
            *(_text(scalar_fact(media.use.keywords, "description")) for media in body.media if media.use is not None),
        )
        flags = [_INSTEAD[body.alternative]] if fields and body.alternative is not None else []
        yield _item("body", next(filter(None, texts), ""), flags)
    optional = spec.body is not None and not spec.body.required
    for name in fields:
        found = [[field for field in branch.fields if field.python_name == name] for branch in spec.fields]
        named = [field for branch in found for field in branch]
        requiring = [
            branch.media_type
            for branch, members in zip(spec.fields, found, strict=True)
            if any(field.required for field in members)
        ]
        flags = [f"required {'if any body field is given' if optional else 'without body'}"] if requiring else []
        if flags and len(requiring) < len(found):
            flags[0] += f" for {' or '.join(requiring)}"
        text = next((text for field in named if (text := field.description.strip())), "")
        yield _item(name, text, flags, dict.fromkeys(field.wire_name for field in named))


def _returns(spec: OperationSpec) -> Iterator[str]:
    """Yield each success response: what the document says of it, then of the schema of its first media.

    `default` is listed only where no other success response is declared.
    """
    described = {response.name: _text(fact(response, "description")) for response in spec.contract.responses}
    successes = [response for response in spec.responses if response.success]
    for response in successes:
        if response.status != "default" or len(successes) == 1:
            schemas = (
                _text(scalar_fact(media.use.keywords, "description"))
                for media in response.media
                if media.use is not None
            )
            texts = (described.get(response.status, ""), next(schemas, ""))
            yield _item(response.status, "\n".join(dict.fromkeys(filter(None, texts))))


def _item(name: str, text: str, flags: Iterable[str] = (), wire_names: Iterable[str] = ()) -> str:
    """Return one entry of a section, its text indented under its head when it spans lines.

    The head is the name with what the method's signature does not say of it: its `flags`, and its wire names when they
    are not just its name.
    """
    notes = list(flags)
    if (sent := tuple(wire_names)) not in {(), (name,)}:
        notes.append(f"sent as {' or '.join(map(stable_repr, sent))}")
    head = f"{name} ({', '.join(notes)})" if notes else name
    if not text:
        return f"    {head}"
    first, *rest = text.splitlines()
    continued = "".join(f"\n        {line}" if line.strip() else "\n" for line in rest)
    return f"    {head}: {first}{continued}"


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""
