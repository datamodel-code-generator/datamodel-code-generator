"""The sections `--client-describe-arguments` adds to an operation method's docstring and to its tool's arguments.

An operation method documents its arguments (`Args:`), its success responses (`Returns:`) and its route (`HTTP:`)
from what the document declares of them: a parameter's description, else that of its schema; the request body's; and
each success response's. A tool argument's JSON schema takes the same description of its parameter.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from datamodel_code_generator._target_contract import fact, label, scalar_fact

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from datamodel_code_generator._client.plan import OperationSpec, ParameterSpec


def parameter_description(parameter: ParameterSpec) -> str:
    """Return what the document says of a parameter: its own description, else its schema's, else ""."""
    if text := parameter.description.strip():
        return text
    return "" if parameter.use is None else _text(scalar_fact(parameter.use.keywords, "description"))


def sections(spec: OperationSpec, names: Iterable[str], *, route: bool = True) -> str:
    """Return the Args, Returns and HTTP sections of an operation method that takes the keyword arguments `names`.

    An argument is listed when it stands for a parameter or for the whole request body (`body`); the call options a
    method takes beside them are not. Without `route`, for a docstring that already names it, no HTTP line is added.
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
        flags = [parameter.location]
        if parameter.required:
            flags.append("required")
        if parameter.deprecated:
            flags.append("deprecated")
        if parameter.wire_name and parameter.wire_name != parameter.python_name:
            flags.append(f"sent as {parameter.wire_name!r}")
        yield _item(f"{parameter.python_name} ({', '.join(flags)})", parameter_description(parameter))
    if "body" in taken and spec.body is not None:
        body = spec.contract.request_body
        text = "" if body is None else _text(fact(body, "description"))
        if not text:
            text = next(
                (
                    found
                    for media in spec.body.media
                    if media.use is not None and (found := _text(scalar_fact(media.use.keywords, "description")))
                ),
                "",
            )
        yield _item(f"body ({'required' if spec.body.required else 'optional'})", text)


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
