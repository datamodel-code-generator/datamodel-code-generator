"""Services of the required defaults servers: each request's case names the value or result it returns."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType


class Pair(NamedTuple):
    """A tuple a service puts where the document takes any value."""

    left: object
    right: object


def services(server: ModuleType, models: ModuleType, calls: list[str]) -> dict[str, dict[str, object]]:
    """Return a service whose values leave the fields with defaults unset, and reports what is set on one it keeps."""
    result, item, busy, box = server.HTTPResult, models.Item, models.Busy, models.Box
    held: list[object] = []

    class Own(models.Item):
        extra_item: models.Item | None = None
        _seen: int = 1

    class Frozen(models.Busy, frozen=True):
        pass

    def keep() -> object:
        """Return the same item on every call, after reporting which of its fields and of its owner's are set."""
        if not held:
            held.append(item(name="kept", owner=busy(detail="d")))
        (kept,) = held
        calls.append(f"set {sorted(kept.model_fields_set)} {sorted(kept.owner.model_fields_set)}")
        return kept

    def changed() -> object:
        """Return a value whose defaults its owner changed in place, which sets none of its fields."""
        value = models.Typed()
        value.days.clear()
        value.place.city = "Nara"
        return value

    values: dict[str, Callable[[], object]] = {
        "bare": lambda: item(name="n"),
        "set": lambda: item(kind="k", name="n", note="", **{"item-count": 2}, settings={"a": "b"}, tag="t", memo="m"),
        "null": lambda: item(name="n", note=None),
        "dict": lambda: {"name": "n", "owner": busy(detail="d")},
        "kept": keep,
        "construct": lambda: item.model_construct(name="n"),
        "construct-missing": models.Item.model_construct,
        "subclass": lambda: Own(name="n", extra_item=item(name="own")),
        "result": lambda: result(200, item(name="n"), {"X-Rate": "5"}),
        "declared": lambda: result(404, busy(detail="d")),
        "declared-subclass": lambda: result(404, Frozen(detail="d")),
        "default": lambda: result(500, models.Conflict(detail="d")),
        "undeclared": lambda: result(418, busy(detail="d")),
        "undeclared-list": lambda: result(418, [busy(detail="d"), {"plain": models.Plain()}]),
        "undeclared-subclass": lambda: result(418, Own(name="n", extra_item=item(name="own"))),
        "undeclared-construct": lambda: result(418, Own.model_construct(tag="t")),
        "undeclared-none": lambda: result(418),
        "undeclared-values": lambda: result(418, {"n": 1.5, "s": Pair("l", None)}),
        "nested": lambda: box(
            item=item(name="a"),
            sale=models.Sale(name="s"),
            items=[item(name="b"), item(name="c", kind="k")],
            by_key={"k": item(name="d")},
            problem=busy(detail="d"),
            any_of=busy(detail="e"),
            box=box(items=[item(name="deep")], size=1),
        ),
        "any": lambda: box(
            data={"model": busy(detail="d"), "pair": Pair(busy(detail="l"), 1), "set": {Frozen(detail="f")}, "n": None}
        ),
        "any-model": lambda: box(data=box(any_of=models.Plain(), item=item(name="n"))),
        "shared": lambda: box(items=[keep(), keep()], item=keep()),
        "root-default": lambda: box(queue=models.Queue()),
        "none": box,
        "list": lambda: [item(name="n"), {"name": "d"}],
        "problem": lambda: models.Conflict(detail="d"),
        "account": lambda: models.Account(name="n"),
        "account-set": lambda: models.Account(id=1, secret="t", name="n"),
        "typed": models.Typed,
        "typed-construct": models.Typed.model_construct,
        "typed-set": lambda: models.Typed(level="high", data="YUdrPQ==", token="t", code="abc"),
        "typed-changed": changed,
        "typed-undeclared": lambda: result(418, models.Typed()),
        "no-content": lambda: result(404, busy(detail="d")),
        "no-content-none": lambda: result(404),
        "no-schema": lambda: result(409, busy(detail="d")),
        "no-schema-latin": lambda: result(410, busy(detail="caf\u00e9")),
        "anything": lambda: {"busy": busy(detail="d")},
        "plain": models.Plain,
        "plain-undeclared": lambda: result(418, busy(detail="d")),
    }

    def answer(name: str) -> Callable[..., object]:
        def handle(self: object, *, case: str) -> object:
            del self
            calls.append(f"{name}({case})")
            return values[case]()

        return handle

    protocol = server.services.DefaultService
    methods = {name: answer(name) for name in sorted(protocol.__abstractmethods__)}
    return {"default": {"default": type("Default", (protocol,), methods)()}}
