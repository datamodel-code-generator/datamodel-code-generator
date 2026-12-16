"""The decisions that have one home: the pure core each decision lives in, and the adapters that hand it its facts.

One ``DecisionHome`` per row of the table under "One home per decision" in ``docs/architecture.md``, in its order;
``scripts/build_architecture_docs.py`` writes that table from ``DECISION_HOMES``. The decision and core cells stay the
Markdown the page shows; ``homes`` is what checks read: every definition of the pure core that the core cell names,
where it is defined (never where it is imported). The adapters cell lists ``callers``, the places besides the home
modules that read a home (a def or class, a module, a directory or a layer of ``scripts/_package_layers.py``), and
``unrouted``, the places that decide again without the home, which never may; a note says why where a place needs it.
``tests/test_decision_homes.py`` fails for a home or place that ``src/`` does not define, for one its cell does not
name, and for a module, directory or layer that holds a read of a home ``scripts/heki_baseline.toml`` records; heki's
contracts (``scripts/heki_contracts/decisions.toml``) report a reader of a home outside its callers that the baseline
does not record.

One ``BuilderHome`` per builder home that the L1 prose of the page states (the parse method a dispatch table
chooses at each position, the one builder of object maps, the resolver that names models): the builder, the passage of
the page that states it, and the mark of what it builds. The prose stays as written; ``tests/test_decision_homes.py``
checks the records and heki's contracts (``scripts/heki_contracts/decisions.toml``) report the code that bypasses
them.

One ``Placement`` per row of the table of the Placement Guide that says where a decision reading some facts goes, in
its order; ``scripts/build_architecture_docs.py`` writes that table from ``PLACEMENTS``. The two cells stay the Markdown
the page shows; ``facts`` (members of ``Fact`` and ``RenderFact`` of ``scripts/fact_tables.py``) and ``after`` (passes
of the pipeline tables, ``parser/_passes/_tables.py``) are what ``tests/test_decision_homes.py`` checks: every pass a
place names is one a table runs and is named by the place cell, which names no other pass.
"""

from __future__ import annotations

import re
from functools import cache
from typing import Final, NamedTuple

from scripts._package_layers import SOURCE_ROOT, classify_source_path
from scripts.fact_tables import Fact, RenderFact

__all__ = [
    "BUILDER_HOMES",
    "DECISION_HOMES",
    "PLACEMENTS",
    "BuilderHome",
    "Caller",
    "DecisionHome",
    "Home",
    "Mark",
    "Placement",
    "intersects",
    "read_places",
]

MODULE_SCOPE: Final = "<module>"
"""The name of a place that is the code a module runs when it is imported, outside every def and class."""

LAYER = "layer:"
"""The prefix of a caller path that names a layer of ``scripts/_package_layers.py`` (``layer:target``)."""


class Home(NamedTuple):
    """Where a decision lives: a module of the package and a name it defines."""

    path: str
    """The module's path relative to ``src/datamodel_code_generator``."""
    name: str = ""
    """The qualified name the module defines (``Class.method``), or ``""`` for the module itself."""


class Caller(NamedTuple):
    """A place that reads a decision: a def or class of a module, a whole module, a directory or a layer."""

    path: str
    """A module's path relative to ``src/datamodel_code_generator`` (``types.py``), a directory of modules
    (``parser/_passes/``) or a layer of ``scripts/_package_layers.py`` after ``LAYER`` (``layer:target``)."""
    name: str = ""
    """The qualified name the module defines (``Class.method``), ``MODULE_SCOPE`` for the code the module runs when it
    is imported, or ``""`` for the whole module, directory or layer."""
    note: str = ""
    """Why the place and the places listed before it since the last note are here, in the Markdown of the cell; it
    names no module of the package, as the listing names the places."""

    @property
    def breadth(self) -> int:
        """Return how much the place holds: 0 for a def or class, 1 for a module, 2 for a directory, 3 for a layer."""
        if self.name:
            return 0
        if self.path.startswith(LAYER):
            return 3
        return 2 if self.path.endswith("/") else 1

    def holds(self, path: str, qualname: str = "") -> bool:
        """Return whether the place holds a scope of a module: its layer, directory or module, or its def or class.

        ``path`` is the module's path relative to the package; a def or class holds the scopes within it.
        """
        if self.path.startswith(LAYER):
            return classify_source_path(SOURCE_ROOT / path) == self.path.removeprefix(LAYER)
        if self.path.endswith("/"):
            return path.startswith(self.path)
        named = not self.name or qualname == self.name or qualname.startswith(f"{self.name}.")
        return self.path == path and named


@cache
def _package_modules() -> tuple[str, ...]:
    """Return the paths of the package's modules relative to the package."""
    return tuple(sorted(path.relative_to(SOURCE_ROOT).as_posix() for path in SOURCE_ROOT.rglob("*.py")))


def intersects(place: Caller, other: Caller) -> bool:
    """Return whether two places share a scope: one holds the other, or a module of the package holds both."""
    pair = (place, other)
    broad = [item for item in pair if item.breadth > 1]
    if len(broad) == len(pair):
        return any(place.holds(path) and other.holds(path) for path in _package_modules())
    if broad:
        wide, narrow = (place, other) if broad[0] is place else (other, place)
        return wide.holds(narrow.path, narrow.name)
    return place.holds(other.path, other.name) or other.holds(place.path, place.name)


def _place(place: Caller) -> str:
    """Return a place as the cell names it: a layer, a directory, a module, or a def or class by its module."""
    if place.path.startswith(LAYER):
        return f"layer `{place.path.removeprefix(LAYER)}`"
    return f"`{place.path}` (`{place.name}`)" if place.name else f"`{place.path}`"


def _listing(places: tuple[Caller, ...]) -> str:
    """Return places as the cell lists them, the defs of one module together and each note after its places."""
    groups: list[str] = []
    listed: list[str] = []
    for place in places:
        if place.name and listed and listed[-1].startswith(f"`{place.path}` (`") and listed[-1].endswith("`)"):
            listed[-1] = f"{listed[-1][:-1]}, `{place.name}`)"
        else:
            listed.append(_place(place))
        if place.note:
            groups.append(f"{', '.join(listed)}: {place.note}")
            listed = []
    return "; ".join([*groups, ", ".join(listed)] if listed else groups)


PLACE: Final = re.compile(
    r"layer `(?P<layer>[\w-]+)`|`(?P<path>[\w./-]+(?:\.py|/))`(?: \((?P<names>`[^`]+`(?:, `[^`]+`)*)\))?"
)
"""A place as `_place` and `_listing` write it into a cell."""


def read_places(cell: str) -> tuple[Caller, ...]:
    """Return the places an adapters cell lists, callers and unrouted ones, as `_listing` wrote them (no notes)."""
    places: list[Caller] = []
    for found in PLACE.finditer(cell):
        if found["layer"]:
            places.append(Caller(f"{LAYER}{found['layer']}"))
        elif found["names"]:
            places.extend(Caller(found["path"], name.strip("`")) for name in found["names"].split(", "))
        else:
            places.append(Caller(found["path"]))
    return tuple(places)


class DecisionHome(NamedTuple):
    """One decision: what it decides, its home, the Markdown of its first two cells, and the places that read it."""

    decision: str
    """What the decision decides: the Markdown of its first cell, which no other record repeats."""
    homes: tuple[Home, ...]
    """Every definition of the pure core that ``core`` names, in its order."""
    core: str
    """The Markdown of the pure core cell."""
    callers: tuple[Caller, ...] = ()
    """The places besides the home modules that read the facts and call the core: heki's contracts
    (``scripts/heki_contracts/decisions.toml``) report a read of a home anywhere else."""
    unrouted: tuple[Caller, ...] = ()
    """The places that decide again without the home; none of them may read a home."""

    @property
    def adapters(self) -> str:
        """The Markdown of the adapters cell: the callers, then the places not routed through the home."""
        parts = [f"callers: {_listing(self.callers)}"] if self.callers else []
        parts.extend([f"not routed: {_listing(self.unrouted)}"] if self.unrouted else [])
        return "; ".join(parts) or "-"


class Mark(NamedTuple):
    """The mark of a built output: a call of ``callee``, with ``keyword`` bound to ``value`` where one is asked."""

    callee: str
    """The function, method or class called, as the dotted path of its definition (a heki target); a method also
    names that member of each Protocol of the package that declares it."""
    keyword: str = ""
    """A parameter the call binds, by keyword or by position as Python binds it (``_container_flags(obj, "dict")``
    binds ``slot``), also through a ``**`` dict display; ``""``: none is asked."""
    value: bool | int | str | None = None
    """The constant the parameter takes."""


class BuilderHome(NamedTuple):
    """One builder home: what it builds, the passage of the page that states it, the builder, and how to find a bypass.

    A record with a ``table`` stands for a position of L1: its builder chooses the parse method from that dispatch table
    (``parser/_schema_dispatch.py``) and is the only reader of the table besides the scopes that only ask it for
    ``typed_children``, and the parse methods the table's rows hold run only through the tables. A record with ``marks``
    stands for an output: a call with one of those marks is made only in the builder and its ``parts``. A mark is a call
    of a class or a subclass or of a function, and where it asks for one, a parameter that the call binds to a constant
    (heki's argument-list targets); a call of the class also covers its ``model_construct``, ``model_validate`` and
    ``model_copy``, and a flag dict handed on, merged or chosen by a condition before it reaches the call. A flag
    computed from a variable slot (``{CONTAINER_FLAGS[slot]: True}``) carries no mark and is not seen, nor is a call on
    a receiver heki cannot type (an unannotated parameter).
    """

    output: str
    """What the builder builds."""
    prose: str
    """The passage of ``docs/architecture.md`` that states the home, verbatim up to line breaks; it names the
    builder."""
    builder: Home
    """The def that builds the output."""
    table: Home | None = None
    """The dispatch table the builder chooses from, as the class attribute that holds it."""
    marks: tuple[Mark, ...] = ()
    """The marks of the output outside a dispatch table: a call with any of them builds it."""
    parts: tuple[Home, ...] = ()
    """The defs the builder hands parts of the output to, which the builder reaches by calls through one another."""
    within: str = ""
    """The package directory whose modules may not make a call with the mark outside the builder and its parts, as
    ``parser/`` (``""``: the whole package)."""


class Placement(NamedTuple):
    """One row of the placement table: what a decision reads, the earliest correct place for it, and their data."""

    reads: str
    """What the decision reads: the Markdown of the first cell, which no other record repeats."""
    facts: frozenset[Fact | RenderFact]
    """The facts of ``scripts/fact_tables.py`` that ``reads`` names; empty where it names none (raw keywords, the
    location of a model, the target version) or any fact."""
    place: str
    """The Markdown of the earliest correct place."""
    after: tuple[str, ...] = ()
    """The passes of the pipeline tables that ``place`` puts the decision after; empty where the
    place is no pass (L1, the module loop, the end of a hook, render, any pass)."""


DECISION_HOMES: Final[tuple[DecisionHome, ...]] = (
    DecisionHome(
        decision=(
            "the schema a `$ref` with sibling keywords, an inherited property override or, under "
            "`--intersect-combined-schema-keywords`, a branch of an `anyOf` or `oneOf` beside keywords stands for: the "
            "intersection of its parts, keyword by keyword, keeping the earlier merge wherever it enforces the same "
            "(JSON value equality, enum intersection and tightest bounds included); an allOf whose `anyOf` and `oneOf` "
            "members hold values is the union of one intersection per combination of one branch of each, at most "
            "`BRANCH_COMBINATION_LIMIT`"
        ),
        homes=(
            Home("parser/_intersection.py", "intersect_keywords"),
            Home("parser/_intersection.py", "warn_unsatisfiable"),
            Home("_json_schema.py", "json_values_equal"),
            Home("parser/_intersection.py", "intersect_enum_values"),
            Home("parser/_intersection.py", "intersect_constraint"),
            Home("parser/_intersection.py", "enum_metadata"),
            Home("parser/_intersection.py", "INTERSECTED_KEYWORDS"),
            Home("parser/_intersection.py", "branch_combinations"),
            Home("parser/_intersection.py", "LEGACY_ROWS"),
            Home("parser/_intersection.py", "kept_legacy_rows"),
            Home("parser/_intersection.py", "inherited_override_row"),
            Home("parser/_intersection.py", "inherits_keyword"),
            Home("parser/_intersection.py", "merge_inherited_value"),
            Home("parser/_intersection.py", "merge_inherited_keyword"),
            Home("parser/_intersection.py", "InheritedRow"),
            Home("parser/_intersection.py", "inherited_positional_tail"),
        ),
        core=(
            "`parser/_intersection.py`: `intersect_keywords`, `warn_unsatisfiable`, `json_values_equal` (from "
            "`_json_schema.py`), `intersect_enum_values`, `intersect_constraint`, `enum_metadata`, "
            "`INTERSECTED_KEYWORDS`, `branch_combinations`; `LEGACY_ROWS`, by the option whose off state they are, the "
            "rows of 0.86.0 output a parse keeps without `--intersect-allof-keywords` (`legacy-merge-row`, "
            "`legacy-lookahead-patterns`, `legacy-all-of-site-form`, `legacy-all-of-null-as-written`) and of 0.88.0 "
            "output without `--intersect-combined-schema-keywords` (`legacy-combined-branch-row`, "
            "`legacy-enum-outside-type-kept`, `legacy-schema-maps-merged-as-schemas`, "
            "`legacy-type-narrowing-override-deferred`, `legacy-type-shape-length-from-max-items`, "
            "`legacy-all-of-ref-siblings-ignored`, `legacy-all-of-alias-member-base`, "
            "`legacy-all-of-union-null-dropped`, `legacy-all-of-required-names-dropped`) and of 0.100.0 output without "
            "`--read-allof-parents-as-their-models` (`legacy-ref-sibling-parent-read-alone`, "
            "`legacy-inherited-required-names-unwritten`, `legacy-root-site-members-as-written`), with "
            "`kept_legacy_rows`, the "
            "options' only policy; the inherited property override: its presentation row `inherited_override_row` and "
            "the rows of `--allof-merge-mode` (`inherits_keyword`, which keywords and defaults an override inherits; "
            "`merge_inherited_value` and `merge_inherited_keyword`, how one subschema value or keyword merges, rows "
            "`override` and `type-shape` of `InheritedRow`; `inherited_positional_tail`)"
        ),
        callers=(
            Caller("parser/_all_of_values.py"),
            Caller("parser/_inherited_schemas.py"),
            Caller("parser/_lightweight_types.py"),
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_schema_reading.py"),
            Caller("parser/_schema_validators.py"),
            Caller("parser/_value_keywords.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the form of a one-member combinator site: the one schema member an allOf site is parsed as in its place "
            "beside boolean members only, the member and `$ref` of an allOf of one schema member, none of them where "
            "the site writes `properties`, and the `$ref` an allOf site names as its one class where its other members "
            "and its own keywords are metadata and `nullable` only and no schema validator rule keeps it a model"
        ),
        homes=(
            Home("parser/_all_of_values.py", "one_member_site"),
            Home("parser/_all_of_values.py", "OneMemberSite"),
        ),
        core=(
            "`parser/_all_of_values.py`: `one_member_site` (`OneMemberSite`: `lone_member`, `ref_member`, "
            "`member_ref`, `class_ref`)"
        ),
        callers=(
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_all_of_single_ref"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_all_of_field_item"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._types_all_of_site"),
        ),
    ),
    DecisionHome(
        decision=(
            "where a schema object's null comes from (a `type` of null or a `type` list holding null, an "
            "`anyOf`/`oneOf` member typed null, `nullable`, a null `enum` value) and what each L1 site reads from it; "
            "OpenAPI passes `nullable` under `--strict-nullable` as a fact (a marker the first `_get_data_type` call "
            "sets) instead of rewriting `type`; today's disagreeing sites are named `legacy-*` rows, each deleted by "
            "its fix (the null decision of the allOf intersection): root models ignore `nullable` "
            "(`legacy-root-model-type-only`), references "
            "read only a `type` of null (`legacy-ref-target-null-type-only`), root and array sites read `nullable` "
            "without `--strict-nullable` (`legacy-root-type-nullable-ungated`, `legacy-array-nullable-ungated`; "
            "`allOf` sites read it so by the allOf intersection's null rule, `all-of-own-null`), a copied `nullable` "
            "leaves a map without "
            "null (`legacy-map-copied-nullable`), an array, a map or an `allOf` of one `$ref` as an item, a value or "
            "a union member writes no null (`legacy-item-null-by-form`), a `Literal` enum reads its null value alone "
            "(`legacy-enum-literal-value-only`), and OpenAPI's `nullable` counts as a type list only after the type is "
            "first built (`legacy-nullable-as-type-list`); the step that writes rendered nullability once at render "
            "preparation deletes the three use-site rows "
            "(`legacy-nullable-as-type-list`, `legacy-root-model-type-only`, `legacy-ref-target-null-type-only`)"
        ),
        homes=(
            Home("parser/_null_facts.py", "resolve_null_facts"),
            Home("parser/_null_facts.py", "NullSources"),
            Home("parser/_null_facts.py", "NullMode"),
            Home("parser/_null_facts.py", "NullFacts"),
            Home("parser/_null_facts.py", "null_sources"),
            Home("parser/_null_facts.py", "dump_null_sources"),
            Home("parser/_schema_object.py", "_type_null_sources"),
            Home("parser/_null_facts.py", "with_null"),
            Home("parser/_null_facts.py", "NullForm"),
            Home("parser/_null_facts.py", "null_schema"),
            Home("parser/_all_of_values.py", "all_of_site_schema"),
        ),
        core=(
            "`parser/_null_facts.py`: `resolve_null_facts` (`NullSources`, `NullMode`, `NullFacts`), `null_sources` "
            "(the one builder of `NullSources`, which `dump_null_sources` calls with the own `type`, `nullable` and "
            "`enum` of a dump and `parser/_schema_object.py:_type_null_sources` with those of a schema object), and "
            "the forms converters write null in, `with_null` (`NullForm`) and `null_schema` (also the null member of "
            "`JsonSchemaParser._add_nullable_combined_schema_branches` and "
            "`parser/_all_of_values.py:all_of_site_schema`)"
        ),
        callers=(
            Caller("parser/_schema_reading.py", "_enum_entries_skip_null"),
            Caller("parser/_value_keywords.py"),
            Caller("parser/avro.py"),
            Caller("parser/graphql.py"),
            Caller("parser/jsonschema.py"),
            Caller("parser/protobuf.py"),
            Caller("parser/xmlschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a type's rendered hint, or the annotation a field writes around it, includes None, and the None a "
            "reference keeps after model merges: where the None of a type comes from is one record on the type "
            "(`TypeNull`), which each merge writes with the null of the schema every moved reference named, in both "
            "directions; row `legacy-merged-reference-null`: a reference whose schema admits null takes the null of "
            "the model it names after the merge, unless `--keep-reference-null-on-merged-models` makes the merges "
            "record that null as the one the reference keeps (`TypeNull.keeps_named`, passed by "
            "`parser/_passes/_shared.py:merge_duplicate` and `subclass_duplicate` and read by "
            "`_target_binding.py:_Binder._reference_null`)"
        ),
        homes=(
            Home("model/_decisions/nullability.py", "rendered_nullability"),
            Home("model/_decisions/nullability.py", "takes_member_null"),
            Home("model/_decisions/nullability.py", "takes_item_null"),
            Home("model/_decisions/nullability.py", "member_null"),
            Home("model/_decisions/nullability.py", "field_renders_none"),
            Home("model/_decisions/nullability.py", "reference_null"),
            Home("model/_decisions/nullability.py", "reference_adds_null"),
            Home("model/_decisions/nullability.py", "TypeNull"),
        ),
        core=(
            "`model/_decisions/nullability.py`: `rendered_nullability`, `takes_member_null`, `takes_item_null`, "
            "`member_null`, `field_renders_none`, `reference_null`, `reference_adds_null` (record `TypeNull`)"
        ),
        callers=(
            Caller("_target_binding.py"),
            Caller("model/_field_imports.py"),
            Caller("types.py"),
        ),
    ),
    DecisionHome(
        decision="whether a member of a union is the None it adds: the type None without members of its own",
        homes=(Home("types.py", "_is_plain_none"),),
        core="`types.py:_is_plain_none`",
        callers=(
            Caller("parser/_field_copies.py"),
            Caller("parser/_passes/imports.py"),
            Caller("parser/_value_keywords.py"),
        ),
        unrouted=(
            Caller(
                "types.py",
                "DataType._is_bare_none",
                "the bare None a hint writes has no alias, reference or callable either",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "how a data type writes its type hint, and the base hint of RootModel generics: one expression of its tree "
            "(`TypeExpr`: `TypeLeaf`, `RefLeaf`, `TypeApply`) that one renderer writes through the backend hooks of "
            "its nodes (`_get_wrapped_reference_type_hint`, `_wrap_discriminator_type_hint`, "
            "`_CONSTRAINED_TYPE_TO_BASE`, the container orders, the `type_hint` of a class that writes its own); "
            "names, quotes and None are read when it is written"
        ),
        homes=(
            Home("types.py", "type_expr_of"),
            Home("types.py", "render_type_expr"),
        ),
        core="`types.py`: `type_expr_of`, `render_type_expr`",
        callers=(Caller("parser/_passes/render_prep.py"),),
    ),
    DecisionHome(
        decision=(
            "which class an enum is written as: under `--keep-enum-member-values` a value base (`IntEnum`, `StrEnum`, "
            "`(T, Enum)`) only when it keeps every member value, else `Enum`; without it the 0.86.0 base of the schema "
            "type unless that base refuses a member (`legacy-value-base-changing-a-member`); merged enums keep today's "
            "kinds as named `legacy-*` rows, and msgspec keeps the 0.86.0 base where it could not decode that `Enum` "
            "(`legacy-msgspec-decodable-value-base`, until msgspec Enums are decided as a whole; capability "
            "`DataModel._DECODES_MIXED_ENUM_VALUES` through "
            "`model/output.py:OutputModelContext.decodes_mixed_enum_values`)"
        ),
        homes=(Home("model/_decisions/enum_kind.py", "decide_enum_kind"),),
        core="`model/_decisions/enum_kind.py`: `decide_enum_kind`",
        callers=(
            Caller("parser/_passes/modules.py"),
            Caller("parser/graphql.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the builtin type the members of an enum are instances of, its value base: the `T` of the `(T, Enum)` that "
            "`--use-subclass-enum` writes, or the `str` and `int` of a `StrEnum` and an `IntEnum`; it tells whether "
            "the members equal their values (the keys of discriminator choices), which constraint keywords a type that "
            "names the enum takes and which values msgspec decodes; row `legacy-merged-enum-specialized-only`: merging "
            "the enums that a model inherits reads the class of the first alone (`StrEnum`, `IntEnum`)"
        ),
        homes=(
            Home("model/enum.py", "enum_value_base"),
            Home("model/enum.py", "EnumValueBaseRow"),
        ),
        core="`model/enum.py`: `enum_value_base` (rows `EnumValueBaseRow`)",
        callers=(
            Caller("parser/_all_of_values.py"),
            Caller("parser/_passes/modules.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether an enum is written as a `Literal`, and the form an enum site writes (its const, a `Literal` or an "
            "Enum class)"
        ),
        homes=(
            Home("model/_decisions/enum_kind.py", "enum_as_literal"),
            Home("parser/jsonschema.py", "JsonSchemaParser._enum_site_form"),
            Home("parser/jsonschema.py", "JsonSchemaParser.should_parse_enum_as_literal"),
        ),
        core=(
            "`model/_decisions/enum_kind.py`: `enum_as_literal`; the site form: "
            "`parser/jsonschema.py:JsonSchemaParser._enum_site_form` (the const beside the enum, then "
            "`should_parse_enum_as_literal`, else the class)"
        ),
        callers=(
            Caller("parser/_value_keywords.py"),
            Caller("parser/graphql.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether an enum accepts the values of its type that it does not list (`--open-enums`: the "
            "`x-extensible-enum` or `x-ms-enum` `modelAsString` marker beside its `enum`, else `all` for two or more "
            "values; a const beside it keeps it closed), and the base an open Enum class takes in place of its `Enum`, "
            "`StrEnum` or `IntEnum` (`--open-enum-base-class-map`)"
        ),
        homes=(
            Home("model/_decisions/enum_kind.py", "enum_open_marker"),
            Home("model/_decisions/enum_kind.py", "enum_is_open"),
            Home("model/_decisions/enum_kind.py", "open_enum_base"),
        ),
        core="`model/_decisions/enum_kind.py`: `enum_open_marker`, `enum_is_open`, `open_enum_base`",
        callers=(
            Caller("parser/base.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which constraint keywords each emitted type takes in each output model, which keywords a declared schema "
            "type holds (a string reads `minItems`/`maxItems` as its lengths), which JSON kind each keyword applies "
            "to, the `con*` and `msgspec.Meta` arguments, the classes that enforce a zero bound and the values decoded "
            "from base64 text that carry their constraints; which declared keywords a field writes (a number keyword "
            "when a number value of the emitted type meets it, a string keyword when the type takes it) and which it "
            "leaves out with a warning; the keywords a type enforces itself by its zero-bound class or its literal "
            "values, which `--omit-redundant-constraints` leaves out at every position, the zero bound a field form "
            "keeps on its type, the `Decimal` of `--use-decimal-in-field-forms`, the `EncodedStr` of "
            "`--use-encoded-str-for-constrained-base64`, the `StrictStr` it decodes under "
            "`--use-strict-str-for-base64`, the reading by kind of `--read-length-keywords-by-type` (the options as "
            "the record `ConstraintOptions`); which types count the keys of a map they replace, a mapping class or a "
            "type the generator cannot classify, and so take its property counts (`counts_keys`, under "
            "`--type-overrides-replace-whole-type`), by the mapping classes of each output "
            "(`OutputKeywords.mapping_classes`), whose keys `msgspec.Meta` also checks as a length; why a field drops "
            "its constraints when it is written (a self-reference outside a container, a strict type with arguments, "
            "`AnyUrl`, the number constraints of a `None` type, in the Pydantic outputs the keywords no value of a "
            "type whose values are the instances of models takes) and the float `multipleOf` divisors msgspec checks "
            "inexactly; how a field assembles its constraints, one rule for an object property and a root field (the "
            "declared keywords it reads, an array's whatever the options and the others under `--field-constraints` "
            "and not beside a model or an enum class; the hostname pattern, the property counts of a map, the item "
            "counts of an array (a field whose type is no array takes none, nor does a root beside a model: "
            "`can_hold_array`; nor does one whose schema declares types without an array: `admits_array`) and the "
            "lengths a fixed tuple leaves out, none of the keywords and item counts for a heterogeneous type list but "
            "the `uniqueItems` its array member reads, then what it records), whose site facts are the rows of "
            "`_ConstraintSite` (a root is the model its schema becomes, so it reads the keywords beside a `$ref`, a "
            "combinator or an object too; a type list of number kinds keeps its shared bounds on a property, whose "
            "type leaves them out; a root always holds a constraints record); rows "
            "`legacy-consumed-at-object-property`, `legacy-property-counts-beside-models`, "
            "`legacy-root-tuple-lengths`, `legacy-root-records-by-option`, `legacy-all-of-root-format-kinds`, "
            "`legacy-undeclared-keywords-off-literal`, `legacy-override-keeps-string-keywords`, "
            "`legacy-class-override-keeps-container`, `legacy-anyurl-keeps-string-keywords`, "
            "`legacy-format-types-drop-string-keywords`, "
            "`legacy-reference-takes-every-keyword`, `legacy-length-keywords-across-kinds` keep today's disagreeing "
            "sites"
        ),
        homes=(
            Home("_constraint_applicability.py", "OutputKeywords"),
            Home("_constraint_applicability.py", "BASE_OUTPUT"),
            Home("_constraint_applicability.py", "PYDANTIC_OUTPUT"),
            Home("_constraint_applicability.py", "MSGSPEC_OUTPUT"),
            Home("_constraint_applicability.py", "listed_type_keywords"),
            Home("_constraint_applicability.py", "unlisted_type_keywords"),
            Home("_constraint_applicability.py", "shape_keywords"),
            Home("_constraint_applicability.py", "key_count_keywords"),
            Home("_constraint_applicability.py", "member_keywords"),
            Home("_constraint_applicability.py", "literal_number_keywords"),
            Home("_constraint_applicability.py", "DeclaredKinds"),
            Home("_constraint_applicability.py", "declared_keywords"),
            Home("_constraint_applicability.py", "other_kind_keywords"),
            Home("_constraint_applicability.py", "split_declared_keywords"),
            Home("_constraint_applicability.py", "declared_string_keywords_taken"),
            Home("_constraint_applicability.py", "length_reading"),
            Home("_constraint_applicability.py", "untaken_values"),
            Home("_constraint_applicability.py", "undeclared_keywords_taken"),
            Home("_constraint_applicability.py", "property_consumed_keywords"),
            Home("_constraint_applicability.py", "keyword_kinds"),
            Home("_constraint_applicability.py", "all_of_root_keyword_kinds"),
            Home("_constraint_applicability.py", "format_keyword_form"),
            Home("_constraint_applicability.py", "constrained_type_keyword_order"),
            Home("_constraint_applicability.py", "shape_meta_keywords"),
            Home("_constraint_applicability.py", "meta_keywords"),
            Home("_constraint_applicability.py", "overridden_declared_constraints"),
            Home("_constraint_applicability.py", "resplit_overridden_constraints"),
            Home("_constraint_applicability.py", "untaken_minimums"),
            Home("_constraint_applicability.py", "ConstraintOptions"),
            Home("_constraint_applicability.py", "enforced_keywords"),
            Home("_constraint_applicability.py", "literal_enforces_every_keyword"),
            Home("_constraint_applicability.py", "writes_beside_literal"),
            Home("_constraint_applicability.py", "literal_met_keywords"),
            Home("_constraint_applicability.py", "field_form_zero_bound"),
            Home("_constraint_applicability.py", "decimal_field_form"),
            Home("_constraint_applicability.py", "strict_decimal_multiple"),
            Home("_constraint_applicability.py", "encoded_str_field_form"),
            Home("_constraint_applicability.py", "strict_encoded_str"),
            Home("_constraint_applicability.py", "length_keywords_by_type"),
            Home("_constraint_applicability.py", "render_drop"),
            Home("_constraint_applicability.py", "none_type_keywords"),
            Home("_constraint_applicability.py", "inexact_float_divisor"),
            Home("_constraint_applicability.py", "engine_pattern_types"),
        ),
        core=(
            "`_constraint_applicability.py`: the `OutputKeywords` rows `BASE_OUTPUT`, `PYDANTIC_OUTPUT`, "
            "`MSGSPEC_OUTPUT`; `listed_type_keywords`, `unlisted_type_keywords`, `shape_keywords`, "
            "`key_count_keywords`, `member_keywords`, `literal_number_keywords`, `DeclaredKinds`, `kind_keywords`, "
            "`declared_keywords`, `other_kind_keywords`, `split_declared_keywords`, `declared_string_keywords_taken`, "
            "`length_reading`, `untaken_values`, `undeclared_keywords_taken`, `property_consumed_keywords`, "
            "`keyword_kinds`, `all_of_root_keyword_kinds`, `format_keyword_form`, `constrained_type_keyword_order`, "
            "`shape_meta_keywords`, "
            "`meta_keywords`, `overridden_declared_constraints`, `resplit_overridden_constraints`, `untaken_minimums`; "
            "`ConstraintOptions`, `enforced_keywords`, `literal_enforces_every_keyword`, `writes_beside_literal`, "
            "`literal_met_keywords`, `field_form_zero_bound`, `decimal_field_form`, `strict_decimal_multiple`, "
            "`encoded_str_field_form`, `strict_encoded_str`, `length_keywords_by_type`, `render_drop`, "
            "`none_type_keywords`, `inexact_float_divisor`, `engine_pattern_types`"
        ),
        callers=(
            Caller("model/base.py"),
            Caller("model/msgspec.py"),
            Caller("model/pydantic_base.py"),
            Caller("model/pydantic_v2/base_model.py"),
            Caller("model/pydantic_v2/types.py"),
            Caller("parser/_all_of_values.py"),
            Caller("parser/_inherited_schemas.py"),
            Caller("parser/_schema_validators.py"),
            Caller("parser/_type_overrides.py"),
            Caller("parser/_value_keywords.py"),
            Caller("parser/jsonschema.py"),
            Caller("types.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the keys deduplication and reuse compare models by (the rendered model and its imports, the rendering "
            "with referenced names masked, the union tags taken before any merge, the referenced models compared "
            "pairwise, the reuse candidate key and the stdout fingerprint; the type alias of an item-count site, an "
            "array that was inline up to 0.89.0, is compared only with other such aliases, so the models those "
            "releases wrote group as they did); rendering for a key writes nothing, as "
            "`model/base.py:DataModel._prepare_dedup_key` first decides a root model's sequence interface and writes "
            "the nullability the field types render; today's disagreeing users are named `legacy-*` rows, replaced by "
            "keys over model facts (#4834, #4816): same-name deduplication leaves union tags out, renders models under "
            "their own class name, redirects root models that name the model of their own name and tells bases apart "
            "by type hint (`legacy-same-name-dedup`), collapse-reuse skips root models, renders each round anew and "
            "tells bases apart by reference (`legacy-collapse-reuse`), tree scope compares root models "
            "(`legacy-tree-scope`), and `--reuse-model` skips root models only under `--collapse-root-models` "
            "(`legacy-reuse-model`); every user but collapse-reuse compares the key the parse's memo kept for a model "
            "in an earlier pass, which only render-cache invalidation drops (`legacy-stale-dedup-keys`); which model "
            "of a group of duplicates stays canonical, keeping its name and its place: a model created to yield its "
            "name yields that place too, a site model in same-name deduplication and a yielding model (a model of a "
            "typed map value) for every other user, recorded once those names are settled"
        ),
        homes=(
            Home("parser/_model_shapes.py", "ModelShapes"),
            Home("parser/_model_shapes.py", "ShapeRow"),
            Home("parser/_model_shapes.py", "ShapeSource"),
            Home("parser/_model_shapes.py", "skips_root_model"),
            Home("parser/_model_shapes.py", "reuse_candidate_key"),
            Home("parser/_model_shapes.py", "stdout_fingerprint"),
            Home("parser/_model_shapes.py", "STALE_DEDUP_KEYS"),
            Home("parser/_model_shapes.py", "ReuseGroups"),
            Home("parser/_model_shapes.py", "ReuseGroups.site_models_last"),
            Home("parser/_model_shapes.py", "ReuseGroups.typed_map_values_last"),
            Home("parser/_model_shapes.py", "ReuseGroups.yields_to"),
            Home("parser/_model_shapes.py", "ReuseGroups.canonical_pair"),
        ),
        core=(
            "`parser/_model_shapes.py`: `ModelShapes` (`ShapeRow`, `ShapeSource`), `skips_root_model`, "
            "`reuse_candidate_key`, `stdout_fingerprint`, `STALE_DEDUP_KEYS`, `ReuseGroups` (`site_models_last`, "
            "`typed_map_values_last`, `yields_to`, `canonical_pair`)"
        ),
        callers=(
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_passes/plans.py"),
            Caller("parser/_passes/settle.py"),
            Caller("parser/_stdout_repair.py"),
            Caller("parser/base.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what becomes of a duplicate that deduplication or reuse found, in the slot of the user that found it: it "
            "leaves the output and every user, in any module, names the equal canonical model and records the null of "
            "the schema it named; a duplicate that reuse removes instead of subclassing it keeps the tags of the "
            "unions that named it (`keeps_duplicate_tags`), and the children of a merged model take their bases once "
            "each as the user's row tells them apart (`ShapeRow.base_dedup`); after a merge or a subclass, every model "
            "that inherits the canonical model or the subclass, however distant, and whose bases Python would refuse "
            "(a base twice, an order C3 cannot merge: `model/base.py:python_base_classes`, not for a TypedDict, which "
            "merges its bases itself) lists them once each, descendants first (`settle_python_bases`); reuse removes "
            "an Enum, the model of a typed map value, every duplicate under `--collapse-reuse-models` and, in tree "
            "scope, every duplicate the output's models cannot inherit "
            "(`SUPPORTS_TREE_SCOPE_REUSE_MODEL_INHERITANCE`), and makes any other an empty subclass of the canonical "
            "model in its place, which the users of its module (of every module under single-model splitting) name; "
            "the canonical model records each duplicate merged into it either way, read by "
            "`replace_merged_unique_list_to_set`"
        ),
        homes=(
            Home("parser/_passes/_shared.py", "merge_duplicate"),
            Home("parser/_passes/_shared.py", "removes_reuse_duplicate"),
            Home("parser/_passes/_shared.py", "subclass_duplicate"),
            Home("parser/_passes/_shared.py", "merged_models"),
            Home("parser/_passes/_shared.py", "settle_python_bases"),
            Home("model/base.py", "_REUSE_PATH_SUFFIX"),
            Home("model/base.py", "DataModel.create_reuse_model"),
            Home("_target_binding.py", "_Binder.source"),
            Home("_target_binding.py", "_Binder.reused"),
        ),
        core=(
            "`parser/_passes/_shared.py`: `merge_duplicate`, `removes_reuse_duplicate`, `subclass_duplicate`, "
            "`merged_models`, `settle_python_bases`; the path suffix of the subclass, "
            "`model/base.py:_REUSE_PATH_SUFFIX` (written by `DataModel.create_reuse_model`), and the model it "
            "replaced, `DataModel.reused_reference` (read by `_target_binding.py:_Binder.source` and `_Binder.reused`, "
            "wherever a later step moved either model)"
        ),
        callers=(
            Caller("parser/_passes/modules.py"),
            Caller("parser/_passes/structure.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which values of a `const` or an `enum` meet the length, bound and `multipleOf` keywords beside them that "
            "the field does not write (the `Literal` of a Pydantic field or root that writes a keyword keeps its "
            "values), and which keywords the values decide, so msgspec leaves them out silently; no value left keeps "
            "them as written with the unsatisfiable warning"
        ),
        homes=(
            Home("_constraint_applicability.py", "literal_check"),
            Home("_constraint_applicability.py", "LITERAL_DECIDABLE_KEYWORDS"),
        ),
        core="`_constraint_applicability.py`: `literal_check`, `LITERAL_DECIDABLE_KEYWORDS`",
        callers=(Caller("parser/_value_keywords.py"),),
    ),
    DecisionHome(
        decision=(
            "whether a JSON value is a number: an int or a float, a `bool` being none (the generated runtime keeps its "
            "own copy, `_runtime/model_codecs/media.py:json_number`, as it never imports the generator)"
        ),
        homes=(Home("_constraint_applicability.py", "json_number"),),
        core="`_constraint_applicability.py:json_number`",
        callers=(Caller("_recommend/_signals.py"),),
        unrouted=(
            Caller("_option_names.py", "toml_text", "the dispatch that tells a bool before a number"),
            Caller(
                "_json_schema.py",
                "literal_value_kind",
                (
                    "not yet routed: the kind of a value, which the JSON equality of a number reads, as the "
                    "constraint leaf does not import that leaf"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a JSON value is an integer: an int, a `bool` being none (the generated runtime keeps its own "
            "copy, `_runtime/model_codecs/media.py:json_integer`)"
        ),
        homes=(Home("_constraint_applicability.py", "json_integer"),),
        core="`_constraint_applicability.py:json_integer`",
        callers=(
            Caller("_builtin_formatter.py"),
            Caller("parser/_value_keywords.py"),
            Caller("types.py"),
        ),
        unrouted=(
            Caller("_client/protocols.py"),
            Caller("_client/config.py"),
            Caller("parser/avro.py"),
            Caller("python_literal.py"),
            Caller(
                "_target_binding.py",
                "",
                "an int of exactly the `int` class (`type(value) is int`) refuses its subclasses too",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the least or greatest integer that a `ge`, `gt`, `le` or `lt` bound admits, as the `ge` or `le` that says "
            "so: the ceiling or floor of the bound, one more or less for an exclusive one; the schema models read the "
            'decimal that is written (`arithmetic="exact"`), the check of a msgspec union reads the float it is '
            '(`arithmetic="float"`, row `legacy-msgspec-float-bounds`), or the decimal the schema writes under '
            "`--read-msgspec-union-bounds-exactly` (`union_bound_arithmetic`)"
        ),
        homes=(
            Home("_constraint_applicability.py", "integer_bound"),
            Home("_constraint_applicability.py", "union_bound_arithmetic"),
        ),
        core="`_constraint_applicability.py`: `integer_bound`, `union_bound_arithmetic`",
        callers=(
            Caller("model/msgspec.py"),
            Caller("types.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether the instances of a model hash by value: a set item model keeps the builtin hash of its class "
            "where the backend lets set item models keep it and no `--additional-imports` may shadow the builtin "
            "annotations, the first class of its chain (the model and the generated models it inherits from, walked "
            "over the reference graph) that sets `frozen` freezes it, every class of the chain is the backend's own "
            "class without a custom base class, class code or custom templates, and the values validated for each "
            "field hash as builtin values; any other set item model hashes by identity (`__hash__ = object.__hash__`); "
            "a dict key that names a root model whose chain does not freeze it, and that checks nothing beyond its "
            "root type, takes the root type; an array can be a set where some value of its items hashes (a list, "
            "sequence, set, dict or mapping as it is written takes none, a tuple one where each position does, a union "
            "one where a member does, None and any other type do, a model whose instances never hash none: a "
            "TypedDict, a dataclass or msgspec Struct that compares by value without being frozen, without "
            "`unsafe_hash`, class code, a custom base class or templates, and a RootModel written as an alias)"
        ),
        homes=(
            Home("model/_decisions/hashability.py", "set_items_may_keep_builtin_hash"),
            Home("model/_decisions/hashability.py", "keeps_builtin_hash"),
            Home("model/_decisions/hashability.py", "frozen_by_config"),
            Home("model/_decisions/hashability.py", "HashClassFacts"),
            Home("model/_decisions/hashability.py", "dict_key_takes_root_type"),
            Home("model/_decisions/hashability.py", "field_value_hashes"),
            Home("model/_decisions/hashability.py", "value_hashes"),
            Home("model/_decisions/hashability.py", "ValueHashFacts"),
            Home("model/_decisions/hashability.py", "set_items_can_hash"),
            Home("model/_decisions/hashability.py", "SetItemFacts"),
        ),
        core=(
            "`model/_decisions/hashability.py`: `set_items_may_keep_builtin_hash`, `keeps_builtin_hash`, "
            "`frozen_by_config` (`HashClassFacts`), `dict_key_takes_root_type`, `field_value_hashes`, `value_hashes` "
            "(`ValueHashFacts`), `set_items_can_hash` (`SetItemFacts`), `instances_never_hash`"
        ),
        callers=(
            Caller("model/base.py"),
            Caller("model/pydantic_v2/base_model.py"),
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_passes/backend_config.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether `--collapse-root-models` keeps a root model named at a site that names it or inlines it there (it "
            "stays named without a root field, when a model-level `--type-overrides` key replaces it, where the text "
            "of an `x-python-type` names it, when circular, "
            "with runtime object rules, as the item of a set or frozen set where no value of its root type hashes, as "
            "the `Literal` type alias of an enum under `--keep-enum-literal-aliases`, with constraints its holder's "
            "type would not carry (the type alias of an item-count site, an array that was inline there up to 0.89.0, "
            "keeps its counts itself, so only the models it reaches count), with a constrained map, under "
            "`--field-constraints` with constraints beside a dict, union or list of the holder (unless, under "
            "`--collapse-constrained-root-models-as-annotated`, the member, item or value it is takes a string type "
            "that writes them in `Annotated`), where its root type names a model other than such an alias and no name "
            "strategy is set, and as a list item where the parser does not collapse those, which GraphQL does not), "
            "and whether the later holders of a root model that the `parent` strategy collapsed at its first holder "
            "name its inner model too; row `legacy-predicted-rename` keeps such a root model for its later holders, as "
            "0.86.0 did, where the run renames colliding types and both models are written in one module, until "
            "`settle_kept_parent_roots` reads the final class names"
        ),
        homes=(
            Home("model/_decisions/collapse_eligibility.py", "keeps_root_model_named"),
            Home("model/_decisions/collapse_eligibility.py", "CollapseSiteFacts"),
            Home("model/_decisions/collapse_eligibility.py", "KeepRule"),
            Home("model/_decisions/collapse_eligibility.py", "later_holders_follow"),
            Home("model/_decisions/collapse_eligibility.py", "LaterHolderFacts"),
        ),
        core=(
            "`model/_decisions/collapse_eligibility.py`: `keeps_root_model_named` (`CollapseSiteFacts`, `KeepRule`), "
            "`later_holders_follow` (`LaterHolderFacts`)"
        ),
        callers=(Caller("parser/_passes/modules.py"),),
    ),
    DecisionHome(
        decision=(
            "how the constraints of two fields overlay (the overriding values win): the class of the result comes from "
            "the first given argument (inherited field copies) or the first `ConstraintsBase` (collapsing root models, "
            "`ConstraintsBase.merge_constraints`)"
        ),
        homes=(Home("model/base.py", "_overlay_constraints"),),
        core="`model/base.py:_overlay_constraints`, rows `first-given` and `first-constraints`",
        callers=(Caller("parser/_field_copies.py"),),
    ),
    DecisionHome(
        decision=(
            "whether a root field constrains its value: row `declared` when its constraints set a value "
            "(`ConstraintsBase.has_constraints`), row `with-consumed` also when its type or a direct member of it "
            "writes a keyword itself"
        ),
        homes=(
            Home("model/base.py", "_has_root_field_constraints"),
            Home("model/base.py", "_RootConstraintRow"),
        ),
        core="`model/base.py:_has_root_field_constraints` (`_RootConstraintRow`)",
        callers=(
            Caller("_target_binding.py"),
            Caller("parser/_passes/modules.py"),
            Caller("parser/base.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the kind of a JSON value (a bool is no int) and its JSON type, none for a value outside JSON, which only "
            "a schema built in Python holds; row of `json_type`: outside JSON a Decimal is a number and any other "
            "value an array"
        ),
        homes=(
            Home("_json_schema.py", "literal_value_kind"),
            Home("_json_schema.py", "json_value_type"),
            Home("_json_schema.py", "json_type"),
        ),
        core="`_json_schema.py`: `literal_value_kind`, `json_value_type`, `json_type`",
        callers=(
            Caller("_client/pagination.py"),
            Caller("_client/polling.py"),
            Caller("_target_binding.py"),
            Caller("model/_decisions/enum_kind.py"),
            Caller("model/_decisions/literal_default.py"),
            Caller("model/_decisions/msgspec_str_like.py"),
            Caller("model/_decisions/tag_value.py"),
            Caller("parser/_passes/imports.py"),
            Caller("parser/_schema_reading.py"),
            Caller("parser/_str_like_unions.py"),
            Caller("parser/_value_keywords.py"),
            Caller("parser/avro.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the kind of a const or enum value, the kinds of the members an enum class holds (its value base, or the "
            "values as written without the aliases of earlier members), and whether a `Literal` or a msgspec tag holds "
            "it, so which values a type is written in place of, admitting others"
        ),
        homes=(
            Home("model/_decisions/enum_kind.py", "enum_member_kinds"),
            Home("model/_decisions/enum_kind.py", "is_literal_kind"),
            Home("model/_decisions/enum_kind.py", "is_tag_kind"),
            Home("model/_decisions/enum_kind.py", "values_no_literal_holds"),
        ),
        core=(
            "`model/_decisions/enum_kind.py`: `enum_member_kinds`, `is_literal_kind`, `is_tag_kind`, "
            "`values_no_literal_holds`, over `literal_value_kind` (the row above)"
        ),
        callers=(
            Caller("model/_decisions/literal_default.py"),
            Caller("model/_decisions/tag_value.py"),
            Caller("parser/_passes/imports.py"),
            Caller("parser/_tag_plan.py"),
            Caller("parser/_value_keywords.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the JSON equality of two values: a bool is no number, `1 == 1.0`, NaN equals NaN, arrays and objects item "
            "by item, an instance of a subclass of `int`, `float` or `str` (an `IntEnum` or `StrEnum` member of a "
            "schema built in Python) as the value of that type it holds, a value outside JSON equal to nothing; it is "
            "the equality of their keys, by which values are also found; the rows of enum member lookups are the "
            "parameters of the key: `legacy-exact-type-key` (`exact_types`) and `legacy-python-equality-fallback` "
            "(`python_items`)"
        ),
        homes=(
            Home("_json_schema.py", "json_value_key"),
            Home("_json_schema.py", "json_values_equal"),
        ),
        core="`_json_schema.py`: `json_value_key`, `json_values_equal`",
        callers=(
            Caller("model/enum.py"),
            Caller("parser/_all_of_values.py"),
            Caller("parser/_inherited_schemas.py"),
            Caller("parser/_intersection.py"),
            Caller("parser/_schema_validators.py"),
            Caller("parser/jsonschema.py"),
        ),
        unrouted=(
            Caller(
                "model/pydantic_v2/root_model.py",
                "RootModel.add_literal_validation",
                (
                    "the JSON literal check a generated root model carries writes its own key, as generated "
                    "code cannot import the home"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "discriminator tags: which value tags a union variant (L1 branch literals, L5 tag fields, L6 redeclared "
            "tag fields), which field holds the tag property, which schemas a mapping path names, which value a "
            "mapping key names, how tags are told apart, and the `tag` and `tag_field` of a msgspec Struct; today's "
            "disagreements are named `legacy-*` rows, each deleted by its fix: the L6 redeclared tag field read only "
            "as a one-value `Literal` (`legacy-literal-only`), the tag field of a nested or inline variant read "
            "without the root model its type names (`legacy-nested-root-model-tag`), `1 == True` at L5 and L6 but not "
            "at L1 (`legacy-python-equality`), the redeclared tag field picked in string-hash order when both its "
            "names are tag fields (`legacy-hash-order`), msgspec `tag_field` by Python name without "
            "`--use-msgspec-tagged-unions` (`legacy-python-name`), the L1 tag property replacing a declared one "
            "(`legacy-literal-property-replaces-declared`), the wider mapping-path keys of the msgspec layout "
            "prediction (`legacy-any-key`), and a variant a mapping names taking only its keys, not the other values "
            "its tag field admits, without `--use-unmapped-variant-tag-values` (`legacy-mapped-tags-only`); a variant "
            "whose tag field admits several values takes those no mapping key and no other variant claim "
            "(`own-field-values`), a msgspec Struct, which takes one tag, only where they are one or where it has no "
            "name (an inline variant); a null the tag field admits is no tag at L5"
        ),
        homes=(
            Home("model/_decisions/tag_value.py", "field_tag"),
            Home("model/_decisions/tag_value.py", "variant_tags"),
            Home("model/_decisions/tag_value.py", "tag_field_matches"),
            Home("model/_decisions/tag_value.py", "tag_field_kept"),
            Home("model/_decisions/tag_value.py", "redeclared_tag_field"),
            Home("model/_decisions/tag_value.py", "mapped_tags"),
            Home("model/_decisions/tag_value.py", "mapping_path_keys"),
            Home("model/_decisions/tag_value.py", "schema_path_keys"),
            Home("model/_decisions/tag_value.py", "mapping_key_tag"),
            Home("model/_decisions/tag_value.py", "tag_key"),
            Home("model/_decisions/tag_value.py", "same_tag"),
            Home("model/_decisions/tag_value.py", "same_tags"),
            Home("model/_decisions/tag_value.py", "distinct_tags"),
            Home("model/_decisions/tag_value.py", "union_tag_values"),
            Home("model/_decisions/tag_value.py", "tagged_union_discriminator"),
            Home("model/_decisions/tag_value.py", "struct_tag_field"),
            Home("model/_decisions/tag_value.py", "struct_tag_conflicts"),
            Home("model/_decisions/tag_value.py", "struct_tag_clash"),
            Home("model/_decisions/tag_value.py", "struct_tag_options"),
            Home("model/_decisions/tag_value.py", "struct_discriminator_tag"),
            Home("model/_decisions/tag_value.py", "enum_tag_literal"),
            Home("model/_decisions/tag_value.py", "enum_tag_members"),
            Home("model/_decisions/tag_value.py", "enum_tag_as_values"),
        ),
        core=(
            "`model/_decisions/tag_value.py`: `field_tag`, `variant_tags`, `tag_field_matches`, `tag_field_kept`, "
            "`redeclared_tag_field`, `mapped_tags` (`mapping_path_keys`, `schema_path_keys`), `mapping_key_tag`, "
            "`tag_key` (`same_tag`, `same_tags`, `distinct_tags`), `union_tag_values`, `tagged_union_discriminator`, "
            "`struct_tag_field`, `struct_tag_conflicts`, `struct_tag_clash`, `struct_tag_options`, "
            "`struct_discriminator_tag`, `enum_tag_literal`, `enum_tag_members`, `enum_tag_as_values`"
        ),
        callers=(
            Caller("_client/codec_plan.py"),
            Caller("model/msgspec.py"),
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_passes/cross_module.py"),
            Caller("parser/_passes/modules.py"),
            Caller("parser/_tag_plan.py"),
            Caller("parser/_union_tags.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the tag plan: which fields are union sites (a discriminator object naming a property), and what the tag "
            "passes recorded in a parse (the tags each variant keeps from the first union that tags it, or under "
            "`--merge-shared-variant-tags` every tag the unions give it, read from every union once the variants it "
            "nests have tags, the inline variants that take the tag they inherit, the fields a union with a reused "
            "variant annotates, the msgspec unions that wait for later modules, what became of the structs below "
            "tagged bases, and the union tags reuse compares); each pass keeps its slot, so today's timing is named "
            "`legacy-*` rows, each kept for good as the default output (fix `keep` in the table below): a union is "
            "tagged when its module is processed (`legacy-decide-in-union-module`), a variant keeps the tags of the "
            "first union that tags it (`legacy-tag-from-earlier-union`), the inline variants are decided at the first "
            "collapse or apply that asks (`legacy-inline-variants-at-first-ask`), L4 layout flattening reads a "
            "superset of the msgspec tag fields (`legacy-predicted-tag-names`), and the union `--collapse-root-models` "
            "inlines as list items is checked by the Python names of its variants' tag fields where L5 checks one that "
            "writes `discriminator=` by the schema's names (`legacy-collapse-python-name-mode`); the L5 decisions, "
            "which the passes write through the store in the order they read them: whether a union can be tagged, the "
            "Python name of its tag field, the tags of each variant and the form each tag field takes, which msgspec "
            "unions take struct tags, and which `discriminator=` Pydantic cannot build once every module wrote its "
            "tags (the lone variant of a union without a tag, a variant whose tag field admits None or reads its tag "
            "through a RootModel on a target before Pydantic 2.13, a variant whose root has a default, two choices "
            "that hold one tag in the tag fields that were written); the L6 decision, which L6 writes the same way, "
            "base by base in the order of the reference graph: which msgspec structs below tagged bases take the tags "
            "their fields redeclare, opt out of the tag they inherit, or declare the fields of their bases; the class "
            "constants of a backend these read are the rows of `TagCapabilities` (`variant_takes_tag`, "
            "`writes_argument`, `struct_tags`, `bool_tags`, `literal_holds_members`, `flattens_layouts`), a variant's "
            "from its own class"
        ),
        homes=(
            Home("parser/_tag_plan.py", "UnionSite"),
            Home("parser/_tag_plan.py", "union_site"),
            Home("parser/_tag_plan.py", "iter_union_sites"),
            Home("parser/_tag_plan.py", "TagPlan"),
            Home("parser/_tag_plan.py", "VariantTags"),
            Home("parser/_tag_plan.py", "UnionTagDecision"),
            Home("parser/_tag_plan.py", "TagPlan.inline_variant_tags"),
            Home("parser/_tag_plan.py", "TagPlan.merged_variant_tags"),
            Home("parser/_tag_plan.py", "TagPlan.record_variant_tags"),
            Home("parser/_tag_plan.py", "TagPlan.record_collapsed_tags"),
            Home("parser/_tag_plan.py", "TagPlan.record_settled"),
            Home("parser/_tag_plan.py", "TagCapabilities"),
            Home("parser/_tag_plan.py", "tag_capabilities"),
            Home("parser/_tag_plan.py", "site_names"),
            Home("parser/_tag_plan.py", "shared_site_names"),
            Home("parser/_tag_plan.py", "field_namer"),
            Home("parser/_tag_plan.py", "_SiteReading"),
            Home("parser/_tag_plan.py", "_site_reading"),
            Home("parser/_tag_plan.py", "_SITE_MODES"),
            Home("parser/_tag_plan.py", "site_mode"),
            Home("parser/_tag_plan.py", "collapsed_item_site"),
            Home("parser/_tag_plan.py", "_tag_fields_of"),
            Home("parser/_tag_plan.py", "_own_tag_fields"),
            Home("parser/_tag_plan.py", "_inherited_tag_fields"),
            Home("parser/_tag_plan.py", "TagFieldOrder"),
            Home("parser/_tag_plan.py", "_inherited_models"),
            Home("model/base.py", "_walk_bases_first"),
            Home("model/base.py", "DataModel.iter_all_fields"),
            Home("parser/_tag_plan.py", "site_validity"),
            Home("parser/_tag_plan.py", "has_any_variant"),
            Home("parser/_tag_plan.py", "nested_variant_tags"),
            Home("parser/_tag_plan.py", "UnionView"),
            Home("parser/_tag_plan.py", "TagReading"),
            Home("parser/_tag_plan.py", "iter_tag_field_decisions"),
            Home("parser/_tag_plan.py", "KeptTagField"),
            Home("parser/_tag_plan.py", "RetypedTagField"),
            Home("parser/_tag_plan.py", "mapped_struct_tag"),
            Home("parser/_tag_plan.py", "appended_takes_struct_tag"),
            Home("parser/_tag_plan.py", "tag_msgspec_unions"),
            Home("parser/_tag_plan.py", "MsgspecUnion"),
            Home("parser/_tag_plan.py", "settle_site"),
            Home("parser/_tag_plan.py", "iter_unbuildable_inlined_unions"),
            Home("parser/_tag_plan.py", "_settle_choices"),
            Home("parser/_tag_plan.py", "_shares_written_tag"),
            Home("parser/_tag_plan.py", "_variant_carries_tag"),
            Home("parser/_tag_plan.py", "_class_tag_field"),
            Home("parser/_tag_plan.py", "iter_struct_tag_decisions"),
            Home("parser/_tag_plan.py", "StructTagDecision"),
            Home("parser/_tag_plan.py", "declared_union_tags"),
            Home("parser/_tag_plan.py", "possible_tag_names"),
        ),
        core=(
            "`parser/_tag_plan.py`: `UnionSite`, `union_site`, `iter_union_sites`, `TagPlan` (`VariantTags`, "
            "`UnionTagDecision`, `inline_variant_tags`, `merged_variant_tags`, `record_variant_tags`, "
            "`record_collapsed_tags`, `record_settled`), `TagCapabilities` (`tag_capabilities`), `site_names`, "
            "`shared_site_names` (`field_namer`), `_SiteReading` (`_site_reading`, the mode columns `_SITE_MODES` by "
            "`writes_argument`, `site_mode`), `collapsed_item_site`, `_tag_fields_of` (the fields of a variant that "
            "hold the tag property: those it declares, `_own_tag_fields`, then those it inherits, "
            "`_inherited_tag_fields`, model by model in an order of `TagFieldOrder`: `nearest-first`, with the rows "
            "`legacy-root-most-first` and `legacy-direct-bases-first`; the models in that order are "
            "`_inherited_models`, whose root-most order is `model/base.py:_walk_bases_first`, the walk of "
            "`DataModel.iter_all_fields`), `site_validity` (`has_any_variant`), `nested_variant_tags`, `UnionView` "
            "(`TagReading`), `iter_tag_field_decisions` (`KeptTagField`, `RetypedTagField`), `mapped_struct_tag`, "
            "`appended_takes_struct_tag`, `tag_msgspec_unions` (`MsgspecUnion`), `settle_site` and "
            "`iter_unbuildable_inlined_unions` (`_settle_choices`, `_shares_written_tag`, `_variant_carries_tag`, "
            "`_class_tag_field`), `iter_struct_tag_decisions` (`StructTagDecision`), `declared_union_tags`, "
            "`possible_tag_names`"
        ),
        callers=(
            Caller("parser/_passes/cross_module.py"),
            Caller("parser/_passes/modules.py"),
            Caller("parser/_passes/plans.py"),
            Caller("parser/_passes/structure.py"),
            Caller("parser/base.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the type a const takes, and the default, required and nullability of a field fixed to one value: by its "
            "`const`, by one `Literal` under `--use-one-literal-as-default`, or as a discriminator tag (an optional "
            "tag is its field's default where Pydantic rejects one, a tag whose type L5 writes is required); today's "
            "disagreements are named `legacy-*` rows, each deleted by its fix: a required or defaulted const drops the "
            "null its schema admits (`legacy-const-drops-null`, #4873), an optional const that no `Literal` holds is "
            "not nullable either (`legacy-const-without-literal-not-null`), a msgspec const is never nullable and "
            "takes no default (`legacy-msgspec-const-not-null`), and a one-literal default drops the null of a `type` "
            "list that a tag keeps (`legacy-one-literal-drops-type-null`)"
        ),
        homes=(
            Home("model/_decisions/literal_default.py", "decide_literal_default"),
            Home("model/_decisions/literal_default.py", "const_type"),
        ),
        core="`model/_decisions/literal_default.py`: `decide_literal_default`, `const_type`",
        callers=(
            Caller("model/base.py"),
            Caller("model/msgspec.py"),
            Caller("parser/_passes/modules.py"),
            Caller("parser/_value_keywords.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which members a union holds, in which order, whether it writes None itself, and how it writes them: each "
            "builder passes its row (`declared` for the jsonschema and OpenAPI builders, `ordered` for msgspec field "
            "hints with None and `UNSET` as members), render preparation rewrites the union around a quoted container "
            "under `flattened` (a member that only groups its members gives them its place, and every member's None "
            "moves to the union), every `DataType` drops a member that admits any value and null beside another member "
            "and takes its None (`constructed`), and rendering keeps each written member once and takes over the None "
            "of its members; today's disagreements are named `legacy-*` rows, each deleted by its fix: the branches "
            "beside `array` of a type array go before it (`legacy-non-array-first`), the member collapse replaces goes "
            "last (`legacy-replacement-last`), the GraphQL union template writes `Union[...]` whatever the union "
            "operator (`legacy-graphql-template`), rendering compares a member's text before stripping its None "
            "(`legacy-dedup-before-strip`), and Pydantic writes `MISSING` after the rendered hint, keeping a union in "
            "it nested (`legacy-missing-appended`)"
        ),
        homes=(
            Home("model/_decisions/union_assembly.py", "assemble_union"),
            Home("model/_decisions/union_assembly.py", "MemberFacts"),
            Home("model/_decisions/union_assembly.py", "UnionPolicy"),
            Home("model/_decisions/union_assembly.py", "UnionPlan"),
            Home("model/_decisions/union_assembly.py", "merge_members"),
            Home("model/_decisions/union_assembly.py", "join_union"),
        ),
        core=(
            "`model/_decisions/union_assembly.py`: `assemble_union` (`MemberFacts`, `UnionPolicy`, `UnionPlan`), "
            "`merge_members`, `join_union`"
        ),
        callers=(
            Caller("_target_binding.py"),
            Caller("model/msgspec.py"),
            Caller("model/pydantic_v2/base_model.py"),
            Caller("parser/_passes/type_aliases.py"),
            Caller("parser/generation.py"),
            Caller("parser/graphql.py"),
            Caller("types.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the type of an object map: one dict with the key type of its patterns or `propertyNames` and the union of "
            "the value types of its key classes, the null and the other types of its type array (an L1 builder over "
            "raw keywords of the map object, not a pure core); an `additionalProperties` schema that asserts something "
            "admits the keys outside the patterns, which makes the keys those of `propertyNames` or `str`, except for "
            "msgspec, which keeps its 0.86.0 type until msgspec union fallbacks are decided as a whole (capability "
            "`DataModel._DECODES_VALUE_UNIONS` through `model/output.py:OutputModelContext.decodes_value_unions`)"
        ),
        homes=(Home("parser/jsonschema.py", "JsonSchemaParser._parse_object_map"),),
        core="`parser/jsonschema.py:JsonSchemaParser._parse_object_map`",
        callers=(
            Caller("parser/_object_maps.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what the class body writes after a field's annotation (its call, its default, or nothing) and what that "
            "gives the model's constructor (a default value or factory, whether the field takes part, whether it must "
            "be given a value: required, its default not kept beside it under `--use-default`), per output row "
            "(`model`, `dataclass`, `pydantic-dataclass`, `msgspec`), classified when a pass reads it; row "
            "`legacy-stdlib-annotated` (a stdlib dataclass `field(...)` under `--use-annotated` counts as unassigned); "
            "the written assignment is read with the nested-model default factories it has then, before L6 records the "
            "recursive paths that drop them (`legacy-nested-factory-at-read`)"
        ),
        homes=(
            Home("model/_decisions/assignment.py", "classify_assignment"),
            Home("model/_decisions/assignment.py", "participates_in_constructor"),
            Home("model/_decisions/assignment.py", "excluded_from_init"),
            Home("model/_decisions/assignment.py", "requires_value"),
            Home("model/_decisions/assignment.py", "struct_assigned"),
            Home("model/_decisions/assignment.py", "written_data"),
            Home("model/_render_plan.py", "AssignmentFacts"),
            Home("model/base.py", "_default_state"),
            Home("model/_decisions/assignment.py", "DefaultState"),
        ),
        core=(
            "`model/_decisions/assignment.py`: `classify_assignment`, `participates_in_constructor`, "
            "`excluded_from_init`, `requires_value`, `struct_assigned`, `written_data`; the record "
            "`model/_render_plan.py:AssignmentFacts`; `model/base.py:_default_state` (a default is none given, `None` "
            "or another value: `DefaultState`)"
        ),
        callers=(
            Caller(
                "model/dataclass.py",
                "_has_constructor_default",
                (
                    "it reads nested mapping defaults and skips rendering structured values, which is left out "
                    "of this decision"
                ),
            ),
            Caller("_target_binding.py"),
            Caller("model/dataclass.py"),
            Caller("model/msgspec.py"),
            Caller("model/pydantic_base.py"),
            Caller("model/pydantic_v2/base_model.py"),
            Caller("model/pydantic_v2/dataclass.py"),
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_passes/defaults.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which model or field an option keyed by a class name, `<class>.<field>` or a field name applies to, per "
            "option at the pass that reads it and under the names models have there: the order of the keys "
            "(`<class>.<field>` before `field`), the class part of a key (the pairs it splits into at its dots: row "
            "`every-dot`, `first-dot` for `--type-overrides`), model-level against scoped `--type-overrides` keys, and "
            "which of a model's names the class part is compared with (`class_key` rows `predicted`, `reference-name`, "
            "`original-name`, `class-name`, named where a model is looked up; `model_type_override` row `class-name` "
            "for a model-level `--type-overrides` key, read by the removal, the references and the bases alike); row "
            "`legacy-reparse-for-final-names` keeps the options read while models are built on the name a model is "
            "created under, and parses again with the final names when a yielding name "
            "that their keys name changed; a key of those options that names the name a rename after L2 "
            "(`GenerationStore.rename_model`) gave a model also names that model: the run records the name by the path "
            "the model had at L2 and parses again, and the lookups of that path compare the key with it after the name "
            "of their row, the template data of the name joining that of the path; the class-name keys of "
            "`--model-name-map` name the models of the output without them: a generation run generates the input "
            "without them first and translates each to the model it names there, by schema path, and every other name "
            "that model had there stays free only for the models that end that run with it"
        ),
        homes=(
            Home("_user_keys.py", "field_keys"),
            Home("_user_keys.py", "class_field_key"),
            Home("_user_keys.py", "class_key"),
            Home("_user_keys.py", "ClassScope"),
            Home("_user_keys.py", "scoped_key"),
            Home("_user_keys.py", "first_present"),
            Home("_user_keys.py", "first_given"),
            Home("_user_keys.py", "mapped_base_class"),
            Home("_user_keys.py", "template_data_keys"),
            Home("_user_keys.py", "model_level_type_override"),
            Home("_user_keys.py", "model_type_override"),
            Home("_user_keys.py", "type_override_classes"),
            Home("_user_keys.py", "ConstructionKeys"),
            Home("_user_keys.py", "class_name_keys"),
            Home("_user_keys.py", "model_name_path_keys"),
            Home("_user_keys.py", "translate_class_keys"),
            Home("_user_keys.py", "ModelNameRecord"),
            Home("_user_keys.py", "ModelNameKeys"),
        ),
        core=(
            "`_user_keys.py`: `field_keys`, `class_field_key`, `class_key`, `ClassScope`, `scoped_key`, "
            "`first_present`, `first_given`, `mapped_base_class`, `template_data_keys`, `model_level_type_override`, "
            "`model_type_override`, `type_override_classes`, `ConstructionKeys`, `class_name_keys`, "
            "`model_name_path_keys`, `translate_class_keys` (over a `ModelNameRecord`, to `ModelNameKeys`)"
        ),
        callers=(
            Caller("_generation.py"),
            Caller("model/base.py"),
            Caller("model/scalar.py"),
            Caller("parser/_field_copies.py"),
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_passes/modules.py"),
            Caller("parser/_passes/plans.py"),
            Caller("parser/_type_overrides.py"),
            Caller("parser/base.py"),
            Caller("parser/jsonschema.py"),
            Caller("parser/openapi.py"),
            Caller("reference.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a model keeps the keys it does not declare (`extra='allow'`), forbids or ignores them: read from "
            "the template data of the model (`DataModel.extra_template_data`, where the parser stored what the "
            "schema's `additionalProperties` and `unevaluatedProperties` say), where `extra_fields` and "
            "`allow_extra_fields` come before the schema's keywords"
        ),
        homes=(Home("model/_decisions/extra_keys.py", "get_config_extra"),),
        core="`model/_decisions/extra_keys.py`: `get_config_extra`",
        callers=(
            Caller("model/pydantic_v2/_config.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "where a run's remote lock lives and its policy: the lockfile option or `datamodel-codegen.lock` in the "
            "default directory (the directory of the pyproject.toml the command line read, or that "
            "`load_pyproject_config()` read for the config of `generate()`; else the working directory on the command "
            "line and the caller's directory in `generate()`), its literal path (the lexical form from the caller's "
            "directory, the working directory on the command line, in every run) and its canonical path (the resolved "
            "form of the literal one, which every run opens, checks and publishes to), and update, locked, verify or "
            "inactive"
        ),
        homes=(
            Home("_lock_plan.py", "default_lock_parent"),
            Home("_lock_plan.py", "remote_lock_plan"),
            Home("_lock_plan.py", "owns_lock_update"),
            Home("_lock_plan.py", "models_lockfile"),
        ),
        core="`_lock_plan.py`: `default_lock_parent`, `remote_lock_plan`, `owns_lock_update`, `models_lockfile`",
        callers=(
            Caller("__main__.py"),
            Caller("_api_generation.py"),
            Caller("_facade.py"),
            Caller("_generation.py"),
            Caller("_target_cli.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a remote lock update is staged for the publication journal: the held directory it is published into, "
            "its private staging (`.datamodel-codegen-lock-`) and the staged file"
        ),
        homes=(
            Home("remote_lock.py", "_open_lock_staging"),
            Home("remote_lock.py", "_staged_lock"),
        ),
        core="`remote_lock.py`: `_open_lock_staging`, `_staged_lock`",
        callers=(
            Caller("__main__.py"),
            Caller("_api_generation.py"),
            Caller("_generation.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a generation's output and model metadata are staged for the publication journal: their private "
            "staging, the options that write there (`output`, `emit_model_metadata`), the held directory each is "
            "published into (an output that is an existing directory at its root, else its parent), an output that is "
            "an existing directory staged as an empty directory (as the models of a target are through "
            "`staged_artifact_path`), and the staged files paired with their targets (a staged directory file by file, "
            "nothing staged pairs nothing); the concrete roots (each artifact's resolved path and concrete parent) are "
            "bound when the caller plans the run (the command line when it plans the job, `generate()` when it "
            "stages); the model metadata pairs as staged, so one that is missing when a run publishes fails the "
            "publication of every file"
        ),
        homes=(
            Home("_publication.py", "artifact_roots"),
            Home("_publication.py", "stage_outputs"),
            Home("_publication.py", "StagedOutputs"),
            Home("_publication.py", "StagedArtifact"),
        ),
        core="`_publication.py`: `artifact_roots`, `stage_outputs`, `StagedOutputs`, `StagedArtifact`",
        callers=(
            Caller("__main__.py"),
            Caller("_generation.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "where a private staging directory beside a target goes, on the filesystem the target is published to: in "
            "the deepest existing parent of the target (a relative target joined to the caller's directory), or beside "
            "the output `around` that contains the target, so a render writes nothing into that output"
        ),
        homes=(Home("_publication.py", "staging_directory_for"),),
        core="`_publication.py`: `staging_directory_for`",
        callers=(Caller("_api_generation.py", "_staging"),),
        unrouted=(
            Caller("_api_generation.py", "_stage", "it stages in the anchor `publication_anchor` holds"),
            Caller("_target_selection.py", "_render", "a render directory under the working directory"),
        ),
    ),
    DecisionHome(
        decision=(
            "where an artifact is staged in its private staging directory: under the target's name, or a default name "
            "(`output`, `model-metadata.json`) for a target without one, created as an empty directory when the caller "
            "asks"
        ),
        homes=(Home("_publication.py", "staged_artifact_path"),),
        core="`_publication.py:staged_artifact_path`",
        callers=(Caller("_api_generation.py"),),
    ),
    DecisionHome(
        decision=(
            "the encoding a generated file of a target run is written in and read back in: models and Python files "
            "(`.py`, `.pyi`) in the model encoding, other text as UTF-8; the planner writes the files of a target in "
            "it, and the generation payload, `generate()`'s returned texts and `--check` decode rendered files in it"
        ),
        homes=(
            Home("_api_generation.py", "file_encoding"),
            Home("_api_generation.py", "artifact_text"),
        ),
        core="`_api_generation.py`: `file_encoding`, `artifact_text`",
        callers=(
            Caller("_target_cli.py"),
            Caller("_target_selection.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the encoding of the text Ruff reads and of the code and messages it writes: UTF-8, as Ruff reads and "
            "writes UTF-8 only; a file written in another encoding is held as UTF-8 while Ruff formats it and written "
            "back in its encoding, and the files of a target are staged for Ruff in UTF-8"
        ),
        homes=(Home("format.py", "_RUFF_ENCODING"),),
        core="`format.py:_RUFF_ENCODING`",
        callers=(
            Caller("_api_generation.py"),
            Caller("format.py", "CodeFormatter._ruff_check"),
            Caller("format.py", "CodeFormatter._run_ruff_command"),
            Caller("format.py", "CodeFormatter.apply_ruff_check_and_format"),
            Caller("format.py", "CodeFormatter.apply_ruff_formatter"),
            Caller("format.py", "CodeFormatter.apply_ruff_lint"),
            Caller("format.py", "_held_as_utf8"),
        ),
        unrouted=(Caller("format.py", "_read_by_ruff", "it reads `utf-8-sig`, as Ruff skips a byte order mark"),),
    ),
    DecisionHome(
        decision=(
            "the deepest existing ancestor of a local path: rows `directory` (an existing directory: the publication "
            "anchor, the remote lock's temporary file, a watch root) and `exists` (any existing path: the parents a "
            "publication creates are the ones below it); the deepest existing path above a path a run creates must be "
            "a directory (`creation_root`: private staging, and the check of `generate()`, the command line and the "
            "target runs that the output, the model metadata and a lock update can be created, which names a regular "
            "file there or a root that does not exist); a root that fails the test (a missing drive) is returned (the "
            "watcher) or raises the caller's error (the remote lock; `missing_root`, which names the root, for the "
            "publication walks)"
        ),
        homes=(
            Home("_paths.py", "existing_ancestor"),
            Home("_paths.py", "missing_root"),
            Home("_paths.py", "creation_root"),
        ),
        core="`_paths.py`: `existing_ancestor`, `missing_root`, `creation_root`",
        callers=(
            Caller("_generation.py"),
            Caller("_publication.py"),
            Caller("remote_lock.py"),
            Caller("watch_dependencies.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "where a local path is published: its concrete parent (its parent with `~` expanded and symlinks resolved) "
            "joined with its last component as written; the journal binds staged files to it and checks it again on "
            "Windows, the remote lock commits to it, the watcher watches it beside the lexical and resolved forms, the "
            "target coordinator stages, shares and collision-checks models at it, and the command line and "
            "`generate()` anchor staged output and model metadata at the concrete parent"
        ),
        homes=(
            Home("_paths.py", "concrete"),
            Home("_paths.py", "concrete_parent"),
        ),
        core="`_paths.py`: `concrete`, `concrete_parent`",
        callers=(
            Caller("_api_generation.py"),
            Caller("_generation.py"),
            Caller("_publication.py"),
            Caller("remote_lock.py"),
            Caller("watch_dependencies.py"),
        ),
        unrouted=(
            Caller(
                "_target_cli.py",
                "_stage_implementations",
                "it resolves an existing services directory to compare it with the output root",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the lexical and the resolved form of a path an option or a caller spells: `~` expanded and a relative "
            "spelling joined to the caller's directory (or the working directory), then its dot components folded as "
            "written (lexical, symlinks kept) or its symlinks resolved (resolved: a symlink loop stays as written on "
            "every Python version, and an existing path whose links lead to nothing that exists, such as `/dev/stdin` "
            "reading a pipe, keeps its lexical form); the path checks of `generate()`, the command line and the target "
            "coordinator compare these forms, the watcher records the lexical form, staging is placed from them, and "
            "the command line reads its path options and `load_pyproject_config` its start path in the resolved form"
        ),
        homes=(
            Home("_paths.py", "lexical"),
            Home("_paths.py", "resolved"),
        ),
        core="`_paths.py`: `lexical`, `resolved`",
        callers=(
            Caller("__main__.py"),
            Caller("_api_generation.py"),
            Caller("_cli_config.py"),
            Caller("_generation.py"),
            Caller("_lock_plan.py"),
            Caller("_project_config.py"),
            Caller("_publication.py"),
            Caller("watch_dependencies.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how two local paths relate: they overlap when one lies inside the other or is the other, compared as "
            "written (`Path.is_relative_to` either way; one inside the other is `Path.is_relative_to` itself), and "
            "they name one file when both exist and reach one inode; the callers choose the forms they compare "
            "(lexical, resolved or both) and what an error of the filesystem means (the path check of `generate()` and "
            "of a direct command raises it; the job and lock checks of the command line, the watcher and the journal's "
            "rollback take it as no match)"
        ),
        homes=(
            Home("_paths.py", "overlaps"),
            Home("_paths.py", "same_file"),
        ),
        core="`_paths.py`: `overlaps`, `same_file`",
        callers=(
            Caller("__main__.py"),
            Caller("_api_generation.py"),
            Caller("_generation.py"),
            Caller("_publication.py"),
            Caller("watch_dependencies.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what a generation wrote at an output path and whether it can replace what the destination holds: a file "
            "is one module, any other existing path a package, nothing written neither; one module pairs with the "
            "destination itself, a package's files with their paths below it; one module cannot replace an existing "
            "directory, a package an existing file, and every run that writes, stages or checks an output (a direct "
            "write, `--check`, `--output-format json`, `--update-lock`, jobs, `generate()` with a lock update, the "
            "models of a target) refuses such a generation with the refusal of a direct write before it copies, "
            "compares or publishes anything; `--diff-against` reads no destination"
        ),
        homes=(
            Home("_paths.py", "output_layout"),
            Home("_paths.py", "output_files"),
            Home("_paths.py", "layout_refusal"),
        ),
        core="`_paths.py`: `output_layout`, `output_files`, `layout_refusal`",
        callers=(
            Caller("__main__.py"),
            Caller("_api_generation.py"),
            Caller("_generation.py"),
            Caller("_output_comparison.py"),
            Caller("_publication.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the Pydantic release that generated models need above an explicit target, which a generation states once, "
            "as a `UserWarning`, for the output it keeps"
        ),
        homes=(
            Home("_requirements.py", "pydantic_floor"),
            Home("_requirements.py", "pydantic_floor_message"),
            Home("_requirements.py", "CONFIG_KEY_REQUIREMENTS"),
        ),
        core=(
            "`_requirements.py`: `pydantic_floor`, `pydantic_floor_message` over the rows (`label`, `config_key`; "
            "`CONFIG_KEY_REQUIREMENTS` is a view of them)"
        ),
        callers=(
            Caller("_generation.py"),
            Caller("parser/_passes/imports.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether Pydantic needs Python's `re` (the `python-re` engine) for a pattern, decided from the static scan "
            "of the Rust grammar: a lookaround and syntax Rust rejects (also a Unicode property it does not implement, "
            "a class escape as the start of a range and counted repetitions past its compiled-size limit, alone by "
            "`_SIZE_THRESHOLDS` or together by `_CERTAIN_THRESHOLDS`), whichever Python's `re` parses it; row `model` "
            "(the config of a model, or of the models that use a type alias keeping string patterns: syntax Rust "
            "rejects counts for the pattern of a string type or a `Literal`, which Pydantic compiles, the string types "
            "read from the constraint table; a verbose pattern is read when it starts with `(?x)` and any other keeps "
            "the default engine), row `adapter` (a schema validator's adapter: also a pattern the scan cannot read, a "
            "verbose pattern; `is_portable_pattern`, a pattern it leaves on the default engine, is what the pattern "
            "conjunction and the allOf value parts read through `patterns_conjoin_on_every_engine`, and the allOf "
            "branch conjunctions as their legacy reading); an allOf value part written at its site, or a value that "
            "leaves out a referenced type, keeps the earlier form where its pattern selects an engine in row `model` "
            "of an output whose models pick one (`pattern_selects_holder_engine`), and on every output where the "
            "value writes an `enum` or `const` (row `legacy-all-of-literal-keeps-python-re-reference`, "
            "`_literal_site_row`); the rows disagree only on a "
            "verbose pattern that Rust accepts; row `legacy-dataclass-overwrites-engine` (a `pydantic_v2.dataclass` "
            "replaces an engine its config names); row `legacy-dataclass-follows-every-reference` (a "
            "`pydantic_v2.dataclass` also reads the patterns of every model its fields reach); a lone surrogate "
            "selects the engine only where every other pattern the config builds holds one too or needs the engine "
            "(#6320), otherwise the config keeps the "
            "default engine and warns"
        ),
        homes=(
            Home("_regex_syntax.py", "pattern_engine"),
            Home("_regex_syntax.py", "selects_python_engine"),
            Home("_regex_syntax.py", "is_portable_pattern"),
            Home("_regex_syntax.py", "patterns_conjoin_on_every_engine"),
            Home("parser/_all_of_values.py", "pattern_selects_holder_engine"),
            Home("parser/_all_of_values.py", "_literal_site_row"),
        ),
        core=(
            "`_regex_syntax.py`: `pattern_engine`, `selects_python_engine`, `is_portable_pattern`, "
            "`patterns_conjoin_on_every_engine`; `parser/_all_of_values.py`: `pattern_selects_holder_engine`, "
            "`_literal_site_row`"
        ),
        callers=(
            Caller("model/pydantic_v2/base_model.py"),
            Caller("model/runtime_validation.py"),
            Caller("parser/_all_of_values.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a schema's `pattern` is written for the regex engines of the output's models "
            "(`OutputKeywords.regex_engines`): left out with a warning where no engine compiles it (Python's `re` "
            "rejects it, and Rust too where Rust is an engine), with each `[` inside a class escaped where only that "
            "makes Rust read it as Python does, else as written; read from the text alone, on each schema object with "
            "a location as it is validated (L1)"
        ),
        homes=(Home("_regex_syntax.py", "read_pattern"),),
        core="`_regex_syntax.py`: `read_pattern`",
        callers=(Caller("parser/_schema_object.py"),),
    ),
    DecisionHome(
        decision=(
            "whether a pattern means the same when each control character in it is written as its escape (`\\n` for a "
            "line feed), which decides a pattern's raw literal: a regex reads `\\t`, `\\n`, `\\f` and `\\r` as the "
            "character each names, except after a backslash and in a verbose pattern, where the character is ignored "
            "or ends a comment, and `\\b` is a word boundary, not a backspace; a pattern for which it does not is "
            "written as the plain literal"
        ),
        homes=(Home("_regex_syntax.py", "control_escapes_keep_meaning"),),
        core="`_regex_syntax.py`: `control_escapes_keep_meaning`",
        callers=(Caller("model/pydantic_v2/types.py"),),
    ),
    DecisionHome(
        decision=(
            "how the config of a Pydantic v2 model takes Python's regex engine once a pattern needs it: "
            '`regex_engine="python-re"` unless the config already names an engine, which the model keeps (row '
            "`legacy-dataclass-overwrites-engine`: a dataclass writes it over the engine its config names); a config "
            "the model takes from a base gives its items first, which only the engine the patterns of a dataclass's "
            "bases select keeps (row `legacy-dataclass-own-config-drops-taken-config`: with "
            "`--keep-inherited-dataclass-config` a dataclass with a config of its own reads and, once every config "
            "is final, writes the items of its first dataclass base it does not set, "
            "`DataClass._store_inherited_configs`); with `--merge-config-of-generated-bases` a model with generated "
            "bases writes the strictest `extra` of them (`_PydanticV2Model._merge_extra_of_bases`; an `extra` the user "
            "set through `--extra-template-data`, or `force_extra_allow`, keeps precedence over it) and a base "
            "whose own config applies the default engine keeps its patterns where the model builds it with "
            "`python-re` (row `legacy-python-engine-marks-every-built-base`: otherwise every base the model "
            "builds is marked, `_PydanticV2Model._bases_keeping_their_engine`); the config is stored with the "
            "items its template writes, which the readers take from there inside a parse"
        ),
        homes=(
            Home("model/pydantic_v2/base_model.py", "_PydanticV2Model._select_python_regex_engine"),
            Home("model/pydantic_v2/base_model.py", "_PydanticV2Model._store_config"),
            Home("model/pydantic_v2/base_model.py", "_PydanticV2Model._rendered_config_items"),
            Home("model/pydantic_v2/base_model.py", "_PydanticV2Model._own_patterns_select_python"),
        ),
        core=(
            "`model/pydantic_v2/base_model.py`: `_PydanticV2Model._select_python_regex_engine`, "
            "`_PydanticV2Model._store_config` (a model's config as a `ConfigDict`, a dataclass's as the mapping), "
            "`_PydanticV2Model._rendered_config_items`, `_PydanticV2Model._own_patterns_select_python` (whether a "
            "model's own patterns select the engine; a dataclass's are also those of the models its fields reach, "
            "`_FOLLOWS_PATTERN_REFERENCES`)"
        ),
        callers=(
            Caller("model/pydantic_v2/dataclass.py"),
            Caller("model/pydantic_v2/root_model.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "targets (`--generate-client`, `--generate-server`): what an API object of an OpenAPI document says "
            "(method, path, parameters, bodies, responses, media, encodings, headers, links, callbacks, servers, "
            "security, schemes), read once where the API walk visits it, then recorded; no `YamlValue` or raw-key read "
            "after the walk (the served-document copier copies the recorded objects); the messages an AsyncAPI message "
            "value stands for, after every `$ref` and `oneOf`, with where each payload schema is and the `$ref` it is "
            "used as (`OpenAPIParser._reference_use`, as an OpenAPI body), recorded where the AsyncAPI walk reaches "
            "them and read by the channel reader (`_asyncapi_connections.py:_Reader.messages`)"
        ),
        homes=(
            Home("parser/asyncapi.py", "AsyncAPIParser._walked_message"),
            Home("_target_binding.py", "TargetAsyncAPIParser"),
            Home("parser/openapi_scope.py"),
        ),
        core=(
            "`parser/openapi_scope.py` (the walk); `parser/asyncapi.py:AsyncAPIParser._walked_message` (the AsyncAPI "
            "messages, recorded by `_target_binding.py:TargetAsyncAPIParser`); planned: `_target_walk.py`"
        ),
        callers=(Caller("_openapi_generation.py"),),
    ),
    DecisionHome(
        decision=(
            "targets: where a `$ref` or a JSON pointer of a loaded document leads (no second `urljoin`/`unquote` "
            "follower in a target)"
        ),
        homes=(
            Home("parser/_schema_graph.py"),
            Home("parser/_api_reference.py"),
            Home("parser/openapi_scope.py"),
        ),
        core="`parser/_schema_graph.py`, `parser/_api_reference.py`, `parser/openapi_scope.py`",
        callers=(Caller("layer:target"),),
    ),
    DecisionHome(
        decision=(
            "which container a node of a type tree is in: the flag of each container slot (`is_frozen_set`, `is_set`, "
            "`is_sequence`, `is_list`, `is_mapping`, `is_dict`, `is_tuple`), the order in which a type hint looks for "
            "the slots it writes as a generic class (the tuple is a form of its own), and the kinds of slot a decision "
            "treats alike: mappings (a dict or a `Mapping`, which writes a key), item containers, sequences (a list or "
            "a `Sequence`), arrays (with the tuple), generic containers, any container, unhashable containers (what "
            "Pydantic validates as a list, a set or a dict) and sets, each without the slots a legacy row leaves out "
            "(`ContainerKind.without`); the class each slot is written as (a builtin or an abstract class of "
            "`collections.abc`, or the alias of `typing` without `--use-standard-collections`; a set, list or dict as "
            "the frozen set, `Sequence` or `Mapping` under `--use-generic-container-types`) and the slot each builtin "
            "container class stands for; the container a class an `x-python-type` names gives a node, its slot and, "
            "under `--use-x-python-type-as-written` where it is compatible with the schema "
            "(`DataType.given_container`), the class it is written as around the schema's item, key and value types, a "
            "tuple with `...`, whose values hash as that class; and the slot of each generic class a target's type "
            "view writes a container as (a `frozenset`, `Sequence` or `Mapping` under `--use-generic-container-types` "
            "reads as the slot that writes it), which the view keeps beside its class (`GenericType.slot`), so an "
            "`--import-overrides` entry that moves where the class is imported from leaves it"
        ),
        homes=(
            Home("_container_kinds.py", "CONTAINER_FLAGS"),
            Home("_container_kinds.py", "WRITTEN_CONTAINERS"),
            Home("_container_kinds.py", "SLOT_CLASSES"),
            Home("_container_kinds.py", "ContainerClass"),
            Home("_container_kinds.py", "written_slot"),
            Home("_container_kinds.py", "abstract_class_module"),
            Home("_container_kinds.py", "BUILTIN_CONTAINERS"),
            Home("_container_kinds.py", "CONTAINER_CLASSES"),
            Home("_container_kinds.py", "GIVEN_CONTAINERS"),
            Home("_container_kinds.py", "GivenContainer"),
            Home("_container_kinds.py", "given_container_of"),
            Home("_container_kinds.py", "hash_slot"),
            Home("_container_kinds.py", "ContainerKind"),
            Home("_container_kinds.py", "ITEM_CONTAINERS"),
            Home("_container_kinds.py", "SEQUENCES"),
            Home("_container_kinds.py", "ARRAYS"),
            Home("_container_kinds.py", "GENERIC_CONTAINERS"),
            Home("_container_kinds.py", "CONTAINERS"),
            Home("_container_kinds.py", "UNHASHABLE_CONTAINERS"),
            Home("_container_kinds.py", "SETS"),
            Home("_container_kinds.py", "LegacyKindRow"),
            Home("types.py", "_container_name"),
            Home("parser/jsonschema.py", "JsonSchemaParser._get_python_type_flags"),
            Home("parser/jsonschema.py", "JsonSchemaParser._container_flags"),
        ),
        core=(
            "`_container_kinds.py`: `CONTAINER_FLAGS`, `WRITTEN_CONTAINERS`, `SLOT_CLASSES` (`ContainerClass`), "
            "`written_slot`, `abstract_class_module`, `BUILTIN_CONTAINERS`, `CONTAINER_CLASSES` (read off "
            "`SLOT_CLASSES`), `GIVEN_CONTAINERS` (`GivenContainer`), `given_container_of`, `hash_slot`, "
            "`ContainerKind` (`node in MAPPINGS`, `ITEM_CONTAINERS`, `SEQUENCES`, `ARRAYS`, `GENERIC_CONTAINERS`, "
            "`CONTAINERS`, `UNHASHABLE_CONTAINERS`, `SETS`), `LegacyKindRow`; `types.py:_container_name` (the class a "
            "written slot is spelled as); `parser/jsonschema.py:JsonSchemaParser` (`_get_python_type_flags`, the slot "
            "an `x-python-type` gives, and `_container_flags`, the class)"
        ),
        callers=(
            Caller("_target_binding.py"),
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_unique_sets.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a `DataType` is copied: a node copy owns its lists and `kwargs` and keeps the private state of its "
            "original (`_copied_node`); a tree copy shares the References it names, registered with them or not and "
            "linked to its holders or not (`_copy_data_type`: `register_references`, `link_parents`); a deep copy "
            "copies the References too and keeps the private state but the `Literal` import alias, with its rendered "
            "None not rendered yet (`DataType.__deepcopy__`)"
        ),
        homes=(
            Home("types.py", "_copied_node"),
            Home("types.py", "_copy_data_type"),
            Home("types.py", "DataType.__deepcopy__"),
        ),
        core="`types.py`: `_copied_node`, `_copy_data_type`, `DataType.__deepcopy__`",
        callers=(
            Caller(
                "parser/base.py", "Parser", "its body binds the copy as the hook parsers override (`_copy_model_type`)"
            ),
            Caller("model/base.py"),
            Caller("model/msgspec.py"),
            Caller("model/pydantic_base.py"),
            Caller("parser/_field_copies.py"),
            Caller("parser/_passes/decide.py"),
            Caller("parser/_passes/modules.py"),
            Caller("parser/_passes/type_aliases.py"),
            Caller("parser/_type_overrides.py"),
            Caller("parser/generation.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a field is copied: a copy owns its data type tree (`_copy_data_type`, or the type its caller built), "
            "its extras, validation aliases and mutable default, and is made with the names and aliases "
            "(`FieldIdentity`) and the other values (`FieldCopyFacts`: required, nullability, constraints, extras, "
            "read/write only, default) its caller gives, so no copy is finished by hand before it is installed"
        ),
        homes=(
            Home("model/base.py", "DataModelFieldBase.copy_owning"),
            Home("parser/_field_copies.py", "_copy_data_model_field"),
            Home("parser/_field_rows.py", "FieldIdentity"),
            Home("parser/_field_rows.py", "FieldCopyFacts"),
        ),
        core=(
            "`model/base.py:DataModelFieldBase.copy_owning`; `parser/_field_copies.py:_copy_data_model_field` (its "
            "typed form); `parser/_field_rows.py`: `FieldIdentity`, `FieldCopyFacts`"
        ),
        callers=(
            Caller(
                "parser/base.py", "Parser", "its body binds the copy as the hook parsers override (`_copy_model_field`)"
            ),
            Caller("parser/graphql.py"),
        ),
        unrouted=(
            Caller("model/typed_dict.py", "TypedDict.all_fields"),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser.parse_object_fields",
                ("the functional-syntax view of the fields, and the field a parser rebuilds from a field's `__dict__`"),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "making a field required where a required name asks for it: its `required`, and under `--use-default` the "
            "default it keeps beside it when it has one (`uses_default_with_required`)"
        ),
        homes=(
            Home("parser/generation.py", "GenerationStore.require_field"),
            Home("parser/generation.py", "GraphBuilder.require_field"),
            Home("parser/_field_rows.py", "uses_default_with_required"),
        ),
        core=(
            "`parser/generation.py:GenerationStore.require_field`, through `GraphBuilder.require_field`; "
            "`parser/_field_rows.py:uses_default_with_required`"
        ),
    ),
    DecisionHome(
        decision=(
            "which data types and models name a `Reference` (its back links, `Reference.children`, in the order they "
            "were added): a data type when it is built, registered as a copy or moved to another reference, and a "
            "model for each base when it is built, come after the other children (`add_child`); a data type that "
            "leaves its reference drops every record of itself (`drop_child`), the type a root-model collapse replaces "
            "drops with every child nothing holds (`drop_child_and_detached`), a type built only to read facts from "
            "drops every node of its tree (`drop_tree`), and disposing a parse forgets them all (`clear_children`); "
            "the children the store redirects, and asks the modules of, are the data types (`data_type_children`: a "
            "data type names its reference through `replace_reference`), the others are the models that inherit it "
            "(`Reference.iter_data_model_children`, which `--use-serialize-as-any` asks for a subclass with fields)"
        ),
        homes=(
            Home("_graph_links.py", "add_child"),
            Home("_graph_links.py", "drop_child"),
            Home("_graph_links.py", "drop_child_and_detached"),
            Home("_graph_links.py", "drop_tree"),
            Home("_graph_links.py", "clear_children"),
            Home("_graph_links.py", "data_type_children"),
            Home("reference.py", "Reference.iter_data_model_children"),
        ),
        core=(
            "`_graph_links.py`: `add_child`, `drop_child`, `drop_child_and_detached`, `drop_tree`, `clear_children`, "
            "`data_type_children`; `reference.py:Reference.iter_data_model_children`"
        ),
        callers=(
            Caller("_target_binding.py"),
            Caller("model/base.py"),
            Caller("model/pydantic_v2/base_model.py"),
            Caller("parser/_rw_split.py"),
            Caller("parser/generation.py"),
            Caller("types.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which field and model hold a data type node (its other back links, through `parent`): a data type is the "
            "holder of its children, its members and then its dict key (`type_children`, the one list of them that "
            "every walk of a type tree reads; `link_members`, which every copy that keeps its parents and every member "
            "msgspec writes again calls, so that collapse sees a dict key as it sees a member), its nearest holder "
            "that is a field, through the data types above it (a field is the holder with "
            "`invalidate_semantic_caches`; a model has no `parent`), its outermost holder (the field's model, or the "
            "top of a chain nothing holds), and the models of a list whose `base_classes` hold a base class node, "
            "which has no `parent` (the store scans its models while its facts are stale and a refresh is deferred, "
            "and reads the base owners its facts index otherwise); a tree its holder lets go of clears the `parent` of "
            "every node (`clear_parents`)"
        ),
        homes=(
            Home("_graph_links.py", "type_children"),
            Home("_graph_links.py", "link_members"),
            Home("_graph_links.py", "nearest_field"),
            Home("_graph_links.py", "chain_root"),
            Home("_graph_links.py", "base_owners"),
            Home("_graph_links.py", "clear_parents"),
        ),
        core=(
            "`_graph_links.py`: `type_children`, `link_members`, `nearest_field`, `chain_root`, `base_owners`, "
            "`clear_parents`"
        ),
        callers=(
            Caller("_parse_memo.py"),
            Caller("model/_field_imports.py"),
            Caller("model/base.py"),
            Caller("model/msgspec.py"),
            Caller("model/pydantic_base.py"),
            Caller("model/pydantic_v2/base_model.py"),
            Caller("parser/_held_null.py"),
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_passes/modules.py"),
            Caller("parser/_passes/type_aliases.py"),
            Caller("parser/_passes/defaults.py"),
            Caller("parser/_type_overrides.py"),
            Caller("parser/_union_constraints.py"),
            Caller("parser/generation.py", "GenerationIndex.inlined_holders_of"),
            Caller("parser/generation.py", "GenerationStore._cache_owners_for_data_type"),
            Caller("parser/generation.py", "_tree_nodes"),
            Caller("types.py"),
        ),
        unrouted=(
            Caller("parser/generation.py", "_walk_tree", "it labels the role and position of each child, another rule"),
        ),
    ),
    DecisionHome(
        decision=(
            "how the generation store indexes the data type occurrences of a model, whether a full build records the "
            "model or a refresh records it again: each occurrence by id, the occurrence its object is found by (the "
            "last in `(owner parse order, id)` order) with the ids of every occurrence of an object that occurs more "
            "than once, the owners of a base class node, and the sites of each target in that order wherever a site is "
            "inserted; an occurrence the model keeps keeps its id, the others take new ids; an id is its slot (a "
            "field's tree or the base list) above a sequence number, so a refresh records only the slots that changed"
        ),
        homes=(
            Home("parser/generation.py", "GenerationIndexBuilder._record_slots"),
            Home("parser/generation.py", "GenerationIndexBuilder._record_data_types"),
            Home("parser/generation.py", "GenerationIndexBuilder._record_fact"),
            Home("parser/generation.py", "GenerationIndexBuilder._index_data_type_object"),
            Home("parser/generation.py", "GenerationIndexBuilder._add_target_site"),
            Home("parser/generation.py", "GenerationIndexBuilder._forget_fact"),
            Home("parser/generation.py", "GenerationIndexBuilder._update_base_owners"),
        ),
        core=(
            "`parser/generation.py:GenerationIndexBuilder._record_slots` (the slots and their sites) and "
            "`_record_data_types` (the ids and facts), with `_record_fact` (`_index_data_type_object`, "
            "`_add_target_site`), `_forget_fact` and `_update_base_owners`"
        ),
        callers=(Caller("parser/generation.py"),),
    ),
    DecisionHome(
        decision=(
            "whether text is a name Python binds (an identifier and no keyword), alone or as a dotted path: row "
            "`target` (the target's identifier characters, for every name the generator writes or checks for the "
            "target, the names an option, template data or a schema extension gives included: "
            "`--schema-validator-base-class-name`, `--validators` field names and functions, `--additional-imports`, "
            "the paths `--base-class`, `--base-class-map`, `--class-decorators` and `--type-overrides` name, "
            "`customBasePath`, `customTypePath`, `x-python-import` (its `qualname`, `native-field` and `symbols` "
            "included), template keys and the bare type names of template data) and `ascii` (Starlette's path "
            "placeholders, the field names the Pydantic resolver keeps as given); whether Python imports a module by a "
            "part of its path: row `target` (a name by the target's rule, the parts `--treat-dot-as-module` writes for "
            "the dots of a name), `keyword` (a keyword alone is refused, the parts written without it) and "
            "`legacy-keyword-directory-kept` (an identifier, a keyword kept)"
        ),
        homes=(
            Home("_target_unicode.py", "is_python_name"),
            Home("_target_unicode.py", "is_dotted_python_name"),
            Home("_target_unicode.py", "is_importable_part"),
        ),
        core="`_target_unicode.py`: `is_python_name`, `is_dotted_python_name`, `is_importable_part`",
        callers=(
            Caller("layer:output-model"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:reference"),
            Caller("layer:shared"),
            Caller("layer:shared-model"),
            Caller("layer:target"),
        ),
    ),
    DecisionHome(
        decision=(
            "the key two names or paths of generated files compare in, as case-insensitive file systems compare them: "
            "NFC, then case-folded by the target's rules (the generated files of an API run, the client's helper names "
            "and webhook packages, the reserved file names `__init__` and the Windows devices, the folded name scopes "
            "of client resources and server routers, the client's resource namespaces); a derived name of generated "
            "API code is written in the NFKC form Python reads an identifier in (`TargetNames.function`, "
            "`TargetNames.pascal`), so two tags Python reads as one name take the duplicate suffix"
        ),
        homes=(
            Home("_target_naming.py", "fold_key"),
            Home("_target_naming.py", "TargetNames"),
        ),
        core="`_target_naming.py`: `fold_key`, `TargetNames`",
        callers=(
            Caller("layer:shared"),
            Caller("layer:target"),
        ),
    ),
    DecisionHome(
        decision=(
            "which names the builtins namespace has, by the static table and never the running interpreter: its "
            "classes and `None`, the names an annotation writes bare, of the target (row `target`: type overrides, "
            "bare type names and the builtins that a module import, a package's submodule or a field hides, where a "
            "name a later Python adds is free for a user's symbol) or of every supported target (row `any-target`: a "
            "`builtins.X` path that some target has is told from an unknown one, and refused for a target without it); "
            "with its functions and constants, the names a field hides (`target_builtin_names`); the public attributes "
            "of `str`, `int`, `float` and `bytes` on the target, which the members of a subclass enum avoid "
            "(`target_builtin_type_attributes`)"
        ),
        homes=(
            Home("_python_target_names.py", "is_builtin_type_name"),
            Home("_python_target_names.py", "target_builtin_names"),
            Home("_python_target_names.py", "target_builtin_type_attributes"),
        ),
        core=(
            "`_python_target_names.py`: `is_builtin_type_name`, `target_builtin_names`, "
            "`target_builtin_type_attributes`"
        ),
        callers=(
            Caller("_python_type_import_registry.py"),
            Caller("parser/_passes/imports.py"),
            Caller("parser/base.py"),
            Caller("reference.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which top-level modules the standard library of the target has, by the static table and never the running "
            "interpreter"
        ),
        homes=(Home("_python_target_names.py", "target_stdlib_module_names"),),
        core="`_python_target_names.py:target_stdlib_module_names`",
        callers=(
            Caller("_builtin_formatter.py"),
            Caller("parser/_type_overrides.py"),
            Caller("types.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how `repr()` writes text and the values that hold it, so that a message quoting a name or path a user "
            "gave and a string literal of generated code read the same on every interpreter: a character that the "
            "newest target prints is itself and any other its escape, by the static tables (`ASSIGNED`, `UNPRINTABLE`) "
            "and never the running interpreter; a string of a class that keeps the `repr()` of `str` is its text (but "
            "row `legacy-str-subclass-host-repr`); a tuple, list, set or dict is written as `repr()` writes it around "
            "the `repr()` of its items (`[...]` inside itself), by the displays that also write a container, a "
            "subclass's too, for `represent_python_value` and `represent_untrusted_python_value`, which sort a set's "
            "items (`_SetOrder`); `pprint` wraps the strings it writes so"
        ),
        homes=(
            Home("_target_unicode.py", "string_repr"),
            Home("python_literal.py", "stable_repr"),
            Home("python_literal.py", "_represent_container"),
            Home("python_literal.py", "stable_pformat"),
        ),
        core=(
            "`_target_unicode.py:string_repr`, `python_literal.py`: `stable_repr`, `_represent_container`, "
            "`stable_pformat`"
        ),
        callers=(
            Caller("__main__.py"),
            Caller("_cli_config.py"),
            Caller("_document_reader.py"),
            Caller("_openapi_wire_plan.py"),
            Caller("_option_names.py"),
            Caller("_option_table.py"),
            Caller("_python_type_annotation.py"),
            Caller("_shared_types.py"),
            Caller("_target_binding.py"),
            Caller("_target_contract.py"),
            Caller("_target_module.py"),
            Caller("dynamic.py"),
            Caller("format.py"),
            Caller("http.py"),
            Caller("imports.py"),
            Caller("json_config.py"),
            Caller("parser/_all_of_values.py", "conjoined_declarations"),
            Caller("parser/_api_reference.py"),
            Caller("parser/_inherited_schemas.py"),
            Caller("parser/_schema_documents.py"),
            Caller("parser/_schema_validators.py"),
            Caller("parser/_tag_plan.py"),
            Caller("parser/asyncapi.py"),
            Caller("parser/avro.py", "_AvroSchemaConverter._build_definition"),
            Caller("parser/avro.py", "_AvroSchemaConverter._convert_schema"),
            Caller("parser/avro.py", "_AvroSchemaConverter._convert_schema_dict"),
            Caller("parser/avro.py", "_AvroSchemaConverter._validate_union"),
            Caller("parser/_avro_defaults.py", "_logical_default_expression"),
            Caller("parser/base.py"),
            Caller("parser/jsonschema.py"),
            Caller("parser/mcp.py"),
            Caller("parser/openapi.py"),
            Caller("parser/protobuf.py"),
            Caller("preset.py"),
            Caller("remote_lock.py"),
            Caller("types.py"),
            Caller("util.py"),
            Caller("validators.py"),
            Caller("layer:entrypoint"),
            Caller("layer:input-model"),
            Caller("layer:output-model"),
            Caller("layer:parser-passes"),
            Caller("layer:reference"),
            Caller("layer:shared-model"),
            Caller("layer:target"),
        ),
        unrouted=(
            Caller(
                "_builtin_line_split.py",
                "_string_split",
                "it splits the text of string literals that already exist and never writes one",
            ),
            Caller("_requirements.py", "", "the requirement table's own error, a leaf that names its ASCII rows"),
            Caller("parser/_all_of_values.py", "schema_signature"),
            Caller("parser/avro.py", "_AvroSchemaConverter._convert_logical_bytes_default"),
            Caller("_recommend/_signals.py", "", "keys that compare values only"),
        ),
    ),
    DecisionHome(
        decision=(
            "the supported target versions and how a dotted version compares: its integer parts (a target Pydantic "
            "version, the minimum of a requirement row), the oldest target Python version (`PythonVersionMin`) and the "
            "newest (`NEWEST_TARGET`: the default target on an interpreter newer than every target, and the target "
            "whose identifier rules accept every identifier)"
        ),
        homes=(
            Home("enums.py", "_version_key"),
            Home("_format_types.py", "PythonVersion.version_key"),
            Home("_format_types.py", "PythonVersionMin"),
            Home("_format_types.py", "NEWEST_TARGET"),
        ),
        core=(
            "`enums.py:_version_key`, `_format_types.py` (`PythonVersion.version_key`, `PythonVersionMin`, "
            "`NEWEST_TARGET`)"
        ),
        callers=(Caller("_requirements.py"),),
    ),
    DecisionHome(
        decision=(
            "the target Python version a generated construct needs, as an option's documentation, a message or an "
            "implied setting names it: the minimum of the construct's row in the requirement table"
        ),
        homes=(Home("_requirements.py", "REQUIREMENTS"),),
        core="`_requirements.py:REQUIREMENTS`",
        callers=(
            Caller("_option_rules.py"),
            Caller("base_config.py"),
            Caller("parser/_type_overrides.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a name that its scope already holds is told apart: the first candidate of the feature's sequence that "
            "the scope does not hold, row `underscore` (`name_1`: fields, target scopes and imports, `_internal` "
            "modules, merged classes, validator functions, import aliases), `joined` (`Name1`: classes of the models "
            "and of target scopes, which take the duplicate name suffix of the model type: its "
            "`--duplicate-name-suffix` entry, the default entry, else the suffix given alone; the exports of an "
            "`__init__.py` whose name a prefixed name of `--all-exports-collision-strategy` takes get none), "
            "`joined-from-2` (`Name2`: converted definitions, schema validator helpers), `underscore-from-2` "
            "(`name_2`: input model definitions, bundled components of the served document), `joined-from-0` (route "
            "slots) and `padded` (`name_`: field-collision import aliases, the starred-parse sentinel)"
        ),
        homes=(
            Home("_free_names.py", "first_free"),
            Home("_free_names.py", "candidate_at"),
            Home("_free_names.py", "is_numbered"),
            Home("reference.py", "ModelResolver._duplicate_name_suffix"),
            Home("reference.py", "ModelResolver._name_taken"),
            Home("reference.py", "ModelResolver.reserved_for_another"),
        ),
        core=(
            "`_free_names.py`: `first_free`, `candidate_at`, `is_numbered`; `reference.py`: "
            "`ModelResolver._duplicate_name_suffix`, `ModelResolver._name_taken` (the test of the models' class names, "
            "by row: `plain`, `beside-yielding` for a model that does not yield beside yielding names, "
            "`yielding-module` for a yielding name, `map-conflict` for a `--model-name-map` value; every row but "
            "`map-conflict` takes a name `--model-name-map` reserves for other models, "
            "`ModelResolver.reserved_for_another`, which the `module` scheme of L3 reads too)"
        ),
        callers=(
            Caller("_fastapi/routes.py"),
            Caller("_fastapi/source_document.py"),
            Caller("_naming_hint.py"),
            Caller("_target_module.py"),
            Caller("_target_naming.py"),
            Caller("imports.py"),
            Caller("input_model.py"),
            Caller("model/pydantic_v2/base_model.py"),
            Caller("parser/_convert_common.py"),
            Caller("parser/_init_exports.py"),
            Caller("parser/_naming.py"),
            Caller("parser/_passes/structure.py"),
            Caller("parser/_python_type_imports.py"),
            Caller("validators.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a class name is made from the words of a free text: its runs of ASCII letters and digits, each "
            "titled, joined; the feature's row is how a word is titled (`first_upper`: the converters' definition and "
            "namespace names, MCP tools, AsyncAPI, the recommender's `--class-name` for an input file; `str.title`: a "
            "schema title, `title_to_class_name`; the XML Schema titler for its namespace names), the prefix a name "
            "that would start with a digit takes (`Model`: MCP tools and the recommender) and the name of a text "
            "without a word (each caller's)"
        ),
        homes=(
            Home("_name_words.py", "pascal_words"),
            Home("_name_words.py", "first_upper"),
            Home("_name_words.py", "ASCII_WORD"),
        ),
        core="`_name_words.py`: `pascal_words`, `first_upper`, `ASCII_WORD`",
        callers=(
            Caller("_recommend/_rules.py"),
            Caller("parser/_convert_common.py"),
            Caller("parser/asyncapi.py"),
            Caller("parser/avro.py"),
            Caller("parser/base.py"),
            Caller("parser/mcp.py"),
            Caller("parser/xmlschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the name L1 gives a model it builds for another model, the parent: the parent's name and the word of the "
            "model's role, after the parent's allocated name for the enum of a nullable enum (`Enum`) and after the "
            "name the parent asked for otherwise: the model of a map's values (`AdditionalProperty`), the enum of an "
            "allOf array's items (`Item`), the map branch of a type list (`Object`), the constrained branch of a type "
            "list (its type, titled) and the response of a status code under `--use-status-code-in-response-name` (the "
            "code, capitalized); the request and response variants of a model (the suffix goes before a trailing "
            "`--class-name-suffix` and its digits); a union branch without a name of its own takes the union's name "
            "(row `legacy-variant-takes-parent-name`)"
        ),
        homes=(
            Home("parser/_naming.py", "composed_name"),
            Home("parser/_naming.py", "ComposedRole"),
            Home("parser/_naming.py", "rw_variant_name"),
        ),
        core="`parser/_naming.py`: `composed_name` (`ComposedRole`), `rw_variant_name`",
        callers=(
            Caller("parser/_object_maps.py"),
            Caller("parser/_passes/naming.py"),
            Caller("parser/_schema_validators.py"),
            Caller("parser/_union_tags.py"),
            Caller("parser/jsonschema.py"),
            Caller("parser/openapi.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the model whose builder built a model (its owner), and what the code that names a model claims for it, "
            "recorded while L1 parses when a naming rule reads them: the builder frames open when a model's location "
            "is recorded (a read or write variant stands for its base in them, a document parses with none open), "
            "whether the model is an entry of a definitions container of its document, the model a name is composed "
            "from (`Composed`: the enum of a nullable enum, the model of a typed extra field's values, a read or write "
            "variant) or the position of a union branch named as the union (`Ordinal`), the part of a branch's name "
            "its tag gives (`Tag`), the union member and the shared part an allOf builds for a oneOf or anyOf it holds "
            "(`AllOfPart`), and the name each model asked the resolver for (`reference.py:NameRequest`)"
        ),
        homes=(
            Home("parser/_naming.py", "NamingFrames"),
            Home("parser/_naming.py", "NamingScope"),
            Home("parser/_naming.py", "UNRECORDED"),
            Home("parser/_naming.py", "BuildFrame"),
            Home("parser/_naming.py", "BuildRecord"),
            Home("parser/_naming.py", "BuildRecord.owner"),
            Home("parser/_naming.py", "BuildRecord.root"),
            Home("parser/_naming.py", "BuildRecord.claim_for"),
            Home("parser/_naming.py", "Composed"),
            Home("parser/_naming.py", "Ordinal"),
            Home("parser/_naming.py", "Tag"),
            Home("parser/_naming.py", "AllOfPart"),
        ),
        core=(
            "`parser/_naming.py`: `NamingFrames`, `NamingScope` (`UNRECORDED`), `BuildFrame`, `BuildRecord` (`owner`, "
            "`root`, `claim_for`), `Composed`, `Ordinal`, `Tag`, `AllOfPart`"
        ),
        callers=(
            Caller("parser/_object_maps.py"),
            Caller("parser/_passes/naming.py"),
            Caller("parser/_union_tags.py"),
            Caller("parser/base.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which name a model takes once every model has claimed one, and the name L3 numbers a class its module "
            "holds from and gives back where the module leaves it free: the plan of the names after the last claim, by "
            "model key (`PlannedName`: module, class and base), made under the naming rules (`NamingRules`) from the "
            "claims of the models (`NameClaim`: role, owner, the model a name is composed from, document rank and "
            "order, the name L1 gave); with no rule on (`legacy`) it plans no name, so every model keeps the name the "
            "L1 resolver allocated first come, first served (`legacy-first-come`, "
            "`legacy-external-only-primary-first`, `legacy-closest-registered-parent`, "
            "`legacy-fixed-definition-patterns`, `legacy-allof-members-under-holder`) and `settle_yielding_names` "
            "settled, and L3 restores the name it asked for (`legacy-module-restore`); under `--naming-strategy "
            "definitions-first` the first definition of each family of one asked name takes it, a model that held it "
            "takes the name the definition gave up or the first free one, a model whose name is composed from a "
            "renamed one is named again from it, and every other name stays reserved; under `--naming-strategy "
            "enclosing-model` (L1 names as `full-path` does) every model is named again, owners first and definitions "
            "before the others: a model built for another one takes the owner's final class joined once with its own "
            "part (the name it asked for, the part its tag gives, its position as a branch named as the union, or the "
            "word of a composed role), a definition, a document root and an operation model their own names; under "
            "`--name-allof-union-members-after-branches` the classes an allOf builds for the oneOf or anyOf it holds "
            "take the holder's name and the branch's tag (under `--infer-union-variant-names` or "
            "`--use-tag-as-union-variant-name`), the class of a `$ref` branch or the member's position, a branch-only "
            "base the member's name and `Base`, the shared part the holder's name and `Base`; a model prefixed with "
            "its owner's name under `full-path` or `parent-prefixed` is named again from the owner's new name; the "
            "options read while models are built see the planned names in a parse again"
        ),
        homes=(
            Home("parser/_naming.py", "plan_names"),
            Home("parser/_naming.py", "NamingPlan"),
            Home("parser/_naming.py", "NamingPlan.base_of"),
            Home("parser/_naming.py", "PlannedName"),
            Home("parser/_naming.py", "NamingRules"),
            Home("parser/_naming.py", "NameClaim"),
            Home("parser/_naming.py", "Namer"),
        ),
        core=(
            "`parser/_naming.py`: `plan_names`, `NamingPlan` (`base_of`), `PlannedName`, `NamingRules`, `NameClaim`, "
            "`Namer`"
        ),
        callers=(
            Caller("parser/_passes/naming.py"),
            Caller("parser/base.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the definition name each named type of a converted schema takes (Avro, XML Schema): in the order of their "
            "local names, a local name one type declares is its name (row `lone`: `titled` for Avro, `as-written` for "
            "XML Schema), else the namespace's name (`_namespace_name`) when the namespaces of the local name differ, "
            "the titled local name and the titled kind when one qualified name has several kinds (an XML Schema type "
            "and element); each takes the first free name (`joined-from-2`); the caller's rows are its titler "
            "(`first_upper`, the XML Schema titler) and the order of the types of one local name (Avro by full name, "
            "XML Schema by namespace, absent first, then kind)"
        ),
        homes=(Home("parser/_convert_common.py", "_name_definitions"),),
        core="`parser/_convert_common.py:_name_definitions`",
        callers=(
            Caller("parser/avro.py"),
            Caller("parser/xmlschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how generated code builds a date, time or datetime, and an XML Schema timedelta, at run time: an "
            "expression on the `datetime` module imported as `datetime_module`, and for the ISO text of a date, time "
            "or datetime its `fromisoformat` call; an RFC 3339 text is read into the canonical ISO text of its value"
        ),
        homes=(
            Home("imports.py", "IMPORT_DATETIME_MODULE"),
            Home("python_literal.py", "_datetime_expression"),
            Home("python_literal.py", "_isoformat_expression"),
            Home("python_literal.py", "_rfc3339_expression"),
        ),
        core=(
            "`imports.py:IMPORT_DATETIME_MODULE`; `python_literal.py`: `_datetime_expression`, "
            "`_isoformat_expression`, `_rfc3339_expression`"
        ),
        callers=(
            Caller("parser/_avro_defaults.py"),
            Caller("parser/_passes/_default_reading.py"),
            Caller("parser/_xmlschema_literals.py"),
            Caller("parser/xmlschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how generated code builds a value from its text at run time: the call of the value's constructor on the "
            "string literal of the text, an expression whose value (`str()`) stays the text"
        ),
        homes=(Home("python_literal.py", "_text_constructor_expression"),),
        core="`python_literal.py:_text_constructor_expression`",
        callers=(
            Caller("model/pydantic_v2/base_model.py"),
            Caller("parser/_passes/_default_reading.py"),
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_passes/defaults.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a parsed non-finite float is held source-safe (written `float('inf')`, `float('nan')`) or as a "
            "plain float: each one of a parsed JSON value, and one of a converted schema exactly when the converter's "
            "caller writes Python source (row `source_safe_non_finite`: the parsers and AsyncAPI payloads that convert "
            "Protocol Buffers or XML Schema, not the `convert_*_schema_data` functions)"
        ),
        homes=(
            Home("python_literal.py", "_converted_float"),
            Home("python_literal.py", "_safe_non_finite_value"),
        ),
        core="`python_literal.py`: `_converted_float`, `_safe_non_finite_value`",
        callers=(
            Caller("parser/_xmlschema_literals.py"),
            Caller("parser/jsonschema.py"),
            Caller("parser/protobuf.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the path that the output writes a module's file at: each `-` of a name as `_`, then without "
            "`--treat-dot-as-module` the dots of a name but the one before its extension as `_` (the parser's result "
            "keys; a model's module path has the dots of its directories and its file's name as `_` already, and a "
            "directory Python cannot import by its name once its `-` is `_` (`my dir`, `1.0`; `café-models` can) is "
            "sanitized as a file's name is, `model/base.py:get_module_path`), with it each dotted name split into "
            "packages, a file name keeping its extension"
        ),
        homes=(
            Home("_module_paths.py", "written_name"),
            Home("_module_paths.py", "written_names"),
            Home("_module_paths.py", "flat_name"),
            Home("_module_paths.py", "normalized_path"),
            Home("_module_paths.py", "package_path"),
            Home("_module_paths.py", "expanded_path"),
            Home("_module_paths.py", "written_path"),
        ),
        core=(
            "`_module_paths.py`: `written_name`, `written_names`, `flat_name`, `normalized_path`, `package_path`, "
            "`expanded_path`, `written_path`"
        ),
        callers=(
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:shared"),
            Caller("layer:shared-model"),
        ),
    ),
    DecisionHome(
        decision=(
            "which module a written Python file holds: the file's path without its `.py` and without a package's "
            "`__init__` (a module path without a file name reads the same), below the package the reader names, and "
            "whether a file is a package's `__init__.py`"
        ),
        homes=(
            Home("_module_paths.py", "module_parts"),
            Home("_module_paths.py", "dotted_module"),
            Home("_module_paths.py", "is_package_init"),
        ),
        core="`_module_paths.py`: `module_parts`, `dotted_module`, `is_package_init`",
        callers=(
            Caller("_openapi_codec_plan.py"),
            Caller("_source.py"),
            Caller("dynamic.py"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:target"),
        ),
        unrouted=(Caller("_shadowed_modules.py", "", "the files on disk beside a written module"),),
    ),
    DecisionHome(
        decision=(
            "the dotted name of a name in a module: the module's dotted name, a dot and the name, or the name alone "
            "without a module; a model is named across modules by it (its class name in the root module), and an "
            "import names the path of its name (`import m` names `m`; `Import.from_full_path` splits a path back)"
        ),
        homes=(
            Home("_module_paths.py", "dotted_name"),
            Home("imports.py", "_import_path"),
        ),
        core="`_module_paths.py`: `dotted_name`; `imports.py:_import_path`",
        callers=(
            Caller("_client/model_facts.py"),
            Caller("_fastapi/packages.py"),
            Caller("_python_type_annotation.py"),
            Caller("_target_binding.py"),
            Caller("parser/_passes/_import_binding.py"),
            Caller("parser/_passes/_import_edges.py"),
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_passes/cross_module.py"),
            Caller("parser/_passes/imports.py"),
            Caller("parser/_type_overrides.py"),
            Caller("parser/_value_keywords.py"),
            Caller("parser/jsonschema.py"),
            Caller("types.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which expressions a node of a Python type annotation (`PythonTypeExpr`) holds, in written order, and the "
            "node rebuilt around the ones a rewrite changed, sharing every unchanged subtree: all of them (row `all`: "
            "the base and the arguments of a subscript, the items of a union, a parameter list or a tuple, the model "
            "of a field path, the owner of a member, the value of a starred expression) or its values (row `values`: "
            "the arguments of a subscript and the items); and whether a subscript is a `Literal`, by its base's last "
            "name, a base that is a subscript itself naming none"
        ),
        homes=(
            Home("_python_type_annotation.py", "_children"),
            Home("_python_type_annotation.py", "_with_children"),
            Home("_python_type_annotation.py", "_is_literal_base"),
            Home("_python_type_annotation.py", "is_literal_python_type_expr"),
        ),
        core=(
            "`_python_type_annotation.py`: `_children`, `_with_children`, `_is_literal_base`, "
            "`is_literal_python_type_expr`"
        ),
        callers=(Caller("_python_type_annotation_codec.py"),),
        unrouted=(
            Caller("model/_decisions/nullability.py", "written_annotation_null"),
            Caller("model/_decisions/hashability.py", "_python_type_hashes"),
            Caller(
                "types.py",
                "DataTypeManager._annotation_constraint_keywords",
                "decisions that read some kinds only, or tell a `Literal` by its import or its path",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a rewrite changed no part of a value, so that it keeps the value itself, shared with every "
            "holder, and builds a new one only after a change: each rewritten part is its original part at its "
            "position, the same object"
        ),
        homes=(Home("_copy_on_change.py", "unchanged"),),
        core="`_copy_on_change.py:unchanged`",
        callers=(
            Caller("_python_type_annotation.py"),
            Caller("model/dataclass.py"),
            Caller("parser/_imports_plan.py"),
            Caller("parser/_inherited_schemas.py"),
            Caller("parser/_passes/_default_reading.py"),
            Caller("python_literal.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a module lies below a package (the package's path starts its own and is shorter, so Python runs "
            "the package's `__init__` first) or within it (that package or below it); a dotted name lies below or "
            "within another by their parts"
        ),
        homes=(
            Home("_module_paths.py", "is_below"),
            Home("_module_paths.py", "is_within"),
            Home("_module_paths.py", "is_below_name"),
            Home("_module_paths.py", "is_within_name"),
        ),
        core="`_module_paths.py`: `is_below`, `is_within`, `is_below_name`, `is_within_name`",
        callers=(
            Caller("parser/_stdout_repair.py"),
            Caller("parser/base.py"),
            Caller("layer:parser-passes"),
            Caller("layer:reference"),
            Caller("layer:shared"),
            Caller("layer:target"),
        ),
        unrouted=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._is_named_schema_definition_path",
                "a schema path below a definitions container",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "which modules a written module imports when Python runs it, read from its final import plan: for each "
            "relative import block, the module its text names from the module's package (a module that writes a "
            "package's `__init__.py`, by the path it is written at, names it from that package) and the dotted name of "
            "each name it imports, which is the submodule of that name where the module has one"
        ),
        homes=(
            Home("parser/_passes/_import_edges.py", "relative_import_targets"),
            Home("parser/_passes/_import_edges.py", "module_import_edges"),
            Home("parser/_passes/_import_edges.py", "init_load_edges"),
            Home("parser/_passes/_import_edges.py", "init_loads"),
            Home("parser/_passes/_import_edges.py", "_written_package"),
        ),
        core=(
            "`parser/_passes/_import_edges.py`: `relative_import_targets`, `module_import_edges`, `init_load_edges`, "
            "`init_loads`, `_written_package`"
        ),
        callers=(Caller("parser/_passes/imports.py"),),
    ),
    DecisionHome(
        decision=(
            "which modules import each other before the imports are planned, and which of their import cycles fail "
            "when one of their modules is imported first: a module imports the modules of the models that the field "
            "and base types of its models reference and that their schema validator rules name; once the modules of "
            "each cycle merge into an `_internal` module, a cycle through it fails unless it is a package and modules "
            "below it, which runs first (the cycles left without that package are checked again); importing a module "
            "runs the `__init__` module of each package above it first, and with `--all-exports-scope` the `__init__` "
            "module of a package imports the modules its exports reach"
        ),
        homes=(
            Home("parser/_passes/_import_edges.py", "module_dependency_graph"),
            Home("parser/_passes/_import_edges.py", "_failing_cycles"),
            Home("parser/_passes/_import_edges.py", "_failing_import_cycles"),
            Home("parser/_init_exports.py", "exported_modules"),
        ),
        core=(
            "`parser/_passes/_import_edges.py`: `module_dependency_graph`, `_failing_cycles`, `_failing_import_cycles` "
            "(`parser/_init_exports.py:exported_modules`)"
        ),
        callers=(Caller("parser/_passes/structure.py"),),
    ),
    DecisionHome(
        decision=(
            "whether a written module fails to import, and what a parse again lays out otherwise: importing a module "
            "runs the packages above it first, then its relative import blocks in the order isort, Ruff and the "
            "builtin formatter write them (the furthest package first), each importing the module it names and then "
            "the submodule of each name the module has, or else reading the name, which a module that still runs binds "
            "only if one of its import lines that ran bound it; then the names its definitions read of the modules it "
            "imports (`pets.Pet`); a read of a name a running module has not bound fails; where the failure runs an "
            "import of the generic base class, the class moves once to the first module that takes it and reaches no "
            "other module that takes or imports it, else the modules of the import cycle that holds it merge"
        ),
        homes=(
            Home("parser/_passes/_import_edges.py", "written_import_blocks"),
            Home("parser/_passes/_import_edges.py", "import_plan"),
            Home("parser/_passes/_import_edges.py", "runs_into_import_cycle"),
            Home("parser/_passes/_import_edges.py", "failing_import_reads"),
            Home("parser/_passes/_import_edges.py", "import_cycle_seeds"),
        ),
        core=(
            "`parser/_passes/_import_edges.py`: `written_import_blocks`, `import_plan`, `runs_into_import_cycle`, "
            "`failing_import_reads`, `import_cycle_seeds`"
        ),
        callers=(Caller("parser/_passes/imports.py"),),
    ),
    DecisionHome(
        decision=(
            "which fields the statement that defines a model evaluates as the module runs: none of a `type` statement, "
            "which defers its value; the fields of the functional TypedDict's dict literal, the inherited ones "
            "included; the value of any other type alias and the root type of a Pydantic root model; and the "
            "annotations of a class where the module does not defer them (row `definition`); the passes that order the "
            "models of a module or check what it evaluates read less or more (rows "
            "`legacy-class-body-without-alias-values`, `legacy-keep-order-type-statement`, "
            "`legacy-evaluated-without-root-model`)"
        ),
        homes=(Home("parser/_passes/_shared.py", "definition_reads"),),
        core="`parser/_passes/_shared.py:definition_reads`",
        callers=(
            Caller("parser/_passes/imports.py"),
            Caller("parser/_passes/type_aliases.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which names a package's `__init__.py` exports under `--all-exports-scope`, and of which modules: the "
            "names of a module's models that do not start with `_`, of each module below the package that the scope "
            "reaches (`children`: the modules directly below it, `recursive`: every module below it)"
        ),
        homes=(
            Home("parser/_init_exports.py", "exported_names"),
            Home("parser/_init_exports.py", "exported_modules"),
        ),
        core="`parser/_init_exports.py`: `exported_names`, `exported_modules`",
        callers=(
            Caller("parser/_passes/structure.py"),
            Caller("parser/base.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a model names a model of its module at its own or a later position, which the module defines only "
            "once the model is defined (a forward reference, or one to the model itself): by the position of the model "
            "the reference keys, or of the last model of its short name (row `legacy-forward-by-name`)"
        ),
        homes=(Home("parser/_passes/_shared.py", "_ModelPositions.names_at_or_after"),),
        core="`parser/_passes/_shared.py`: `_ModelPositions.names_at_or_after`",
        callers=(
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_passes/modules.py"),
            Caller("parser/_passes/type_aliases.py"),
            Caller("parser/base.py"),
        ),
        unrouted=(
            Caller(
                "model/pydantic_v2/base_model.py",
                "assigns_forward_reference_field",
                (
                    "the fields a target before Pydantic 2.11 writes by assignment, a public hook that reads "
                    "the positions by path"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the package of the user's implementations that a server package imports: `services`, beside the server "
            "package (in its parent package, at the top level for a top-level server package), and the dotted name of "
            "another package beside it; the docstrings of the server package's and the `services` package's "
            "initializers, which the renderer writes and the API generation reads back from an earlier run (the server "
            "package a directory holds, also from the docstring of earlier versions without its name, and the server "
            "package that imports the implementations, rewritten when another server package takes them over)"
        ),
        homes=(
            Home("_fastapi/packages.py", "SERVICES"),
            Home("_fastapi/packages.py", "services_package"),
            Home("_fastapi/packages.py", "beside"),
            Home("_fastapi/packages.py", "server_docstring"),
            Home("_fastapi/packages.py", "generated_server"),
            Home("_fastapi/packages.py", "implementations_docstring"),
            Home("_fastapi/packages.py", "implementations_owner"),
            Home("_fastapi/packages.py", "adopted"),
        ),
        core=(
            "`_fastapi/packages.py`: `SERVICES`, `services_package`, `beside`, `server_docstring`, `generated_server`, "
            "`implementations_docstring`, `implementations_owner`, `adopted`"
        ),
        callers=(
            Caller("_api_generation.py"),
            Caller("_fastapi/render.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a JSON Pointer token is escaped, joined, split and decoded, and how the fragment of a `$ref` is read: "
            "split at each `/` first, then each token percent-decoded and unescaped, so `a%2Fb` is the one token `a/b` "
            "and a leading `%2F` opens the pointer (`pointer_opening`), which the parser reads as the pointer `/` "
            "opens (`#%2Fdefinitions/A` is `#/definitions/A`)"
        ),
        homes=(
            Home("_json_pointer.py", "escape_token"),
            Home("_json_pointer.py", "unescape_token"),
            Home("_json_pointer.py", "join_pointer"),
            Home("_json_pointer.py", "fragment_pointer"),
            Home("_json_pointer.py", "pointer_tokens"),
            Home("_json_pointer.py", "fragment_tokens"),
            Home("_json_pointer.py", "reference_tokens"),
            Home("_json_pointer.py", "decode_token"),
        ),
        core=(
            "`_json_pointer.py`: `escape_token`, `unescape_token`, `join_pointer`, `fragment_pointer`, "
            "`pointer_tokens`, `fragment_tokens`, `reference_tokens`, `decode_token`"
        ),
        callers=(
            Caller("_recommend/_metrics.py", "_identity_steps"),
            Caller(
                "parser/base.py",
                "_source_path_from_reference_path",
                ("they call `fragment_tokens` on a text that is already decoded, which is left out of this decision"),
            ),
            Caller("layer:json-schema"),
            Caller("layer:parser"),
            Caller("layer:reference"),
            Caller("layer:schema-graph"),
            Caller("layer:shared"),
            Caller("layer:target"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether the fragment of a reference locates by JSON Pointer (an empty one the whole document) or is a "
            "plain name that names an anchor, and how long the opening of its pointer is: `/` or its octet `%2F` in a "
            "URI fragment, `/` in a decoded one"
        ),
        homes=(
            Home("_json_pointer.py", "pointer_opening"),
            Home("_json_pointer.py", "is_pointer_fragment"),
        ),
        core="`_json_pointer.py`: `pointer_opening`, `is_pointer_fragment`",
        callers=(
            Caller("layer:parser"),
            Caller("layer:reference"),
            Caller("layer:schema-graph"),
        ),
    ),
    DecisionHome(
        decision=(
            "which entry of a map of declared URIs an absolute URI names, and the pointer fragment below it: a "
            "declared URI (an identifier, an `$anchor` or a `$dynamicAnchor`) its own entry, any other URI whose "
            "fragment is a pointer that pointer below the entry of its document part"
        ),
        homes=(Home("_json_pointer.py", "uri_entry"),),
        core="`_json_pointer.py:uri_entry`",
        callers=(
            Caller("layer:schema-graph"),
            Caller("layer:target"),
        ),
    ),
    DecisionHome(
        decision=(
            "how generated Python spells a call, a subscript, a keyword argument, a tuple, list, set or dict display "
            "and an import statement from the texts of their items (the separator, `()` for a subscript without "
            "arguments, the comma a lone tuple item needs, `set()` for a set without items, the colon of a dict entry, "
            "the equals sign of a keyword its data names, and `import m`, `from m import a, b` and `a as b`), the "
            "escapes of the text of a single-quoted literal (the quote, the backslash, the control characters, the "
            "null byte and a lone surrogate, which a module cannot hold, and which Pydantic and a msgspec field name "
            "cannot hold either (`holds_lone_surrogate`); a raw literal only the quote and the control characters, and "
            "only for a text whose closing quote stays the first one a reader meets and that holds no null byte or "
            "lone surrogate, which a raw literal cannot escape; a pattern's caller also asks that its control "
            "characters keep their meaning as regex escapes), and the text of a docstring (the backslash, a triple "
            "quote and the null byte escaped, a lone surrogate replaced by U+FFFD, as no docstring that holds one "
            "compiles from Python 3.13; the one-line form, whose last double quote is escaped, and the block form) and "
            "of a comment (a lone surrogate replaced by U+FFFD, line endings as LF; an inline comment continues each "
            "line with `# `); each writer makes its item and value texts itself, a type renderer decides which types a "
            "subscript holds, and a writer of imports which names it imports, in which order and when one takes an "
            "alias"
        ),
        homes=(
            Home("_python_syntax.py", "call_text"),
            Home("_python_syntax.py", "subscript_text"),
            Home("_python_syntax.py", "keyword_argument"),
            Home("_python_syntax.py", "tuple_display"),
            Home("_python_syntax.py", "list_display"),
            Home("_python_syntax.py", "set_display"),
            Home("_python_syntax.py", "dict_display"),
            Home("_python_syntax.py", "module_import"),
            Home("_python_syntax.py", "from_import"),
            Home("_python_syntax.py", "aliased"),
            Home("_python_syntax.py", "SINGLE_QUOTED_ESCAPES"),
            Home("_python_syntax.py", "QUOTE_AND_CONTROL_ESCAPES"),
            Home("_python_syntax.py", "holds_lone_surrogate"),
            Home("_python_syntax.py", "escape_docstring"),
            Home("_python_syntax.py", "format_docstring"),
            Home("_python_syntax.py", "comment_safe"),
            Home("_python_syntax.py", "inline_comment_safe"),
            Home("model/base.py"),
        ),
        core=(
            "`_python_syntax.py`: `call_text`, `subscript_text`, `keyword_argument`, `tuple_display`, `list_display`, "
            "`set_display`, `dict_display`, `module_import`, `from_import`, `aliased`, `SINGLE_QUOTED_ESCAPES`, "
            "`RAW_SINGLE_QUOTED_ESCAPES`, `QUOTE_AND_CONTROL_ESCAPES`, `raw_single_quoted`, `holds_lone_surrogate`, "
            "`escape_docstring`, `format_docstring`, `comment_safe`, `inline_comment_safe` (`model/base.py` keeps "
            "their names, and the Jinja filters `escape_docstring` and `format_docstring`)"
        ),
        callers=(
            Caller("layer:output-model"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:regex"),
            Caller("layer:shared"),
            Caller("layer:shared-model"),
            Caller("layer:target"),
        ),
    ),
    DecisionHome(
        decision="the line endings of a text read as Python's universal newlines read a file: CRLF and a lone CR as LF",
        homes=(Home("_python_syntax.py", "normalize_newlines"),),
        core="`_python_syntax.py:normalize_newlines`",
        callers=(
            Caller("layer:entrypoint"),
            Caller("layer:shared"),
            Caller("layer:target"),
        ),
    ),
    DecisionHome(
        decision=(
            "the generation timestamp a file header names when its run pins none: the current UTC time in whole "
            "seconds, as ISO 8601 text"
        ),
        homes=(Home("_generation_timestamp.py", "current_timestamp"),),
        core="`_generation_timestamp.py:current_timestamp`",
        callers=(
            Caller("__main__.py"),
            Caller("_api_generation.py"),
            Caller("_generation.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which member of a loaded document a JSON Pointer token names, and which tokens are errors rather than "
            "misses: a list item by an RFC 6901 index only (never `-1`, `01` or a character of a string), and a value "
            "that is no container has no member; row `canonical` (locations the parser recorded and the target "
            "readers: a mapping member by the token, as the parser's `$ref` reads it, else by the integer YAML key the "
            "token is the index of; every token that names none is a miss) and `refusing` (the targets of the parser's "
            "`$ref`s: a mapping member by the token only, a missing member a `KeyError`, a list token that is no index "
            "an error)"
        ),
        homes=(
            Home("_document_reader.py", "member"),
            Home("_document_reader.py", "member_key"),
            Home("parser/_schema_documents.py", "rewrite_schema_resource_refs"),
            Home("_document_reader.py", "descend"),
        ),
        core=(
            "`_document_reader.py`: `member`, `member_key` (the key a list or a mapping holds the member of a token "
            "under, which `member` reads and the copy-on-write rewrite of "
            "`parser/_schema_documents.py:rewrite_schema_resource_refs` writes), `descend`"
        ),
        callers=(
            Caller("_fastapi/source_document.py"),
            Caller("_openapi_generation.py"),
            Caller("_recommend/_signals.py"),
            Caller("_target_binding.py"),
            Caller("parser/_schema_reading.py"),
            Caller("parser/openapi_scope.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a plain YAML scalar reads that YAML 1.1 reads as a number and YAML 1.2 as text (`_` or `:` in it, "
            "such as `16:9` and `18_24`; not `0b101`, `-0x1F` or `017`, which ryaml reads as numbers): as the number "
            "PyYAML reads, counted for the generation run; as its text under `--read-yaml-1-1-numbers-as-text`; and, "
            "in a parse again of a run that the numbers made invalid, as its text where a string is required (a "
            "mapping key, the value of a keyword the document models type as strings: a scalar, a list's items, a "
            "map's values) and as its number anywhere else"
        ),
        homes=(
            Home("util.py", "_construct_yaml_1_1_number"),
            Home("util.py", "settle_yaml_numbers"),
            Home("util.py", "yaml_number_reading"),
            Home("util.py", "yaml_numbers_read_where_strings_required"),
            Home("parser/openapi.py", "yaml_string_keywords"),
        ),
        core=(
            "`util.py`: `_construct_yaml_1_1_number`, `settle_yaml_numbers`, the readings `yaml_number_reading` and "
            "`yaml_numbers_read_where_strings_required`; the keywords, `parser/openapi.py:yaml_string_keywords` (the "
            "field types of `JsonSchemaObject`, `Discriminator` and the OpenAPI objects)"
        ),
        callers=(
            Caller("_generation.py"),
            Caller("_source.py"),
            Caller("parser/base.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the parse path of the target a JSON Pointer names: the parse path of its document, then `#/` with the "
            "pointer's first token, then its other tokens (the path the resolver adds the target's model at)"
        ),
        homes=(Home("parser/jsonschema.py", "JsonSchemaParser._pointer_parse_path"),),
        core="`parser/jsonschema.py:JsonSchemaParser._pointer_parse_path`",
        callers=(
            Caller("parser/asyncapi.py", "AsyncAPIParser._resolve_asyncapi_ref"),
            Caller("parser/jsonschema.py"),
        ),
        unrouted=(
            Caller("parser/openapi.py", "OpenAPIParser._definition_entry_prefixes"),
            Caller("parser/openapi.py", "OpenAPIParser._process_path_items"),
            Caller("parser/asyncapi.py", "AsyncAPIParser._iter_converted_schema_schemas"),
            Caller("parser/asyncapi.py", "AsyncAPIParser._iter_asyncapi_schemas"),
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser.parse_json_pointer",
                ("the paths a parser builds for a container it names itself, and the `#` path of the `api` scope"),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "what a loaded document value that is not a mapping reads as: an empty mapping, so a reader finds no "
            "members, keys or items in it"
        ),
        homes=(Home("_document_reader.py", "as_mapping"),),
        core="`_document_reader.py:as_mapping`",
        callers=(
            Caller("layer:output-model"),
            Caller("layer:parser"),
            Caller("layer:shared"),
            Caller("layer:target"),
        ),
    ),
    DecisionHome(
        decision=(
            "a model's read (request) or write (response) variant (`--read-only-write-only-model-type`): its path, the "
            "base path followed by one special token naming the direction, which the parser adds the variant at and "
            "the target binding looks the variant up at, and the base path and direction a reader takes back from the "
            "last special token; the direction its class-name suffix (`Request`, `Response`) names; and the flag that "
            "leaves a property out of it (readOnly for a request variant, writeOnly for a response one)"
        ),
        homes=(
            Home("reference.py", "_rw_variant_path"),
            Home("reference.py", "_rw_variant_of"),
            Home("reference.py", "_rw_direction"),
            Home("reference.py", "_rw_variant_flag"),
        ),
        core="`reference.py`: `_rw_variant_path`, `_rw_variant_of`, `_rw_direction`, `_rw_variant_flag`",
        callers=(
            Caller("_client/fields.py"),
            Caller("_client/plan.py"),
            Caller("_target_binding.py"),
            Caller("parser/_rw_split.py"),
            Caller("parser/base.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the token of a model the generator makes at a path (a special path, `parser.base.get_special_path`): how "
            "it is spelled and built, and whether a path, or a token of one, holds one (a model the generator made, or "
            "a place below one: no document holds a schema there)"
        ),
        homes=(
            Home("reference.py", "_special_path"),
            Home("reference.py", "_is_special_path"),
            Home("reference.py", "_special_token_pattern"),
        ),
        core="`reference.py`: `_special_path`, `_is_special_path`, `_special_token_pattern`",
        callers=(
            Caller("_generation.py"),
            Caller("_recommend/_metrics.py"),
            Caller("_target_binding.py"),
            Caller("parser/_all_of_values.py"),
            Caller("parser/_api_reference.py"),
            Caller("parser/_inherited_schemas.py"),
            Caller("parser/_passes/_shared.py"),
            Caller("parser/_rw_split.py"),
            Caller("parser/_tag_plan.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the HTTP vocabulary the generator and both generated runtimes read: the status classes (`STATUSES`, "
            "`SUCCESS_STATUSES`, `REDIRECT_STATUSES`, `ERROR_STATUSES`), the named statuses (`SWITCHING_PROTOCOLS`, "
            "`OK`, `NO_CONTENT`, `NOT_MODIFIED`), the status key a status selects, its range key and the declared "
            "response it selects (`status_key`, `range_key`, `declaring`), the key under which an operation declares a "
            "response (`response_key`: `default`, a status of three ASCII digits from 100 to 599, or a range `1XX` to "
            "`5XX`; any other key, such as an extension `x-note`, an empty key, `0204` or a status with a non-ASCII "
            "digit, declares no response to the client, the server, the cache and polling helpers and the wire plan "
            "alike), the status an exact or range key names (`exact_status`, `range_start`), which responses carry no "
            "content (HEAD, 204, 205, 304 and 1XX: `bodyless`, and for a declared key `response_bodyless`, which reads "
            "the key `1XX` as the statuses it holds; the server plan gives its answer to the server render as "
            "`ResponseSpec.bodyless` and `PrimarySpec.bodyless`), a media type's essence and kind, media ranges, and "
            "the declared media type a received one dispatches to (`most_specific`: exact, its essence, `type/*`, "
            "`*/*`, the first without parameters within one, for a client's response, request body and multipart part "
            "as for a server's request body); the ASCII digit run a header writes for a count, a delay or a timestamp "
            "(`ascii_digits`: a page's total, an upload offset, `Retry-After`, a `Cache-Control` delta, a signature "
            "timestamp; each site keeps its sign, bound and conversion), the token and quoted-string of a header field "
            "(`TCHARS`, `TOKEN`, `QUOTED`: a media type's parameters, a Link's parameters, Cache-Control's "
            "directives), whether text is a token as a whole (`is_token`: a raw call's method, a header field name of "
            "a request option, a header or cookie parameter and a server result, a cookie name a cookie parameter "
            "writes, the header or cookie name of an apiKey security scheme (`_target_contract.py:api_key_place`), and "
            "a client setting that names a header or a subprotocol), the JSON media type (`JSON_MEDIA_TYPE`: the media "
            "type a server result without one, a socket message, a JSON form-data part and an OAuth token response "
            "take), which header fields a set of lowercase names leaves out, the others kept in order "
            "(`fields_without`: the Content-Type a client call relabels, the Content-Length of a compressed body, the "
            "framing HTTPX2 writes, the credentials a client strips on a redirect to another origin, a cache entry's "
            "replaced fields and its Content-Length, and the credentials the generator drops when a URL input's fetch "
            "is redirected to another origin), the quoted-string of a MIME header field as a multipart part's "
            "Content-Disposition is read (`LENIENT_QUOTED`), and the text of a parameter value, a quoted string "
            "without its quotes and escapes (`unquoted`: a media type's, a Link's and a Content-Disposition's "
            "parameters)"
        ),
        homes=(
            Home("_target_contract.py", "response_key"),
            Home("_target_contract.py", "exact_status"),
            Home("_target_contract.py", "range_start"),
            Home("_runtime/model_codecs/media.py"),
        ),
        core=(
            "`_runtime/model_codecs/media.py` (copied into every client and server package; the generator imports it, "
            "the runtime never imports the generator); `_target_contract.py`: `response_key`, `exact_status`, "
            "`range_start` (the declared keys only the generator reads)"
        ),
        callers=(
            Caller("_client/plan.py"),
            Caller("_fastapi/plan.py"),
            Caller("_target_binding.py"),
            Caller("_target_operations.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what a received model codec's failure says of the data, in every client runtime site that decodes through "
            "a codec (bodies, parts, events, messages, webhook events): bytes that are not JSON or a value the model "
            "refuses (`codec_condition`), the body error each condition becomes (`coded`; a checked binary body reads "
            "every failure as a refused value, `syntax=False`), and the response failure a body error becomes "
            "(`ResponseDecoder._decoded`)"
        ),
        homes=(
            Home("_runtime/client/operations.py", "codec_condition"),
            Home("_runtime/client/operations.py", "coded"),
            Home("_runtime/client/operations.py", "ResponseDecoder._decoded"),
        ),
        core=(
            "`_runtime/client/operations.py`: `codec_condition`, `coded`, `ResponseDecoder._decoded` (copied into "
            "every client package)"
        ),
        callers=(
            Caller("_runtime/client/multipart_responses.py"),
            Caller("_runtime/protocols/streams.py"),
            Caller("_runtime/protocols/webhook_events.py"),
            Caller("_runtime/protocols/websocket.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what the runtime reads back from JSON and writes as JSON, so that every site parses JSON text, restores a "
            "saved value, writes JSON text and tells JSON numbers alike: the builtin values JSON text parses into "
            '(`json_value`; row `constants="refuse"`: NaN and the infinities raise ValueError where a saved value '
            'holds the result, a stream\'s cursor; row `floats="decimal"`: a number with a fraction or an exponent is '
            "the Decimal its text spells, a page's total), and the value a saved wire value restores, itself without a "
            "codec, else as its codec decodes its JSON (`_restored`), the compact JSON text a value writes with the "
            "runtime's own errors, worded alike on every Python version (`json_text`, `json_bytes`), whether a value "
            "is a JSON integer or number, a bool being neither (`json_integer`, `json_number`), and the canonical JSON "
            "that identifies a value, its members sorted by name (`canonical_json`: a polling state, a pager's end "
            "values), and the SHA-256 digest of it (`json_digest`: a pager's continuations and seed, a cache helper's "
            "base key)"
        ),
        homes=(
            Home("_runtime/model_codecs/media.py", "json_value"),
            Home("_runtime/model_codecs/media.py", "json_text"),
            Home("_runtime/model_codecs/media.py", "json_integer"),
            Home("_runtime/model_codecs/media.py", "json_number"),
            Home("_runtime/client/operations.py", "_restored"),
            Home("_runtime/protocols/records.py", "canonical_json"),
            Home("_runtime/protocols/records.py", "json_digest"),
        ),
        core=(
            "`_runtime/model_codecs/media.py`: `json_value`, `json_text`, `json_integer`, `json_number` (copied into "
            "every client and server package), `_runtime/client/operations.py:_restored` (copied into every client "
            "package), `_runtime/protocols/records.py`: `canonical_json`, `json_digest` (copied with every helper)"
        ),
        callers=(
            Caller("_runtime/client/multipart_responses.py"),
            Caller("_runtime/client/raw.py"),
            Caller("_runtime/client/timing.py"),
            Caller("_runtime/client/tool_server.py"),
            Caller("_runtime/client/tools.py"),
            Caller("_runtime/model_codecs/parameters.py"),
            Caller("_runtime/model_codecs/stdlib_dataclasses.py"),
            Caller("_runtime/model_codecs/stdlib_typeddicts.py"),
            Caller("_runtime/protocols/cache.py"),
            Caller("_runtime/protocols/caches.py"),
            Caller("_runtime/protocols/pagination.py"),
            Caller("_runtime/protocols/polling.py"),
            Caller("_runtime/protocols/resume.py"),
            Caller("_runtime/protocols/routes.py"),
            Caller("_runtime/protocols/sources.py"),
            Caller("_runtime/protocols/streams.py"),
            Caller("_runtime/protocols/uploads.py"),
            Caller("_runtime/protocols/webhook_events.py"),
            Caller("_runtime/server/responses.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how the client runtime reads a URL-encoded or form-data body before its model reads it, so that a form "
            "response, a form object and a form-data part are read alike: the ordered name/value pairs URL-encoded "
            "bytes hold, each percent-decoded with a plus sign as a space (`form_pairs`: a form response's pairs, "
            "`decode_form`'s members), and whether a form-data part is read as JSON, its member being of the JSON kind "
            "or the part naming a JSON media type, or as the text of its member's lexical kind in the part's charset "
            "(`_text_kind`, `_typed_text`: a form object's members and the parts a codec decodes)"
        ),
        homes=(
            Home("_runtime/model_codecs/media.py", "form_pairs"),
            Home("_runtime/client/multipart_responses.py", "_text_kind"),
            Home("_runtime/client/multipart_responses.py", "_typed_text"),
        ),
        core=(
            "`_runtime/model_codecs/media.py:form_pairs` (copied into every client and server package), "
            "`_runtime/client/multipart_responses.py`: `_text_kind`, `_typed_text` (copied with multipart responses)"
        ),
        callers=(Caller("_runtime/client/operations.py"),),
    ),
    DecisionHome(
        decision=(
            "how the generated runtimes keep a value built once per object, so that every cache of a native reader, "
            "serializer or per-call value is kept alike: keyed by the object's identity, the entry holding the object "
            "so that the identity stays its own, built on first use and kept only when the build succeeds "
            "(`identity_cached`: a msgspec decoder and a Pydantic TypeAdapter of a type, the extras serializer of an "
            "adapter, the client's source of a binary body input and base URL of a server list)"
        ),
        homes=(Home("_runtime/model_codecs/shared.py", "identity_cached"),),
        core=(
            "`_runtime/model_codecs/shared.py:identity_cached` (copied into every client package, and into a server "
            "package with the extras serializer)"
        ),
        callers=(
            Caller("_runtime/client/body_sources.py"),
            Caller("_runtime/client/client.py"),
            Caller("_runtime/model_codecs/msgspec_structs.py"),
            Caller("_runtime/model_codecs/pydantic_adapters.py"),
            Caller("_runtime/model_codecs/pydantic_extras.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what every model codec backend builds alike, so that a backend's codec class writes only how it converts, "
            "decodes and serializes: a value from header, form or part text through the backend's own conversion, text "
            "that is no JSON literal staying text for a backend that validates it (row `_validates`: msgspec and "
            "Pydantic) and refused by the stdlib mappers (`ModelCodec.text`), and a validating backend's model from "
            "the field arguments a call gives by wire name, converted as one mapping (`ValidatingCodec.assemble`); the "
            "generated type a validating codec keeps, by which its backend reads its native reader "
            "(`ValidatingCodec.type`)"
        ),
        homes=(
            Home("_runtime/model_codecs/shared.py", "ModelCodec"),
            Home("_runtime/model_codecs/shared.py", "ValidatingCodec"),
        ),
        core="`_runtime/model_codecs/shared.py`: `ModelCodec`, `ValidatingCodec` (copied into every client package)",
        callers=(
            Caller("_runtime/model_codecs/msgspec_structs.py", "MsgspecCodec"),
            Caller("_runtime/model_codecs/pydantic_adapters.py", "AdapterCodec"),
            Caller("_runtime/model_codecs/stdlib_dataclasses.py", "DataclassCodec"),
            Caller(
                "_runtime/model_codecs/stdlib_typeddicts.py",
                "TypedDictCodec",
                "each backend's codec class derives from the shared one",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "what identifies a parameter of a request: its location and name, a header's name without regard to case "
            "(RFC 9110); the API walk's duplicate and override identity, the target checks that compare parameters, "
            "credentials and helper targets, and the client runtime's helper writes read it; and where a parameter or "
            "an apiKey credential of the target contract goes: a parameter's declared location and wire name, which "
            "keys its plan, and an apiKey security scheme's location (one of `API_KEY_LOCATIONS`: query, header, "
            "cookie) and nonempty name, a token in a header or a cookie (RFC 9110, RFC 6265: `is_token`), which the "
            "client, the server and the wire plan read alike; and the parameter a `location:name` key of a "
            "parameter-name setting selects, with an empty name for a nameless querystring"
        ),
        homes=(
            Home("_runtime/model_codecs/parameters.py", "parameter_key"),
            Home("_target_contract.py", "parameter_location"),
            Home("_target_contract.py", "parameter_place"),
            Home("_target_contract.py", "api_key_place"),
            Home("_target_contract.py", "parameter_name_key"),
        ),
        core=(
            "`_runtime/model_codecs/parameters.py:parameter_key` (copied into every client and server package; the "
            "generator imports it, the runtime never imports the generator); `_target_contract.py`: "
            "`parameter_location`, `parameter_place`, `api_key_place`, `parameter_name_key`"
        ),
        callers=(
            Caller("_client/config.py"),
            Caller("_client/pagination.py"),
            Caller("_client/plan.py"),
            Caller("_client/polling.py"),
            Caller("_client/protocol_plan.py"),
            Caller("_client/security.py"),
            Caller("_client/streams.py"),
            Caller("_client/uploads.py"),
            Caller("_fastapi/config.py"),
            Caller("_fastapi/plan.py"),
            Caller("_openapi_wire_plan.py"),
            Caller("_runtime/client/client.py"),
            Caller("_runtime/client/positions.py"),
            Caller("_runtime/protocols/"),
            Caller("_target_operations.py"),
            Caller("parser/openapi.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what the keys of an OpenAPI document's paths say: which fields of a path item hold an operation "
            "(`PATH_ITEM_METHODS`; views: `OPERATION_METHODS`, the fields before OpenAPI 3.2 added `QUERY_METHOD`, "
            "which the paths scope, the API walk of an earlier document and the recommender read; "
            "`path_item_operations`, the API walk's reading of a path item: the methods, from OpenAPI 3.2 also "
            "`QUERY_METHOD` and each entry of `additionalOperations`, which is refused when it is no mapping or names "
            "one of the `FIXED_HTTP_METHODS`), which keys of `paths` hold a path item (not `PATHS_PARAMETERS`, the "
            "parameters of every path, and no `x-` extension key; row `legacy-object-extension-paths` reads such a key "
            "that holds an object as a path, row `legacy-object-parameters-path` of `--skip-path-extension-keys` only "
            "a `parameters` key), which paths `--openapi-include-paths` selects (each path and pattern with a leading "
            "slash, by `name_selected`) and which component schemas `--openapi-include-schemas` selects (the key, by "
            "`fnmatch.fnmatchcase` in `name_selected`), which entries of an operation's Responses Object are "
            "responses (its status codes and `default`; an `x-` extension that holds no object is none, and row "
            "`legacy-object-extension-responses` reads one that holds an object as a response), and the operation in "
            "effect: its own parameters, then those of its path item (after those of `paths`) it does not override, "
            "and the document's security requirement unless it declares its own (an empty list included), on a copy "
            "that leaves the document unchanged"
        ),
        homes=(
            Home("_openapi_paths.py", "PATH_ITEM_METHODS"),
            Home("_openapi_paths.py", "OPERATION_METHODS"),
            Home("_openapi_paths.py", "QUERY_METHOD"),
            Home("_openapi_paths.py", "ADDITIONAL_OPERATIONS"),
            Home("_openapi_paths.py", "FIXED_HTTP_METHODS"),
            Home("_openapi_paths.py", "PATHS_PARAMETERS"),
            Home("_openapi_paths.py", "path_item_operations"),
            Home("_openapi_paths.py", "holds_path_item"),
            Home("_openapi_paths.py", "operation_responses"),
            Home("_openapi_paths.py", "path_selected"),
            Home("_openapi_paths.py", "name_selected"),
            Home("_openapi_paths.py", "rooted_path"),
            Home("_openapi_paths.py", "effective_parameters"),
            Home("_openapi_paths.py", "inherited_security"),
            Home("_openapi_paths.py", "effective_operation"),
        ),
        core=(
            "`_openapi_paths.py`: `PATH_ITEM_METHODS`, `OPERATION_METHODS`, `QUERY_METHOD`, `ADDITIONAL_OPERATIONS`, "
            "`FIXED_HTTP_METHODS`, `PATHS_PARAMETERS`, `path_item_operations`, `holds_path_item`, "
            "`operation_responses`, `path_selected`, `name_selected`, `rooted_path`, `effective_parameters`, "
            "`inherited_security`, `effective_operation`"
        ),
        callers=(
            Caller("_recommend/_signals.py"),
            Caller("_target_binding.py"),
            Caller("parser/openapi.py"),
            Caller("parser/openapi_scope.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which members of an OpenAPI object of each role (path item, operation, parameter, header, media type, "
            "encoding, request body, response, callback, the root and its components) hold other objects, in one, a "
            "list or a map, and their role; the component kind of each role a reference can name, and the kinds the "
            "api scope declares models for (`API_DECLARATIONS`, with each model's name suffix), which the recommender "
            "reads when it measures `--openapi-include-schemas`; the path items a callback maps its expressions to, "
            "every expression but an `x-` extension, which the api scope walks; and the schemas an "
            "object of a role holds, through the objects between them: a document a reference names at its root holds "
            "the object that reference's position expects (OpenAPI: \"a document containing a referenceable Object at "
            'its root based on the expected type of the reference"), so those schemas declare its `$id` and `$anchor` '
            "values (a Reference Object holds none, and an object that holds itself, as a YAML alias does, is "
            "descended once on its path)"
        ),
        homes=(
            Home("_openapi_objects.py", "OBJECT_MEMBERS"),
            Home("_openapi_objects.py", "COMPONENT_KINDS"),
            Home("_openapi_objects.py", "COMPONENT_ROLES"),
            Home("_openapi_objects.py", "API_DECLARATIONS"),
            Home("_openapi_objects.py", "object_members"),
            Home("_openapi_objects.py", "held_schemas"),
            Home("_openapi_objects.py", "callback_path_items"),
        ),
        core=(
            "`_openapi_objects.py`: `OBJECT_MEMBERS`, `COMPONENT_KINDS`, `COMPONENT_ROLES`, `API_DECLARATIONS`, "
            "`object_members`, `held_schemas`, `callback_path_items`"
        ),
        callers=(
            Caller("_recommend/_signals.py"),
            Caller("parser/_schema_documents.py"),
            Caller("parser/_usage_sides.py", "path_item_schema_roots"),
            Caller("parser/openapi_scope.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what the security of the target contract says, read alike by the wire plan and both targets: an "
            "operation's security requirement alternatives in source order, each piece as declared (an alternative "
            "that is not a mapping, a key that is not a scalar, scopes that are not a list of strings) and the view "
            "that takes only mappings from string scheme names to lists of string scopes (`Requirement`; empty without "
            "a `security` fact), the schemes a requirement names (those the document that uses its operation declares, "
            "by name), the scopes a requirement may list for a scheme (scope tokens for oauth2 and openIdConnect; role "
            "names, any text, for another scheme, and none in OpenAPI 3.0), and the scheme an http security scheme "
            "names, in lower case"
        ),
        homes=(
            Home("_target_contract.py", "requirement_alternatives"),
            Home("_target_contract.py", "security_requirements"),
            Home("_target_contract.py", "scope_problem"),
            Home("_target_contract.py", "scheme_catalogues"),
            Home("_target_contract.py", "operation_schemes"),
            Home("_target_contract.py", "http_scheme"),
        ),
        core=(
            "`_target_contract.py`: `requirement_alternatives`, `security_requirements`, `scope_problem`, "
            "`scheme_catalogues`, `operation_schemes`, `http_scheme`"
        ),
        callers=(
            Caller("_client/security.py"),
            Caller("_fastapi/plan.py"),
            Caller("_openapi_wire_plan.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the text a recorded literal of the target contract holds: the value of a string scalar (`LiteralScalar` "
            "holding a `str`), and none for any other literal"
        ),
        homes=(Home("_target_contract.py", "literal_text"),),
        core="`_target_contract.py:literal_text`",
        callers=(
            Caller("_client/sockets.py"),
            Caller("_fastapi/plan.py"),
            Caller("_target_operations.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what a sequence read item by item gives: the value of every item in order, or none for the whole when one "
            "item gives none; a lazy reading stops at the first item that gives none, so a caller whose readings must "
            "all run (each records its problem, or may raise) reads them into a list first"
        ),
        homes=(Home("_all_or_none.py", "all_or_none"),),
        core="`_all_or_none.py:all_or_none`",
        callers=(
            Caller("_client/plan.py"),
            Caller("_client/webhooks.py"),
            Caller("_fastapi/plan.py"),
            Caller("_mro.py"),
            Caller("_reference_graph.py"),
            Caller("_target_contract.py"),
            Caller("_target_types.py"),
            Caller("http.py"),
            Caller("input_model.py"),
        ),
        unrouted=(
            Caller(
                "_regex_syntax.py",
                "lookahead_patterns",
                (
                    "the literal patterns of the lookaheads, as the regex leaf imports only the standard "
                    "library and `_records`"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the parts of a request the client runtime writes and reads back, so that what one site writes another "
            "reads alike (a credential placed is the credential a redirect strips, a dot segment refused is the "
            "segment sent): the schemes of an HTTP URL (`HTTP_SCHEMES`, also the generator's server base), the "
            "placeholders of a path or server template (`PLACEHOLDER`, also the server's and the generator's) and the "
            "template filled with values (`filled`), the characters the literal text of a path keeps (`PATH_SAFE`) and "
            "the encoding that keeps a text's percent-encoded octets (`percent_encoded`), the name of a query field as "
            "forms decode it (`query_field`), and the name of a Cookie pair (`cookie_name`)"
        ),
        homes=(
            Home("_runtime/client/options.py", "HTTP_SCHEMES"),
            Home("_runtime/client/paths.py", "filled"),
            Home("_runtime/model_codecs/parameters.py", "PLACEHOLDER"),
            Home("_runtime/model_codecs/parameters.py", "PATH_SAFE"),
            Home("_runtime/model_codecs/parameters.py", "percent_encoded"),
            Home("_runtime/client/urls.py", "query_field"),
            Home("_runtime/client/positions.py", "cookie_name"),
        ),
        core=(
            "`_runtime/client/options.py:HTTP_SCHEMES`, `_runtime/client/paths.py:filled`, "
            "`_runtime/model_codecs/parameters.py`: `PLACEHOLDER`, `PATH_SAFE`, `percent_encoded`, "
            "`_runtime/client/urls.py:query_field`, `_runtime/client/positions.py:cookie_name` (copied into every "
            "client package, `parameters.py` into every server package too; the generator imports `options.py` and "
            "`parameters.py`, the runtime never imports the generator)"
        ),
        callers=(
            Caller("_client/render.py"),
            Caller("_runtime/client/auth.py"),
            Caller("_runtime/client/client.py"),
            Caller("_runtime/protocols/client.py"),
            Caller("_runtime/protocols/pagination.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the text of a credential the client places, so that a credential obeys the rule of its position and both "
            "client authentications write Basic alike: the credentials of the Basic scheme (`basic_credentials`: a "
            "basic scheme's and an OAuth client's), the octets a cookie value sent as it is may hold (`cookie_octets`, "
            "beside `header_text`: a cookie credential's and a cookie parameter's), and the error the failure of an "
            "application's credential callable or callback becomes (`provider_failure`: `AuthError` `provider_failed` "
            "keeping it as the cause, for the failures the application failure row below wraps)"
        ),
        homes=(
            Home("_runtime/client/auth.py", "basic_credentials"),
            Home("_runtime/client/auth.py", "provider_failure"),
            Home("_runtime/model_codecs/parameters.py", "cookie_octets"),
        ),
        core=(
            "`_runtime/client/auth.py`: `basic_credentials`, `provider_failure` (copied with any credential scheme); "
            "`_runtime/model_codecs/parameters.py:cookie_octets` (copied into every client and server package)"
        ),
        callers=(Caller("_runtime/client/oauth.py"),),
    ),
    DecisionHome(
        decision=(
            "what a failure of application code the client runtime calls becomes, so that every feature keeps the "
            "application's own SDK error and chains any other exception alike: an SDK error it raises propagates as it "
            "is, with its own cause and context, and any other exception is raised as the calling feature's failure, "
            "which keeps it as its cause (`called`, `acalled` with the feature's failure: a credential callable's, an "
            "OAuth client secret's and a token callback's `provider_failure`, a cache store's `store_failed`)"
        ),
        homes=(
            Home("_runtime/client/errors.py", "called"),
            Home("_runtime/client/errors.py", "acalled"),
        ),
        core="`_runtime/client/errors.py`: `called`, `acalled` (copied into every client package)",
        callers=(
            Caller("_runtime/client/auth.py"),
            Caller("_runtime/client/oauth.py"),
            Caller("_runtime/protocols/cache.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what the client generator calls each helper kind, so that a new kind is named in one row: the label "
            "documentation and messages give the kind (`SSE`, `upload`), the keyword the kind's methods take its "
            "options by (`HELPER_ARGUMENTS` reserves each), and the runtime class of those options"
        ),
        homes=(
            Home("_client/naming.py", "HELPER_KINDS"),
            Home("_runtime/protocols/options.py", "_KIND_OPTIONS"),
        ),
        core=(
            "`_client/naming.py:HELPER_KINDS`, `_runtime/protocols/options.py:_KIND_OPTIONS` (the class each kind's "
            "`helper_defaults` take; the generator imports it, the runtime never imports the generator)"
        ),
        callers=(
            Caller("_client/polling.py"),
            Caller("_client/render.py"),
            Caller("_client/streams.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what a protocol helper's configuration stands for at run time, so that the validator checks the records "
            "the renderer spells: the selector and request target record of each selector and target "
            "(`selector_record`, `target_record`: a body pointer, a header and its occurrence or the status; a "
            "parameter's location and name, a querystring property or a body member), the frame every WebSocket "
            "message of a codec takes with the media kind its payload is typed as (`MESSAGE_CODECS`), and the "
            "continuation kinds that count a pagination helper's position (`COUNTED_CONTINUATIONS`: an item offset or "
            "a page number, each with a first value, a step and one end evidence, run as a `CountPlan`)"
        ),
        homes=(
            Home("_client/protocols.py", "selector_record"),
            Home("_client/protocols.py", "target_record"),
            Home("_client/protocols.py", "MESSAGE_CODECS"),
            Home("_client/protocols.py", "COUNTED_CONTINUATIONS"),
        ),
        core="`_client/protocols.py` (`selector_record`, `target_record`, `MESSAGE_CODECS`, `COUNTED_CONTINUATIONS`)",
        callers=(Caller("_client/render.py"),),
    ),
    DecisionHome(
        decision=(
            "how generated code spells a runtime record the generator holds, so that a record's class, keywords and "
            "defaults come from the runtime record itself: its class named from the module of the package's runtime "
            "copy that defines it, each field the constructor takes by keyword unless it holds the field's default, a "
            "record in a field by its own constructor and a tuple item by item, as a call or as the arguments of a "
            "module-level plan constant (rows: a member's plan by its positional constructor, its name and kind and "
            "`repeated=True` only when it repeats, for the members of a parameter plan, a form and a form-data body "
            "read as parts (`member_plan`: `FieldPlan`, `PartPlan`); a security record's schemes by their constants)"
        ),
        homes=(
            Home("_target_render.py", "runtime_record"),
            Home("_target_render.py", "record_plan"),
            Home("_target_render.py", "member_plan"),
        ),
        core="`_target_render.py`: `runtime_record`, `record_plan`, `member_plan`",
        callers=(
            Caller("_client/render.py", "_Helpers"),
            Caller("_client/render.py", "_Registry.branches"),
            Caller("_client/render.py", "_Registry.field_arguments"),
            Caller("_client/render.py", "_Registry.form"),
            Caller("_client/render.py", "_Registry.multipart_members"),
            Caller("_client/render.py", "_Registry.retry_metadata"),
            Caller("_client/render.py", "_Registry.servers"),
            Caller("_client/render.py", "_Security.source"),
            Caller("_fastapi/render.py"),
        ),
        unrouted=(
            Caller(
                "_client/render.py",
                "_Registry.sent_plan",
                (
                    "a member of a body sent as parts writes its kind only for JSON and its codec, media types "
                    "and style by keyword"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "where a protocol helper's schema reference is and the type its value use is read or sent as, so that "
            "every helper kind refuses a missing schema alike: the reference's location when its document has the "
            "pointer (`location`), the type of the schema's value use in a direction, or `missing` (`schema_type`), "
            "and the refusal that names the setting (`missing_schema`: the item_schema, result schema, schema or "
            "event_schema)"
        ),
        homes=(
            Home("_client/protocol_plan.py", "HelperPlanner.location"),
            Home("_client/protocol_plan.py", "HelperPlanner.schema_type"),
            Home("_client/protocol_plan.py", "missing_schema"),
        ),
        core="`_client/protocol_plan.py`: `HelperPlanner.location`, `HelperPlanner.schema_type`, `missing_schema`",
        callers=(
            Caller("_client/pagination.py"),
            Caller("_client/streams.py"),
            Caller("_client/webhooks.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how an SSE, NDJSON or webhook helper routes its events, so that the planners, the stream plan and the "
            "webhook decoder read one configuration alike: the selector its discriminator reads, none for one event "
            "schema (`discriminator`), and whether a stream helper gives an event of an unmapped type as an "
            "`UnknownEvent` (`StreamSpec.keeps_unknown`)"
        ),
        homes=(
            Home("_client/streams.py", "discriminator"),
            Home("_client/streams.py", "StreamSpec.keeps_unknown"),
        ),
        core="`_client/streams.py`: `discriminator`, `StreamSpec.keeps_unknown`",
        callers=(
            Caller("_client/render.py"),
            Caller("_client/sockets.py"),
            Caller("_client/webhooks.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the names a client package's generated modules define for each other, so that the module that defines a "
            "name and every module that imports it spell it alike: the constant or function of a family that serves a "
            "module's index-th item (`numbered`: an operation's registry plan and security binding `OPERATION_n`, its "
            "keywords record `KEYWORDS_n`, a helper's plans `PLAN_n`, `CANCEL_n`, `STREAM_n`, `SOCKET_n` and typed "
            "accessors `_items_n`, `_result_n`, `_immediate_n`, a use's model codec `codec_n`), an operation's "
            "response alias (`response_alias`), header decoder (`header_decoder`), the constant of its header decoders "
            "(`header_constant`: the method name upper-cased, which the types module claims in its scope, as two names "
            "can upper-case alike), the classes of a resource and its views in the sync and asyncio modules "
            "(`resource_class`), a resource's PascalCase name (the class name of each part of its dotted namespace, "
            "joined), the namespaces a resource opens (its outer ones first) and its parts, and the class of a helper "
            "namespace (the target's PascalCase parts, then `Protocols`)"
        ),
        homes=(
            Home("_client/naming.py", "numbered"),
            Home("_client/naming.py", "response_alias"),
            Home("_client/naming.py", "header_decoder"),
            Home("_client/naming.py", "header_constant"),
            Home("_client/naming.py", "resource_class"),
            Home("_client/naming.py", "helper_classes"),
            Home("_client/naming.py", "namespace_class"),
            Home("_client/plan.py", "Planner._resource_pascal"),
            Home("_client/plan.py", "_opened"),
            Home("_client/plan.py", "_namespace_parts"),
        ),
        core=(
            "`_client/naming.py`: `numbered`, `response_alias`, `header_decoder`, `header_constant`, `resource_class`, "
            "`helper_classes`, `namespace_class`; `_client/plan.py`: `Planner._resource_pascal`, `_opened`, "
            "`_namespace_parts`"
        ),
        callers=(
            Caller("_client/codec_render.py"),
            Caller("_client/protocol_plan.py"),
            Caller("_client/render.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what a client package declares from its operations and helpers, so that its clients, runtime copies and "
            "documentation read one answer: an operation accepting gzip request bodies (`compresses`: the "
            "`compression` keyword, the request coding and the compression runtime), the pagination helpers among its "
            "helpers (`_pages`) and whether one follows the URLs a server gives (`PaginationSpec.follows`, `_follows`: "
            "a next-URL or Link continuation, the `allowed_origins` keyword and the runtime reference), and whether a "
            "cache helper is among them (`_caches`)"
        ),
        homes=(
            Home("_client/runtime.py", "compresses"),
            Home("_client/pagination.py", "PaginationSpec.follows"),
            Home("_client/render.py", "_pages"),
            Home("_client/render.py", "_follows"),
            Home("_client/render.py", "_caches"),
        ),
        core=(
            "`_client/runtime.py:compresses`, `_client/pagination.py:PaginationSpec.follows`, `_client/render.py`: "
            "`_pages`, `_follows`, `_caches`"
        ),
    ),
    DecisionHome(
        decision=(
            "how a target turns its output into files, so that the client and the server render through their roles "
            "and copy their runtime alike: the roles a target renders its modules through (a template directory's "
            "overrides, or the builtins without one; `roles`) and the copies of the runtime modules it declares with "
            "their packages' initializers, in path order, which the coordinator heads and encodes without formatting "
            "(`runtime_files`)"
        ),
        homes=(
            Home("_target_templates.py", "roles"),
            Home("_api_generation.py", "runtime_files"),
        ),
        core="`_target_templates.py:roles`, `_api_generation.py:runtime_files`",
        callers=(
            Caller("_client/render.py"),
            Caller("_fastapi/render.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the values a protocol helper's bindings write into a later request, so that every helper reads and checks "
            "them alike: each selector's value read from a response that must give it (`required_values`: a missing "
            "value and a header read once that the response repeats refused), and a read value that makes a path "
            "segment a dot segment once encoded refused as a value the server gave (`refuse_dotted`: a targeted "
            "operation's, a pager's or a stream reopen's segments; the caller's own path arguments in a segment keep "
            "the texts `callers` gives)"
        ),
        homes=(
            Home("_runtime/protocols/pagination.py", "required_values"),
            Home("_runtime/protocols/writes.py", "dotted_write"),
            Home("_runtime/protocols/writes.py", "refuse_dotted"),
        ),
        core=(
            "`_runtime/protocols/pagination.py:required_values`, `_runtime/protocols/writes.py`: `dotted_write`, "
            "`refuse_dotted` (copied with any helper that has bindings)"
        ),
        callers=(
            Caller("_runtime/protocols/polling.py"),
            Caller("_runtime/protocols/streams.py"),
            Caller("_runtime/protocols/uploads.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "where a protocol helper writes values into a later request and which names it writes, so that every "
            "helper's plan derives them alike: the operation taking the values as wire values (`targeted_writes`: each "
            "binding's and then each extra target's argument position or pointer, its codec skipped, and the path "
            "segments a read value is written to; `targeted` without the path segments), and the header and query "
            "fields those writes replace, which a call's options must not patch (`header_written`: a header parameter "
            "written, by its name in any case; `query_written`: a query parameter written, by its name, but an "
            "exploded form or deepObject object parameter by the properties it owns, any name where it accepts "
            "additional ones, and a form querystring by the member a pointer names or, written whole, the properties "
            "it owns; a path or cookie parameter, another querystring and the body write neither; a helper's writers "
            "are every operation it writes, an upload's create call with the size target included)"
        ),
        homes=(
            Home("_runtime/protocols/writes.py", "targeted"),
            Home("_runtime/protocols/writes.py", "targeted_writes"),
            Home("_runtime/protocols/writes.py", "header_written"),
            Home("_runtime/protocols/writes.py", "query_written"),
            Home("_runtime/protocols/writes.py", "written_fields"),
        ),
        core=(
            "`_runtime/protocols/writes.py`: `targeted`, `targeted_writes`, `header_written`, `query_written`, "
            "`written_fields` (copied with any helper that has bindings)"
        ),
        callers=(
            Caller("_runtime/protocols/pagination.py"),
            Caller("_runtime/protocols/polling.py"),
            Caller("_runtime/protocols/streams.py"),
            Caller("_runtime/protocols/uploads.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what a protocol helper reads from a response at a selector, so that every helper reads and refuses "
            "response values alike: the wire value a body pointer, a header (every occurrence as an array, or one, a "
            "repeated one refused as malformed) or the status gives (`selected`, `read_selector`), one that must be "
            "given (`required`), the decoded value a helper returns from a response, read by its accessor only after "
            "the wire value has the member (`accessed`: a page's items, an operation's immediate or inline result; a "
            "missing or null member, or a None the accessor reads, refused), and the rule a null or mistyped value "
            "breaks besides an absent one (`unfit`, through `absence`)"
        ),
        homes=(
            Home("_runtime/protocols/values.py", "selected"),
            Home("_runtime/protocols/values.py", "read_selector"),
            Home("_runtime/protocols/values.py", "required"),
            Home("_runtime/protocols/values.py", "accessed"),
            Home("_runtime/protocols/values.py", "unfit"),
        ),
        core=(
            "`_runtime/protocols/values.py`: `selected`, `read_selector`, `required`, `accessed`, `unfit` (copied with "
            "every helper that reads responses)"
        ),
        callers=(
            Caller("_runtime/protocols/pagination.py"),
            Caller("_runtime/protocols/polling.py"),
            Caller("_runtime/protocols/routes.py"),
            Caller("_runtime/protocols/uploads.py"),
            Caller("_runtime/protocols/webhook_events.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a protocol helper continues from a checkpoint, so that every resumable helper refuses a state "
            "alike: its state as a plain JSON copy that the helper's decoder reads (`decoded_state`: a state that is "
            "not JSON, or one that does not fit the helper, refused as the state's invalid value), then the server's "
            "expiry it saved not past by the client's wall clock (`unexpired`: refused as expired), in that order "
            "(`restored`)"
        ),
        homes=(Home("_runtime/protocols/resume.py", "restored"),),
        core="`_runtime/protocols/resume.py:restored` (copied with every polling, stream and upload helper)",
        callers=(
            Caller("_runtime/protocols/polling.py"),
            Caller("_runtime/protocols/streams.py"),
            Caller("_runtime/protocols/uploads.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the bytes the client runtime moves a body in and keeps of one, so that every read, send and download "
            "takes the same slices and every error the same prefix: the 64 KiB slice a body is read, sent, compressed "
            "and iterated in (`CHUNK`, `pieces`; a compressor is fed through `_fed`, which calls `check` before each "
            "slice where an attempt gives one), the 64 KiB an error keeps of a received body (`MAX_ERROR_BODY_BYTES`, "
            "also the helpers' `MAX_RAW_PREFIX`; `bounded_body` cuts a body to it, or to a WebSocket's lower message "
            "limit, and tells whether it cut), and how a body written to a path becomes the file under its name or "
            "leaves none (`_created`, `_committed`, `_discarded`) and how a failed write ends the stream it started "
            "(`_Raw._write_failed`)"
        ),
        homes=(
            Home("_runtime/client/content.py", "CHUNK"),
            Home("_runtime/client/content.py", "pieces"),
            Home("_runtime/client/errors.py", "MAX_ERROR_BODY_BYTES"),
            Home("_runtime/client/errors.py", "bounded_body"),
            Home("_runtime/client/compression.py", "_fed"),
            Home("_runtime/client/raw.py", "_created"),
            Home("_runtime/client/raw.py", "_committed"),
            Home("_runtime/client/raw.py", "_discarded"),
            Home("_runtime/client/raw.py", "_Raw._write_failed"),
        ),
        core=(
            "`_runtime/client/content.py`: `CHUNK`, `pieces`; `_runtime/client/errors.py`: `MAX_ERROR_BODY_BYTES`, "
            "`bounded_body`; `_runtime/client/compression.py:_fed`; `_runtime/client/raw.py`: `_created`, "
            "`_committed`, `_discarded`, `_Raw._write_failed` (copied into every client package; compression with a "
            "declared coding)"
        ),
        callers=(
            Caller("_runtime/protocols/streams.py"),
            Caller("_runtime/protocols/websocket.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which native failure proves that its request was never sent, so that a send counts as unsent exactly when "
            "a retry may send it again: a failure to connect or to take a connection from the pool (ConnectTimeout, "
            "PoolTimeout, ConnectError), with its retry reason"
        ),
        homes=(Home("_runtime/client/native.py", "_unsent"),),
        core="`_runtime/client/native.py:_unsent` (copied into every client package)",
    ),
    DecisionHome(
        decision=(
            "the timeouts a client call runs within, so that every call, helper session and native client bounds its "
            "phases and deadlines alike: phase timeouts that give every phase one value (`every_phase`: a number, None "
            "for no limit, a WebSocket handshake's cap), resolved phases as an HTTPX2 timeout (`native_phases`: the "
            "SDK-owned native client's from `DEFAULT_TIMEOUT`, a stream's with its idle timeout as the read phase), "
            "the deadline a total timeout sets from the instant a call or a helper session started (`total_deadline`), "
            "and the earliest of several deadlines, the first given of those that end together (`earliest`)"
        ),
        homes=(
            Home("_runtime/client/timing.py", "every_phase"),
            Home("_runtime/client/timing.py", "total_deadline"),
            Home("_runtime/client/timing.py", "earliest"),
            Home("_runtime/client/native.py", "native_phases"),
        ),
        core=(
            "`_runtime/client/timing.py`: `every_phase`, `total_deadline`, `earliest`; "
            "`_runtime/client/native.py:native_phases` (copied into every client package)"
        ),
        callers=(
            Caller("_runtime/client/logical.py"),
            Caller("_runtime/client/options.py"),
            Caller("_runtime/protocols/client.py"),
            Caller("_runtime/protocols/streams.py"),
            Caller("_runtime/protocols/websocket.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the call layers of a protocol helper, so that every helper merges its limits and refuses a patch alike: "
            "the layers each limit of a call is merged from (`helper_layers`: the call's helper options, then its "
            "request options, refused when of another type; then the call's helper options before the client's helper "
            "defaults of the helper), and the refusal of a call that fixes an idempotency key of the helper's "
            "operations or sends a header or query name of a field the helper writes (`refuse_patched`, by the "
            "`written_fields` of the helper's writes: among the call's own extra ones, then the client's and its "
            "views' default ones; a pager's count position, which the defaults may set for the first request, among "
            "the call's own ones only)"
        ),
        homes=(
            Home("_runtime/protocols/client.py", "_ProtocolCore"),
            Home("_runtime/protocols/client.py", "_ProtocolCore.helper_layers"),
            Home("_runtime/protocols/client.py", "_ProtocolCore.refuse_patched"),
            Home("_runtime/protocols/client.py", "_ProtocolCore.fixed_key"),
            Home("_runtime/protocols/client.py", "_ProtocolCore.named"),
        ),
        core=(
            "`_runtime/protocols/client.py:_ProtocolCore`: `helper_layers`, `refuse_patched`, `fixed_key`, `named` "
            "(copied with any helper)"
        ),
    ),
    DecisionHome(
        decision=(
            "the values the client runtime takes from an application, so that every option, record and saved value "
            "refuses the same ones: a timezone-aware datetime (`is_aware`: a datetime whose offset from UTC is not "
            "None; a token set's expiry, a webhook's now, a cache entry's times, a saved server expiry read back), and "
            "an option of its declared types or, where a callable may stand in for it, one that can be called "
            "(`checked_instance` with `callables`: a scheme credential, an OAuth client secret and refresh callback, a "
            "clock source; each site keeps its own field path), and a duration in seconds (`usable_seconds`: a number, "
            "no boolean, finite as a float and not negative, zero only where allowed; row "
            "`legacy-compare-before-float`; each site raises its own error)"
        ),
        homes=(
            Home("_runtime/client/timing.py", "is_aware"),
            Home("_runtime/client/timing.py", "checked_instance"),
            Home("_runtime/client/timing.py", "usable_seconds"),
        ),
        core=(
            "`_runtime/client/timing.py`: `is_aware`, `checked_instance`, `usable_seconds` (copied into every client "
            "package)"
        ),
        callers=(
            Caller("_client/protocols.py"),
            Caller("_runtime/client/auth.py"),
            Caller("_runtime/client/oauth.py"),
            Caller("_runtime/protocols/caches.py"),
            Caller("_runtime/protocols/resume.py"),
            Caller("_runtime/protocols/webhook_events.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which config fields hold paths and JSON and what each stage of a run does with them: every path field is "
            "read relative to the pyproject.toml directory when it comes from that file (`~` expanded, and inline JSON "
            "of a JSON field is a value, not a file, unless a file of that name exists, which the JSON options read "
            "first and `--watch` watches: a failed plan's recovery reads each raw value the same way), the command "
            "line expands `~` and resolves the ones `cli_resolved` marks, `generate()` expands `~` in the paths a run "
            "writes (`OUTPUT_PATH_FIELDS`: the model output, the model metadata and a target's package) and makes the "
            "ones `caller_relative` marks absolute against the caller's working directory (`http_local_ref_path` "
            "against the output's directory), and `--watch` watches each as the input, a file, a directory or an "
            "output; a target's JSON fields are the JSON fields with the prefix of its settings; the default encoding "
            "(also of the JSON files option values name) and the default watch delay"
        ),
        homes=(
            Home("_config_fields.py", "PATH_FIELDS"),
            Home("_config_fields.py", "TARGET_SELECTORS"),
            Home("_config_fields.py", "names_path"),
            Home("_config_fields.py", "names_file"),
            Home("_config_fields.py", "json_file"),
            Home("_config_fields.py", "option_path"),
            Home("_config_fields.py", "DEFAULT_ENCODING"),
            Home("_config_fields.py", "DEFAULT_WATCH_DELAY"),
        ),
        core=(
            "`_config_fields.py`: `PATH_FIELDS`, `TARGET_SELECTORS` and the views of them, `names_path`, `names_file`, "
            "`json_file`, `option_path` (`~` expanded, a `~user` that names no user refused as an invalid value of the "
            "option), `DEFAULT_ENCODING`, `DEFAULT_WATCH_DELAY`"
        ),
        callers=(
            Caller("__main__.py"),
            Caller("_cli_config.py"),
            Caller("_project_config.py"),
            Caller("config.py"),
            Caller("json_config.py"),
            Caller("watch_dependencies.py"),
        ),
        unrouted=(
            Caller("http.py"),
            Caller("format.py", "CodeFormatter"),
            Caller("parser/protobuf.py"),
            Caller(
                "parser/xmlschema.py", "", "the `encoding` parameter defaults of functions, which every caller passes"
            ),
            Caller(
                "_generation.py",
                "_prepare_atomic_generation_remote_lock",
                "the model outputs the lock is checked against",
            ),
            Caller("_target_selection.py", "", "the settings file and `http_local_ref_path` of a target render"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a profile selection names a profile: an empty name selects none, as no name does, for "
            "`--profile`, the `profile` of `load_pyproject_config()` and of a job, and each parent of `extends`; a run "
            "that selects none reads, watches, recommends for and names the base table"
        ),
        homes=(Home("_project_config.py", "names_profile"),),
        core="`_project_config.py:names_profile`",
        callers=(Caller("__main__.py"),),
    ),
    DecisionHome(
        decision=(
            "which option an enabled option turns on, over any value given for that option (`--use-annotated` turns on "
            "`--field-constraints`, `--use-type-alias-type` turns on `--use-type-alias`, "
            "`--intersect-combined-schema-keywords` turns on `--intersect-allof-keywords`), at every stage that "
            "applies option values, and which option of the table turns on each implied option that is on, for the "
            "warning where it was turned off"
        ),
        homes=(
            Home("_option_rules.py", "IMPLIED_OPTIONS"),
            Home("_option_rules.py", "implied_options"),
            Home("_option_rules.py", "implied_option_sources"),
            Home("_option_rules.py", "enabled_implied_options"),
            Home("_option_rules.py", "enable_implied_options"),
        ),
        core=(
            "`_option_rules.py`: `IMPLIED_OPTIONS`, `implied_options`, `implied_option_sources`, "
            "`enabled_implied_options`, `enable_implied_options`"
        ),
        callers=(
            Caller("_cli_config.py"),
            Caller("_option_stages.py"),
            Caller("base_config.py"),
            Caller("model/__init__.py"),
            Caller("parser/jsonschema.py"),
            Caller("preset.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which class carries the run-level model configuration (`--extra-fields`, "
            "`--allow-population-by-field-name`, `--allow-extra-fields`, `--use-attribute-docstrings`, ...) under "
            "`--use-generic-base-class`: it goes to the shared base class of an output type that builds one "
            "(`pydantic_v2.BaseModel`, `msgspec.Struct`), and the output type that writes it on each class and builds "
            "no base class (`pydantic_v2.dataclass`) leaves it out, which the run warns of with the items the type "
            "would have written"
        ),
        homes=(
            Home("model/output.py", "prepare_output_model_config"),
            Home("model/base.py", "DataModel.create_base_class_model"),
            Home("model/base.py", "DataModel.config_left_without_generic_base_class"),
            Home("model/pydantic_v2/base_model.py", "BaseModel.create_base_class_model"),
            Home("model/msgspec.py", "Struct.create_base_class_model"),
            Home("model/pydantic_v2/dataclass.py", "DataClass.config_left_without_generic_base_class"),
        ),
        core=(
            "`model/output.py:prepare_output_model_config`; `model/base.py:DataModel.create_base_class_model` and "
            "`DataModel.config_left_without_generic_base_class`; the overrides of `model/pydantic_v2/base_model.py` "
            "(`BaseModel.create_base_class_model`), `model/msgspec.py` (`Struct.create_base_class_model`) and "
            "`model/pydantic_v2/dataclass.py` (`DataClass.config_left_without_generic_base_class`)"
        ),
        callers=(Caller("parser/base.py"),),
    ),
    DecisionHome(
        decision=(
            "which options a run refuses or warns of together (an option that requires another, or a value of it, and "
            "two options that conflict), with which text and action (the package's `Error`, a `ValueError` that "
            "pydantic reports as an invalid configuration, a printed refusal, a printed warning), at which stage, in "
            "which order, and what the CLI reference documents for the same pair: one row per documented relation, the "
            "check on one of them; the stages see different values, so a row never changes stage: `base-validator` "
            "(every config as it is validated: on the command line the pyproject.toml values alone, then the arguments "
            "alone, never the merge), `cli-validator` (the command line's `Config` with the same two inputs, and the "
            "table `load_pyproject_config` reads), `cli-after-preset` (the command line's merged values after its "
            "preset and implied settings), `run-options` (a command's resolved run with its record; the "
            "`--use-specialized-enum` row reads the value given, row `specialized-enum-by-value`), `sentinel` (the "
            "stage of `generate()` that gives `--use-missing-sentinel` its target pydantic version, which every "
            "command runs too) and `parser-options` (`generate()` as it prepares the options of its parsers); "
            "`generate()` checks `base-validator`, `sentinel` and `parser-options` alone (row `cli-only-refusals`); "
            "the options and the input kinds a server or client target requires, which the CLI reference states for "
            "the option that selects it"
        ),
        homes=(
            Home("_option_rules.py", "OPTION_RELATIONS"),
            Home("_option_rules.py", "check_option_relations"),
            Home("_option_rules.py", "check_option_relation"),
            Home("_option_rules.py", "TARGET_REQUIRED_OPTIONS"),
            Home("_option_rules.py", "TARGET_INPUTS"),
        ),
        core=(
            "`_option_rules.py`: `OPTION_RELATIONS`, `check_option_relations`, `check_option_relation`, "
            "`TARGET_REQUIRED_OPTIONS`, `TARGET_INPUTS`"
        ),
        callers=(
            Caller("__main__.py", "_apply_model_run_options"),
            Caller("__main__.py", "_resolve_cli_config"),
            Caller("_cli_config.py"),
            Caller("_generation.py"),
            Caller("_option_stages.py"),
            Caller("base_config.py"),
        ),
        unrouted=(
            Caller("__main__.py", "_diff_against_validation_error"),
            Caller("__main__.py", "_reject_batch_input_diff"),
            Caller("__main__.py", "_generation_option_errors"),
            Caller("__main__.py", "_target_usage_errors"),
            Caller("__main__.py", "_run_config"),
            Caller("_option_rules.py", "_validate_output_datetime_class"),
            Caller(
                "_option_rules.py",
                "_validate_alias_generator",
                "refusals with their own relation in `CLI_OPTION_META` or none",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "which values the options of a run take before the parser exists, and what a user sees first where a value "
            "does not fit: the stages `preset` (the values a preset gives the fields that are not explicit to it; one "
            "that does not fit the target Python version is the package's `Error`), `implied-target` (the settings a "
            "server or client target needs that neither a source nor an earlier stage gave a value, the preset "
            "included), `sentinel` (the target pydantic version of `--use-missing-sentinel`) and `implied-model` (the "
            "constraint settings the other settings imply) run in that one order, each on the config the stages before "
            "it left; an entry point brings the record of where its values came from (`RunOptions`), names the stages "
            "it runs and where its own checks sit, and the stages read the record, never who calls: the implied model "
            "settings read the given fields as they were before the preset (row `implied-reads-given-before-preset`); "
            "the values of a stage that differ from the config's are applied to a copy, and the record that comes back "
            "names every field a stage gave a value, so nothing reads the fields a config has set after it came in; a "
            "call that ran `implied-model` ends, after the entry point's checks, with a `UserWarning` for each option "
            "that a source turned off (not a pyproject.toml value of an option that the `preset` stage of the call "
            "gave a value under a preset of an argument, which replaces it, row `preset-over-pyproject`) and that is "
            "on: where an enabled option turns it on, naming that option, where it came from (the preset that set it, "
            "the output model type it was set for, or that it was given as well) and how to turn both off (its "
            "argument, or its key where pyproject.toml gave it and no argument did); where the option that turns it on "
            "is off, as the command line's validator applied the row to the pyproject.toml values before an argument "
            "turned that option off (row `validator-stage-rows`), naming the key, the argument and how it is off (the "
            "key, or `--read-implied-options-from-merged-values`, under which `implied-model` gives it False, as the "
            "merged values say): a run shows it once, as a later resolution reads the resolved value as the given one "
            "and a call of other stages alone reports nothing"
        ),
        homes=(
            Home("_option_stages.py", "_run_option_stages"),
            Home("_option_stages.py", "_OPTION_STAGES"),
            Home("_option_stages.py", "_replaced_options"),
            Home("_option_stages.py", "_warn_of_replaced_options"),
            Home("_option_stages.py", "_resolve_preset"),
            Home("_shared_types.py", "Error"),
        ),
        core=(
            "`_option_stages.py`: `_run_option_stages` (the stages: `_OPTION_STAGES`), `_replaced_options`, "
            "`_warn_of_replaced_options`, `_resolve_preset` (the resolution and its `Error`, "
            "`_shared_types.py`: `Error`)"
        ),
        callers=(
            Caller("__main__.py"),
            Caller("_project_config.py"),
            Caller("_recommend/__init__.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether an option of a run was given, by whom and with which value, and which fields an option stage gave "
            "a value, so that every reader gets one answer: the given fields (the keys of the arguments and of the "
            "pyproject.toml values with profile and job merged, or the fields a `generate()` config has set; never a "
            "field that only a preset or an implied setting set), the fields explicit to a preset (the arguments alone "
            "when an argument selects the preset, which then replaces the pyproject.toml values: row "
            "`preset-over-pyproject`), the value a field was given (an argument's over the pyproject.toml one, or the "
            "value a set field of a `generate()` config had when its run started), the merged values, and the fields "
            "with a value from a source or from a stage; the record is built before any value is validated, is never "
            "written, and is shared by the copies of the config that carries it"
        ),
        homes=(
            Home("_run_record.py", "RunOptions"),
            Home("_run_record.py", "RunOptions.given"),
            Home("_run_record.py", "RunOptions.preset_explicit"),
            Home("_run_record.py", "RunOptions.set_fields"),
            Home("_run_record.py", "RunOptions.merged"),
            Home("_run_record.py", "RunOptions.given_value"),
            Home("_run_record.py", "RunOptions.staged_by"),
            Home("_run_record.py", "RunOptions.after"),
        ),
        core=(
            "`_run_record.py:RunOptions` (`given`, `preset_explicit`, `set_fields`, `merged`, `given_value`, "
            "`staged_by`, `after`)"
        ),
        callers=(
            Caller("__main__.py", "_get_job_config"),
            Caller("__main__.py", "_main"),
            Caller("_cli_config.py"),
            Caller("_option_stages.py"),
            Caller("_project_config.py"),
        ),
        unrouted=(
            Caller("_generation.py", "_parse_generation_run"),
            Caller("__main__.py", "_plan_jobs_unchecked"),
            Caller("__main__.py", "_batch_outer_settings"),
            Caller("_cli_messages.py", "_recommend_options_conflict"),
            Caller("_config_export.py", "_cli_config_values"),
            Caller(
                "prompt.py",
                "_current_options",
                ("they read the arguments of a command from the namespace, or name the source of a Pydantic floor"),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "which output model types are Pydantic's (`pydantic_v2.BaseModel`, `pydantic_v2.dataclass`): the outputs "
            "that take the MISSING sentinel, that warn of the coming `--use-annotated` default, for which a target "
            "that uses the sentinel implies Pydantic 2.14, that write a type alias as `TypeAliasType` before Python "
            "3.12, that take the Pydantic group of a preset, whose target packages depend on Pydantic, and the "
            "Pydantic family of `--input-model-ref-strategy reuse-foreign` (also for no output type); and the "
            "arguments a dataclass decorator takes, the keys of `DataclassArguments`"
        ),
        homes=(
            Home("enums.py", "_PYDANTIC_MODEL_TYPES"),
            Home("enums.py", "DataclassArguments"),
        ),
        core="`enums.py`: `_PYDANTIC_MODEL_TYPES`, `DataclassArguments`",
        callers=(
            Caller("_generation.py"),
            Caller("_option_table.py"),
            Caller("_target_binding.py"),
            Caller("model/base.py"),
        ),
        unrouted=(
            Caller("_openapi_codec_plan.py", "PydanticBackend"),
            Caller("_fastapi/target.py", "_BACKENDS", "a `Literal` type of the same values and the server's backends"),
        ),
    ),
    DecisionHome(
        decision=(
            "the choices of a command-line option that takes the values of an enum: the values of its members, in "
            "their order"
        ),
        homes=(Home("_option_table.py", "_values"),),
        core="`_option_table.py:_values`",
    ),
    DecisionHome(
        decision=(
            "which command-line options are those of a command, whose value no config carries (`--help`, "
            "`--generate-prompt`, `--job`, ...), so that a config field and the option table cannot drift: the rows "
            "marked `config=False`, the others each setting the config field of its dest"
        ),
        homes=(Home("_option_table.py", "COMMAND_DESTS"),),
        core="`_option_table.py`: `Option.config`, `COMMAND_DESTS`",
        callers=(
            Caller("_config_export.py"),
            Caller("prompt.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which command-line options are deprecated, and the message each one's help (`Deprecated: <message>`) and "
            "documentation row (`CLIOptionMeta.deprecated`, `deprecated_message`) give: the `cli-option` entries of "
            "the deprecation registry, by the flag each targets"
        ),
        homes=(Home("deprecations.py", "cli_deprecations"),),
        core="`deprecations.py:cli_deprecations`",
        callers=(
            Caller("_option_table.py"),
            Caller("cli_options.py"),
        ),
        unrouted=(
            Caller(
                "_cli_config.py", "", "the warnings an option emits when it is used, by registry id (`warn_deprecated`)"
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the namespace a parse of the command line starts from: colors on, every other option unset, in the "
            "namespace the argument parser fills"
        ),
        homes=(Home("arguments.py", "_reset_namespace"),),
        core="`arguments.py:_reset_namespace`",
        callers=(
            Caller("__main__.py"),
            Caller("_agent_skill_cli.py"),
        ),
    ),
    DecisionHome(
        decision="which command-line arguments set a config field to a value",
        homes=(Home("_option_names.py", "option_arguments"),),
        core="`_option_names.py:option_arguments`",
        callers=(
            Caller("cli_options.py"),
            Caller("preset.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the values that preset config items set, keyed by field name, as pyproject.toml spells them (each item's "
            "spelling is `PresetConfigItem.pyproject_value`)"
        ),
        homes=(Home("preset.py", "_pyproject_values"),),
        core="`preset.py:_pyproject_values`",
        callers=(
            Caller("_recommend/__init__.py"),
            Caller("_recommend/_rules.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the command-line arguments that set several config fields to values: each field's arguments "
            "(`option_arguments`) in the given order, a value that no option can express left out"
        ),
        homes=(Home("_option_names.py", "values_arguments"),),
        core="`_option_names.py:values_arguments`",
        callers=(Caller("cli_options.py"),),
    ),
    DecisionHome(
        decision=(
            "the value a configuration holds for a field as pyproject.toml spells it, the spelling that rule values "
            "and configured values are compared in"
        ),
        homes=(Home("_option_names.py", "configured_value"),),
        core="`_option_names.py:configured_value`",
        callers=(
            Caller("_recommend/__init__.py"),
            Caller("_recommend/_rules.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the config values that recommended options set together: each option's values in order, a later option's "
            "value of a field replacing an earlier one's"
        ),
        homes=(Home("_recommend/__init__.py", "_merged_values"),),
        core="`_recommend/__init__.py:_merged_values`",
    ),
    DecisionHome(
        decision=(
            "which classes of two generations of a trial are the same class: a key that one class holds on each side, "
            "the identity path of its model or the set of its field names (a class with fewer than two fields has "
            "none); a renamed pair is renumbered when the names differ in digits only"
        ),
        homes=(Home("_recommend/_metrics.py", "_match"),),
        core="`_recommend/_metrics.py:_match`",
    ),
    DecisionHome(
        decision=(
            "how the recommender names a trial candidate next to another configuration: that configuration's label "
            "(`current`, `preset`, `recommended` or the selected candidate), then `+` or `-` and the decision of the "
            "option the candidate adds or removes"
        ),
        homes=(Home("_recommend/__init__.py", "_label"),),
        core="`_recommend/__init__.py:_label`",
    ),
    DecisionHome(
        decision=(
            "how the recommender fills a text with the signals of a schema: the counts and facts by name, an empty "
            "fact written as `none`"
        ),
        homes=(Home("_recommend/_rules.py", "format_text"),),
        core="`_recommend/_rules.py:format_text`",
        callers=(Caller("_recommend/_report.py"),),
    ),
    DecisionHome(
        decision=(
            "how a text report of the command line wraps a paragraph: lines of at most 100 columns, never broken at a "
            "hyphen, the first line and the others each after its indent"
        ),
        homes=(Home("_message_text.py", "wrapped_lines"),),
        core="`_message_text.py:wrapped_lines`",
        callers=(Caller("layer:shared"),),
    ),
    DecisionHome(
        decision=(
            "the JSON text of a machine-readable output of the command line and of the JSON Schemas of its outputs and "
            "config: indented by two spaces, in the style each output was released with, row `ordered` (key order and "
            "non-ASCII text kept: the generation, check, batch, command and recommendation payloads, model metadata), "
            "`sorted` (sorted keys: the prompt payload and its schema, the remote lock) or `sorted-ascii` (sorted "
            "keys, non-ASCII text escaped: the registry and preset listings, the config schema); a document whose "
            "array is not held in memory (the jobs of a batch run, the resources of the remote lock) is written item "
            "by item in the same bytes"
        ),
        homes=(
            Home("_json_output.py", "dump_json"),
            Home("_json_output.py", "schema_document"),
            Home("_json_output.py", "JSON_SCHEMA_DRAFT_2020_12"),
            Home("_json_output.py", "write_streamed_json"),
        ),
        core=(
            "`_json_output.py`: `dump_json`, `schema_document` (`JSON_SCHEMA_DRAFT_2020_12`, re-exported by "
            "`model_metadata.py`), `write_streamed_json`"
        ),
        callers=(Caller("layer:shared"),),
    ),
    DecisionHome(
        decision=(
            "the keys every structured JSON output of the command line starts with, before its `kind`: `version` 1 and "
            "`format` `json`"
        ),
        homes=(
            Home("_json_output.py", "OUTPUT_HEAD"),
            Home("_json_output.py", "OutputHead"),
            Home("prompt.py"),
        ),
        core=(
            "`_json_output.py:OUTPUT_HEAD` (typed by `OutputHead`, which `_Envelope` of `prompt.py` declares as "
            "payload fields)"
        ),
    ),
    DecisionHome(
        decision=(
            "the payload `--emit-model-metadata` writes: `version` 1, then the generated models (none for a run that "
            "collected no metadata)"
        ),
        homes=(
            Home("model_metadata.py", "model_metadata_payload"),
            Home("model_metadata.py", "ModelMetadata"),
        ),
        core="`model_metadata.py:model_metadata_payload` (typed by `ModelMetadata`)",
        callers=(Caller("parser/base.py"),),
    ),
    DecisionHome(
        decision=(
            "how a registry of the command line (deprecations, experimental features) is listed: its entries as JSON "
            "(`sorted-ascii`), a text table (each entry's wrapped note after it where the registry's page sets "
            "`table_notes`: experimental features) or a Markdown page with a summary table and the details of each "
            "entry, the format `--list-deprecations` / `--list-experimental` names, the JSON items of its "
            "`--output-format json` payload, and the release-note sections of a version (a heading and a bullet per "
            "entry, only when it has entries)"
        ),
        homes=(
            Home("_registry_render.py", "_RegistryPage"),
            Home("_registry_render.py", "_render_registry"),
            Home("_registry_render.py", "_render_registry_table"),
            Home("_registry_render.py", "_render_registry_markdown"),
            Home("_registry_render.py", "_render_registry_entries_json"),
            Home("_registry_render.py", "_render_release_notes"),
        ),
        core=(
            "`_registry_render.py`: `_RegistryPage`, `_render_registry`, `_render_registry_table`, "
            "`_render_registry_markdown`, `_render_registry_entries_json`, `_render_release_notes`"
        ),
        callers=(
            Caller("deprecations.py"),
            Caller("experimental.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how an option of the command line is found and described: the item of each option (its flags, "
            "documentation row, relations, `pyproject.toml` key, the dated presets that set it and the recommender's "
            "decision), the query rules and the text and JSON items of `--search-options`"
        ),
        homes=(
            Home("_option_search.py", "option_records"),
            Home("_option_search.py", "preset_participation"),
            Home("_option_search.py", "recommender_decision"),
            Home("_option_search.py", "search_options"),
            Home("_option_search.py", "render_option_search"),
            Home("_option_search.py", "label_lines"),
        ),
        core=(
            "`_option_search.py`: `option_records`, `preset_participation`, `recommender_decision`, `search_options`, "
            "`render_option_search`, `label_lines`"
        ),
        callers=(Caller("__main__.py", "_print_option_search"),),
    ),
    DecisionHome(
        decision=(
            "the JSON Schemas `--output-format-json-schema` prints: their names, in the order of the option's choices, "
            "the function that writes each, and where the command line prints it, row `argv` (before the argument "
            "parser loads, when the request is the whole command: `config`, `generation`, `model-metadata`, "
            "`structured-output`), `parsed` (once the parser has read the command, before `--version`: "
            "`generate-prompt`) or `main` (where the command handles `--version`: `recommend-options`); a parsed "
            "command with the options of `--install-skill` steps aside from the fast paths, so that every name refuses "
            "them without it"
        ),
        homes=(
            Home("_json_output.py", "JSON_SCHEMA_NAMES"),
            Home("_json_output.py", "json_schema_path"),
            Home("_json_output.py", "json_schema_text"),
        ),
        core="`_json_output.py`: `JSON_SCHEMA_NAMES`, `json_schema_path`, `json_schema_text`",
        callers=(Caller("__main__.py"),),
    ),
    DecisionHome(
        decision=(
            "targets: whether a type admits None and how None is stripped (the target half of the null row above; a "
            "target never inspects members for `NoneType`)"
        ),
        homes=(Home("model/_decisions/nullability.py", "written_annotation_null"),),
        core="`model/_decisions/nullability.py` (`written_annotation_null` for an annotation the document writes)",
        callers=(Caller("_target_types.py"),),
    ),
    DecisionHome(
        decision=(
            "targets: the JSON and lexical kind of a type's values (the kind tables of codecs, parameters, forms and "
            "parts), and the kind of each strict or constrained Pydantic scalar type, which the lexical kinds and the "
            "client's JSON types both read"
        ),
        homes=(
            Home("_target_types.py", "TypeTables.json_kinds"),
            Home("_target_types.py", "_LEAF_KINDS"),
            Home("_target_types.py", "CONSTRAINED_SCALARS"),
            Home("_target_types.py", "_VOCABULARIES"),
            Home("_target_types.py", "TypeTables.lexical_kind"),
        ),
        core=(
            "`_target_types.py:TypeTables.json_kinds` (one table by class, `_LEAF_KINDS` with `CONSTRAINED_SCALARS`, "
            "and the vocabularies `schema`, `codec` and `lexical` as rows of `_VOCABULARIES`), "
            "`TypeTables.lexical_kind`"
        ),
        callers=(
            Caller("_client/codec_plan.py"),
            Caller("_client/model_facts.py"),
            Caller("_json_schema.py"),
            Caller("_openapi_wire_plan.py"),
            Caller("_target_binding.py"),
            Caller("_target_types.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a parser builds a field it writes: the field class's constructor (its validation-free form for the "
            "`property` row where the class declares one), the configured field options each kind of field takes (a "
            "new option reaches every kind unless its row leaves it out; rows `property`, `typename`, `array-root`, "
            "`root`, `enum-member`, `bare`, and `legacy-graphql-field`, `legacy-boolean-property`, "
            "`legacy-alias-option-only`), the alias or validation aliases and the `--serialization-aliases` entry of a "
            "named field; the name, original name and aliases that a copy takes from the placeholder it replaces, and "
            "those a field built earlier takes for a new name (rows `required-copy`, `final-class`, `rename`), in the "
            "form the field class writes them (`DataModelFieldBase.alias_form`: a field before Pydantic 2.4 writes a "
            "non-identifier alias as the serialization alias and a validation alias, as its constructor does, unless "
            "its class has a generated base class, whose signature the class takes, so the alias stays `alias=`; "
            "`GenerationStore.set_field_identity` and `rename_field` write it, for the class the caller says inherits "
            "or the model that holds the field, and `set_base_classes` writes it again for the fields of a model it "
            "leaves without a base class, as L3 `delete_duplicate_models` leaves a model whose only base is a root "
            "model); whether a required field keeps its default beside `required` under `--use-default` "
            "(`use_default_with_required`), where it is built and where a required name makes it required later; the "
            "description of a GraphQL enum value, which its member takes in its extras only where "
            "`--use-field-description` or `--use-inline-field-description` writes it (a Pydantic field with a "
            "description registers the `Field` import, which moves the order of the module imports)"
        ),
        homes=(
            Home("parser/base.py", "Parser._build_field"),
            Home("parser/base.py", "Parser._field_policy"),
            Home("parser/base.py", "Parser._field_option_kwargs"),
            Home("parser/base.py", "Parser._field_aliases"),
            Home("parser/base.py", "Parser._take_field_aliases"),
            Home("parser/_field_rows.py", "FieldRow"),
            Home("parser/_field_rows.py", "FieldFacts"),
            Home("parser/_field_rows.py", "FieldAliasRow"),
            Home("parser/_field_rows.py", "FieldIdentity"),
            Home("parser/_field_rows.py", "FIELD_OPTIONS_LEFT_OUT"),
            Home("parser/_field_rows.py", "field_options_left_out"),
            Home("parser/_field_rows.py", "FIELD_ROWS_BUILT_WITHOUT_VALIDATION"),
            Home("parser/_field_rows.py", "FIELD_ROWS_WITHOUT_VALIDATION_ALIASES"),
            Home("parser/_field_rows.py", "uses_default_with_required"),
            Home("parser/_passes/_shared.py", "placeholder_identity"),
            Home("model/base.py", "DataModelFieldBase.alias_form"),
            Home("model/pydantic_v2/dataclass.py", "DataModelFieldBackport"),
            Home("parser/generation.py", "_write_alias_form"),
        ),
        core=(
            "`parser/base.py:Parser._build_field` over `Parser._field_policy` (the constructor of each row with the "
            "`Parser._field_option_kwargs` it takes, read once per run), `Parser._field_aliases`, "
            "`Parser._take_field_aliases`; `parser/_field_rows.py`: `FieldRow`, `FieldFacts`, `FieldAliasRow`, "
            "`FieldIdentity`, `FIELD_OPTIONS_LEFT_OUT`, `field_options_left_out` (the `legacy-*` rows take every "
            "option under `--apply-field-options-to-every-field`), `FIELD_ROWS_BUILT_WITHOUT_VALIDATION`, "
            "`FIELD_ROWS_WITHOUT_VALIDATION_ALIASES`, `uses_default_with_required`; "
            "`parser/_passes/_shared.py:placeholder_identity`; `model/base.py:DataModelFieldBase.alias_form` (the form "
            "is written by `model/pydantic_v2/dataclass.py:DataModelFieldBackport` and "
            "`parser/generation.py:_write_alias_form`)"
        ),
        callers=(
            Caller("model/__init__.py"),
            Caller("parser/_field_copies.py"),
        ),
        unrouted=(
            Caller(
                "model/pydantic_v2/base_model.py",
                "BaseModel.create_typed_extra_field",
                "the typed extra field of a generated model",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the method resolution order of generated models and the effective fields a model has with its bases "
            "(targets enumerate members through it, not by their own C3): the C3 merge and walk over any item, by rule "
            "`first-head` (the generator's order: a conflict takes the first head, a cycle is cut where the walk meets "
            "it) or `python` (Python's order, None where Python refuses the class), the descendants-first order of "
            "bases, and the member each name resolves to through that order (the first owner that declares it, at the "
            "place of the last: msgspec's struct options, the fields of a TypedDict; or, as dataclasses, Pydantic and "
            "msgspec collect fields, the field of the first base whose own bases or itself declare it: the fields of "
            "every other model and the fields a target binds), with whether a field takes a positional place in the "
            "constructor"
        ),
        homes=(
            Home("_mro.py", "c3_merge"),
            Home("_mro.py", "linearize"),
            Home("_mro.py", "sort_descendants_first"),
            Home("_mro.py", "resolve_members"),
            Home("_mro.py", "collect_members"),
            Home("model/base.py", "linearize_data_models"),
        ),
        core=(
            "`_mro.py`: `c3_merge`, `linearize`, `sort_descendants_first`, `resolve_members`, `collect_members`; "
            "`model/base.py:linearize_data_models` (the models' order, from the snapshot of their bases)"
        ),
        callers=(
            Caller("layer:output-model"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:shared"),
        ),
    ),
    DecisionHome(
        decision=(
            "which schema parts a model inherits and in what order a reader meets them, hence which ancestor's "
            "declaration of a property it takes: the inherited schemas of the bases in C3 order, each as its parts, "
            "the schema first (row `c3`: the first declaration of a property wins), or ancestors first, each with its "
            "members first (row `ancestor-first`: the order of the fields a request or response variant collects); the "
            "parts are the members `all_of_members` reads"
        ),
        homes=(
            Home("parser/_inherited_schemas.py", "walk_inherited_schemas"),
            Home("parser/_inherited_schemas.py", "_InheritedSchema"),
            Home("parser/_inherited_schemas.py", "_BaseList"),
        ),
        core=(
            "`parser/_inherited_schemas.py:walk_inherited_schemas` (the records `_InheritedSchema` and `_BaseList` "
            "keep what is read of a reference key and of a tuple of keys)"
        ),
        callers=(Caller("parser/jsonschema.py"),),
        unrouted=(
            Caller("parser/_rw_split.py", "join_rw_model_property_flags"),
            Caller(
                "parser/_schema_validators.py",
                "get_input_names_by_property",
                (
                    "open: the read/write flags of a schema from its members as written, and the names a base "
                    "without a model declares from its own `properties` alone"
                ),
            ),
            Caller(
                "parser/_rw_split.py",
                "collect_inherited_fields_for_request_response",
                (
                    "another rule: it reads the C3 order and takes for each name the first schema whose own "
                    "fields hold it"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "Pydantic `extra`, closedness and by-name configuration of a model through its bases (targets read it, "
            "never derive it)"
        ),
        homes=(
            Home("model/pydantic_v2/base_model.py", "_PydanticV2Model._applied_config_items"),
            Home("model/pydantic_v2/dataclass.py"),
        ),
        core=(
            "`model/pydantic_v2/base_model.py`, `model/pydantic_v2/dataclass.py`: `_applied_config_items` (a model "
            "merges its bases' in order, then its own; a dataclass applies its own, else its first base's)"
        ),
        callers=(
            Caller("_fastapi/plan.py"),
            Caller("_openapi_codec_plan.py"),
            Caller("_target_binding.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "targets: the structure and spelling of a model type: the model's `TypeExpr`, frozen once at the seam (no "
            "target builds, unwraps or inspects a type view for a decision)"
        ),
        homes=(
            Home("types.py", "type_expr_of"),
            Home("types.py", "render_type_expr"),
        ),
        core="`types.py`: `type_expr_of`, `render_type_expr`; planned: `freeze_type` in `_target_types.py`",
    ),
    DecisionHome(
        decision=(
            "targets: the Python builtins a type names bare, which a module's own names must not shadow: the twelve "
            "classes a `BuiltinType` names (`bool`, `bytes`, `complex`, `float`, `int`, `str`, `object`, `list`, "
            "`set`, `frozenset`, `dict`, `tuple`)"
        ),
        homes=(Home("_target_contract.py", "BuiltinName"),),
        core="`_target_contract.py:BuiltinName`",
        callers=(
            Caller("_target_binding.py"),
            Caller("_target_module.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "targets: the operation plan both targets read (groups, operation and argument names, settings resolution, "
            "parameters and defaults, media, bodies, responses, status classes, bodyless statuses, forms, parts, "
            "security requirements); where the client and the server differ, a named policy row"
        ),
        homes=(
            Home("_target_operations.py", "declared_in"),
            Home("_target_operations.py", "declared_media_type"),
            Home("_target_operations.py", "json_null"),
            Home("_target_operations.py", "coded_use"),
            Home("_target_operations.py", "native_type"),
            Home("_target_operations.py", "UNSPELLABLE"),
            Home("_target_operations.py", "binding_problem"),
            Home("_target_operations.py", "operation_docstring"),
            Home("_target_operations.py", "raise_planned"),
            Home("_target_operations.py", "TargetPolicy"),
            Home("_target_operations.py", "CLIENT"),
            Home("_target_operations.py", "SERVER"),
        ),
        core=(
            "`_target_operations.py` (the computations both targets share today: the grouping tag, derived operation "
            "and type names, argument names and `--aliases` entries, settings resolution, path placeholder checks, "
            "whether a document declares a declaration itself (`declared_in`), a media key's normalized type and its "
            "refusal (`declared_media_type`), whether a body or response sends JSON null (`json_null`), whether a "
            "body's model reads and writes it, all but raw bytes the models leave unconstrained (`coded_use`), the "
            "refusal of a use without a native type or with one no generated module can import (`native_type`, "
            "`UNSPELLABLE`, reported at the binding stage by `binding_problem`), the text of an operation's docstring "
            "(`operation_docstring`: a configured description, else the operation's summary and description under "
            "`--use-schema-description`, else its route after the policy's verb), and the stop of a planning phase "
            "(`raise_planned`); the differences are rows of `TargetPolicy`, `CLIENT` and `SERVER`; statuses and media "
            "types are the HTTP vocabulary row's)"
        ),
        callers=(
            Caller("_client/codec_plan.py"),
            Caller("_client/plan.py"),
            Caller("_client/render.py", "_Resources.docstring"),
            Caller("_client/security.py"),
            Caller("_client/tools.py"),
            Caller("_fastapi/plan.py"),
            Caller("_fastapi/render.py", "ServerRenderer.method"),
        ),
    ),
    DecisionHome(
        decision=(
            "targets: how a model use's native codec is chosen and copied, alike in both targets: the file a target "
            "copies and the module generated code imports from of each model codec runtime module, and the runtime "
            "module that writes the extra members of Pydantic dataclasses, which Pydantic never dumps (its files, its "
            "own and those of the codec modules it imports, its module, the serializer a client's codecs take and the "
            "JSON writer a server's responses dump by)"
        ),
        homes=(
            Home("_openapi_codec_plan.py", "codec_file"),
            Home("_openapi_codec_plan.py", "codec_module"),
            Home("_openapi_codec_plan.py", "ExtrasRuntime"),
            Home("_openapi_codec_plan.py", "EXTRAS"),
        ),
        core="`_openapi_codec_plan.py`: `codec_file`, `codec_module`, `ExtrasRuntime` (`EXTRAS`)",
        callers=(
            Caller("_client/codec_plan.py"),
            Caller("_client/codec_render.py"),
            Caller("_client/render.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "targets: how the targets read one accepted batch: its type uses and symbols by identity, the field "
            "bindings of each symbol in the order its class declares them, the value use of each schema occurrence by "
            "its location and direction, the facts of the value an alias or root model stands for (the one member the "
            "binder gives it), whether a parameter, header or request body is required (its `required` fact, which the "
            "binder records as the parser reads it, a value such as `'yes'` or `1` included, and refuses where the "
            "parser does: `_target_binding.py:_read_required`; true for a path parameter a placeholder names; a header "
            "records no location or name, which its headers map implies), and the first reference of a declaration "
            "that reaches no object or whose document does not load"
        ),
        homes=(
            Home("_target_contract.py", "uses_by_id"),
            Home("_target_contract.py", "symbols_by_id"),
            Home("_target_contract.py", "members_by_consumer"),
            Home("_target_contract.py", "schema_uses"),
            Home("_target_contract.py", "wrapped_facts"),
            Home("_target_contract.py", "wrapped_type"),
            Home("_target_contract.py", "is_required"),
            Home("_target_contract.py", "unresolved_reference"),
        ),
        core=(
            "`_target_contract.py`: `uses_by_id`, `symbols_by_id`, `members_by_consumer`, `schema_uses`, "
            "`wrapped_facts`, `wrapped_type`, `is_required`, `unresolved_reference`"
        ),
        callers=(
            Caller("_client/model_facts.py"),
            Caller("_client/plan.py"),
            Caller("_client/security.py"),
            Caller("_fastapi/plan.py"),
            Caller("_openapi_wire_plan.py"),
            Caller("_target_types.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "targets: the id of a type use a binding records (`TypeUseId`): the sites a use is located at (its use "
            "site, schema and declaration, each in its loaded document), the direction its role reads or sends "
            "(`neutral` for a schema's own use), and the neutral value use a schema has of itself, which `schema_uses` "
            "binds and the lookups of the extra and helper schemas find by that id"
        ),
        homes=(Home("_target_binding.py", "_SchemaUses.use_id"),),
        core="`_target_binding.py:_SchemaUses.use_id`",
        callers=(Caller("_target_binding.py"),),
    ),
    DecisionHome(
        decision=(
            "what the wire declarations of an operation hold, read alike by the wire plan and both targets: the "
            "children of a declaration of one kind, in order (`children_of`: a response's media, headers and links, a "
            "body's media, a media's encodings, an encoding's headers), the media of an operation's request body, none "
            "without one (`request_media`), and the headers the encodings of that body declare (`encoding_headers`)"
        ),
        homes=(
            Home("_target_contract.py", "children_of"),
            Home("_target_contract.py", "request_media"),
            Home("_target_contract.py", "encoding_headers"),
        ),
        core="`_target_contract.py`: `children_of`, `request_media`, `encoding_headers`",
        callers=(
            Caller("_client/plan.py", "Planner._headers"),
            Caller("_client/plan.py", "Planner.media_list"),
            Caller("_client/plan.py", "_encoded"),
            Caller("_client/plan.py", "encoding_header_uses"),
            Caller("_client/plan.py", "form_uses"),
            Caller("_client/plan.py", "style_uses"),
            Caller("_client/target.py"),
            Caller("_fastapi/plan.py"),
            Caller("_openapi_wire_plan.py", "_headers"),
            Caller("_openapi_wire_plan.py", "_unnamed"),
            Caller("_openapi_wire_plan.py", "media_encodings"),
        ),
        unrouted=(
            Caller("_openapi_wire_plan.py", "operation_uses"),
            Caller("_openapi_wire_plan.py", "_content_parameter"),
            Caller(
                "_client/plan.py",
                "Planner.media",
                (
                    "the children a use walk descends into, the content of a content parameter and the "
                    "encodings of a media that need a header only parts carry"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the style a parameter or a form member's encoding writes and whether it explodes (OpenAPI: the Encoding "
            "Object's `style` and `explode` follow the Parameter Object's): the style defaults by the location, and an "
            "`explode` that is not given is true for the form and cookie styles"
        ),
        homes=(Home("_openapi_wire_plan.py", "_style_of"),),
        core="`_openapi_wire_plan.py:_style_of`",
        unrouted=(
            Caller("_fastapi/plan.py", "_planned"),
            Caller("_client/plan.py", "_encoded", "whether an encoding's written facts differ from the defaults"),
        ),
    ),
    DecisionHome(
        decision=(
            "which keywords of a schema hold subschemas, the shape of each value (a map of named schemas, a list, one, "
            "or one or a list) and the roles each keyword plays (applicator, in place, conditional, child of an array "
            "or an object, unmatched, unevaluated, held as a `JsonSchemaObject` field, definitions); a walker that "
            "visits another set or order than a role gives keeps it as a named view of the table; the keywords that "
            "hold schemas only for references (`DEFINITION_KEYS`) and those whose values are instance data; the "
            "subschemas one keyword holds, read by its shape, and the walk over every value of a loaded JSON value "
            "(the tool table of a generated client keeps its own copy of the keywords that hold schemas, "
            "`_runtime/client/tools.py`: `_NAMING` and `_HOLDING`, as the runtime never imports the generator)"
        ),
        homes=(
            Home("_json_schema.py", "SCHEMA_POSITIONS"),
            Home("_json_schema.py", "SCHEMA_SHAPES"),
            Home("_json_schema.py", "schema_positions"),
            Home("_json_schema.py", "DEFINITION_KEYS"),
            Home("_json_schema.py", "INSTANCE_DATA_KEYWORDS"),
            Home("_json_schema.py", "subschema_entries"),
            Home("_json_schema.py", "json_nodes"),
            Home("_json_schema.py", "SCHEMA_MAP_KEYS"),
            Home("_json_schema.py", "SCHEMA_VALUE_KEYS"),
            Home("_json_schema.py", "COMBINATOR_POSITIONS"),
            Home("_json_schema.py", "NAMED_SCHEMA_MAPS"),
            Home("_json_schema.py", "MODELED_SCHEMA_MAPS"),
            Home("_json_schema.py", "ITEM_POSITIONS"),
            Home("_json_schema.py", "NAMESPACE_DEFINITION_KEYS"),
            Home("_json_schema.py", "MODEL_VALUE_POSITIONS"),
            Home("_json_schema.py", "REF_PRE_PASS_FIELDS"),
            Home("_json_schema.py", "REF_PRE_PASS_POSITIONS"),
        ),
        core=(
            "`_json_schema.py`: `SCHEMA_POSITIONS`, `SCHEMA_SHAPES`, `schema_positions`, `DEFINITION_KEYS`, "
            "`INSTANCE_DATA_KEYWORDS`, `subschema_entries`, `json_nodes`; views `SCHEMA_MAP_KEYS`, "
            "`SCHEMA_VALUE_KEYS`, `COMBINATOR_POSITIONS`, `NAMED_SCHEMA_MAPS`, `MODELED_SCHEMA_MAPS`, "
            "`ITEM_POSITIONS`, `NAMESPACE_DEFINITION_KEYS`, `MODEL_VALUE_POSITIONS`, `REF_PRE_PASS_FIELDS`, "
            "`REF_PRE_PASS_POSITIONS`"
        ),
        callers=(
            Caller("_client/protocols.py"),
            Caller("_input_model_transport.py"),
            Caller("_recommend/_metrics.py"),
            Caller("_recommend/_signals.py"),
            Caller("input_model.py"),
            Caller("input_model_result.py"),
            Caller("parser/_all_of_values.py"),
            Caller("parser/_inherited_schemas.py"),
            Caller("parser/_intersection.py"),
            Caller("parser/_schema_documents.py"),
            Caller("parser/_schema_object.py"),
            Caller("parser/_schema_reading.py"),
            Caller("parser/_schema_refs.py"),
            Caller("parser/_schema_validators.py"),
            Caller("parser/jsonschema.py"),
            Caller("parser/xmlschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a block runs with the generator's own warnings ignored (a retry parse, a recommendation trial, a "
            "probe of a type: the run the user sees reports them): the warning filters saved, one category (every "
            "warning by default) ignored while the block runs, and the filters restored after it"
        ),
        homes=(Home("_warning_control.py", "quiet"),),
        core="`_warning_control.py:quiet`",
        callers=(
            Caller("__main__.py"),
            Caller("_generation.py"),
            Caller("_recommend/_trial.py"),
            Caller("parser/_inherited_schemas.py"),
            Caller("parser/base.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a warning about a schema is shown: once per parse for each key it reports (the schema's location, "
            "with the keywords or patterns it names), recorded in that warning's set of the parser once the warning is "
            "shown, so a block whose warnings the filters ignore (`quiet`, as the inherited property map and the "
            "request/response walk read schemas) leaves the key to the parse that shows it"
        ),
        homes=(Home("_warning_control.py", "first_report"),),
        core="`_warning_control.py:first_report`",
        callers=(Caller("parser/jsonschema.py"),),
    ),
    DecisionHome(
        decision=(
            "which frames a warning's `stacklevel` and the caller of `Parser.parse()` skip: the wrappers that "
            "`--debug` puts around the functions it traces"
        ),
        homes=(Home("_warning_control.py", "is_tracer_frame"),),
        core="`_warning_control.py:is_tracer_frame`",
        callers=(Caller("parser/_pipeline.py"),),
    ),
    DecisionHome(
        decision=(
            "which module the filters of a warning match, for code that moved out of a public module: the module "
            "it came from, and the package for a frame in the generation core"
        ),
        homes=(Home("_warning_control.py", "warn_at_frame"),),
        core="`_warning_control.py:warn_at_frame`",
        callers=(
            Caller("parser/_passes/_warnings.py"),
            Caller("parser/_pipeline.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a message lists items in English: the conjunction before the last item, also after a serial comma "
            "from three items on, or between every two items; and the first items of a longer list followed by how "
            "many more there are"
        ),
        homes=(
            Home("_message_text.py", "english_list"),
            Home("_message_text.py", "listed_with_more"),
        ),
        core="`_message_text.py:english_list`, `_message_text.py:listed_with_more`",
        callers=(
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:requirements"),
            Caller("layer:shared"),
            Caller("layer:target"),
        ),
    ),
    DecisionHome(
        decision=(
            "which form a word of a message takes for a count: the one form for exactly one, else the other (by "
            "default the word with `s`, or `es` after an `s`), also with the count written before it"
        ),
        homes=(
            Home("_message_text.py", "for_count"),
            Home("_message_text.py", "counted"),
        ),
        core="`_message_text.py:for_count`, `_message_text.py:counted`",
        callers=(
            Caller("layer:output-model"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:shared"),
            Caller("layer:shared-model"),
            Caller("layer:target"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a message, a help text or a registry entry names an extra of the generator: its requirement "
            "(`datamodel-code-generator[x]`) and the pip command that installs it, written as a shell runs it (no "
            "prompt character), as a code span or as plain text"
        ),
        homes=(
            Home("_message_text.py", "extra_requirement"),
            Home("_message_text.py", "install_command"),
        ),
        core="`_message_text.py:extra_requirement`, `_message_text.py:install_command`",
        callers=(
            Caller("layer:parser"),
            Caller("layer:shared"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a block runs with context variables set (the scopes of an invocation, a parse or a rendering): each "
            "variable set to its value in order before the block, and reset by its token in reverse order after it, "
            "also when the block raises"
        ),
        homes=(Home("_context_scope.py", "context_values"),),
        core="`_context_scope.py:context_values`",
        callers=(
            Caller("_naming_hint.py"),
            Caller("_parse_memo.py"),
            Caller("_source.py"),
            Caller("deprecations.py"),
            Caller("input_model.py"),
            Caller("model/base.py"),
            Caller("parser/_passes/_state.py"),
            Caller("parser/base.py"),
            Caller("reference.py"),
            Caller("util.py"),
            Caller("watch_dependencies.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the reason (`Why`) a field's render plan records for an item that more than one output backend writes "
            "(the plain or `Annotated` annotation; the default as given, written alone after the annotation, "
            "Pydantic's `MISSING`, or none for a required field; the factory of a mutable default or of an optional "
            "nested model; a forced assignment; an explicit alias; a constraint the type does not take): its rule, "
            "keyword and option, one value each; a reason only one backend writes stays in that backend's module"
        ),
        homes=(
            Home("model/_render_plan.py", "PLAIN_ANNOTATION"),
            Home("model/_render_plan.py", "UNTAKEN_BY_TYPE"),
            Home("model/_render_plan.py", "Why"),
            Home("model/_render_plan.py", "RuleId"),
        ),
        core="`model/_render_plan.py` (`PLAIN_ANNOTATION` to `UNTAKEN_BY_TYPE`, beside `Why` and `RuleId`)",
        callers=(
            Caller("model/base.py"),
            Caller("model/dataclass.py"),
            Caller("model/msgspec.py"),
            Caller("model/pydantic_base.py"),
            Caller("model/pydantic_v2/base_model.py"),
            Caller("model/pydantic_v2/dataclass.py"),
            Caller("model/typed_dict.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a message, a warning or the model metadata names the schema object it is about: its location as "
            "`document#pointer` with the document URL redacted (`redact_reference`), or the caller's text when it has "
            "none; the parse path of a `SchemaParseError`, which redacts each part when it is printed; a message about "
            "a text that may hold a lone surrogate names the location, else that of a model, else the model's path, "
            "with each lone surrogate written as its escape, which no UTF-8 stream prints"
        ),
        homes=(
            Home("_url_redaction.py", "named_location"),
            Home("parser/_schema_object.py", "_named_path"),
            Home("reference.py", "named_schema_location"),
            Home("_message_text.py", "printable_text"),
        ),
        core=(
            "`_url_redaction.py:named_location`, `parser/_schema_object.py:_named_path`, "
            "`reference.py:named_schema_location`, `_message_text.py:printable_text`"
        ),
        callers=(
            Caller("layer:output-model"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
        ),
    ),
    DecisionHome(
        decision=(
            "how the parse of the input sources ends: after the parse in its block, the targets the parsed documents "
            "leave (row `resolve`: the targets the sources reserve, `_resolve_unparsed_json_pointer`, for JSON Schema, "
            "Avro, XML Schema and Protocol Buffers; OpenAPI's `_resolve_specification_targets`, which parses the "
            "models specialized for a dynamic scope first and the models that parameter models use last; AsyncAPI's "
            "`_resolve_asyncapi_unparsed_json_pointer`, which reads each target in the document of its context), then "
            "`_end_schema_parsing`, and on every path the release of the inherited-field state "
            "(`_clear_inherited_field_caches`) and of the local source cache"
        ),
        homes=(Home("parser/jsonschema.py", "JsonSchemaParser._parsing_session"),),
        core="`parser/jsonschema.py:JsonSchemaParser._parsing_session`",
        callers=(Caller("parser/_schema_documents.py"),),
    ),
    DecisionHome(
        decision=(
            "how a cache of a run or of the process bounds what it keeps: a map of the most recently used keys, where "
            "a read of a key it holds makes that key the most recently used (unless the reader refuses the value, as a "
            "stale XML Schema entry) and a write drops the least recently used keys past the bound the caller gives, "
            "returning what it dropped; a cache that keeps a value only from the second sighting of its key marks the "
            "keys it saw in such a map"
        ),
        homes=(
            Home("_caches.py", "BoundedLru"),
            Home("_caches.py", "BoundedLru.recent"),
            Home("_caches.py", "BoundedLru.put"),
            Home("_caches.py", "SeenKeys.mark"),
        ),
        core="`_caches.py`: `BoundedLru` (`recent`, `put`), `SeenKeys.mark`",
        callers=(
            Caller("_source.py"),
            Caller("http.py"),
            Caller("model/base.py"),
            Caller("parser/xmlschema.py"),
        ),
        unrouted=(
            Caller(
                "_runtime/protocols/cache_stores.py",
                "_Entries",
                "generated packages copy it, and it never imports the generator",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "which nodes a walk from some starts reaches, and in which order: a stack walk that takes the node pushed "
            "last first (the last start first), takes a node unless it took one of the same key before (the node "
            "itself, or its key, such as a model's identity or a name), and pushes the nodes the visit of the node "
            "returns, in their order; a walk that needs only the set of nodes reads the same walk"
        ),
        homes=(Home("_graph.py", "reach"),),
        core="`_graph.py:reach`",
        callers=(
            Caller("layer:input-model"),
            Caller("layer:output-model"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:shared"),
            Caller("layer:target"),
        ),
    ),
    DecisionHome(
        decision=(
            "which nodes reach some seeds: the seeds and every node from which an edge, or a chain of edges, leads to "
            "one of them; each user gives the edges (the types of a model's fields and its bases, or its bases alone)"
        ),
        homes=(Home("_graph.py", "reaching"),),
        core="`_graph.py:reaching`",
        callers=(
            Caller("layer:output-model"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:shared"),
        ),
    ),
    DecisionHome(
        decision=(
            "which loaded document the file part of a reference key names: the document at that file (`_get_ref_body`, "
            "which a parser may extend, as OpenAPI indexes the discriminators of each document it loads), or the "
            "document being parsed when the part is empty"
        ),
        homes=(Home("parser/_schema_refs.py", "ref_file_document"),),
        core="`parser/_schema_refs.py:ref_file_document`",
        callers=(
            Caller("parser/jsonschema.py"),
            Caller("parser/openapi_scope.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the value a reference key names: the document its file part names (`ref_file_document`), or a tree the "
            "reader gives, its fragment split by the parser's reading (`SlashNames`) or by the legacy row of the "
            "reader (`PointerReading`), and walked by row `refusing`; the record of a prepared tree keeps it by "
            "fragment and reading (`parser/_schema_graph.py:SchemaGraphBuilder.pointer_value`), so every reader of one "
            "tree shares it and the walks take a key's node from it"
        ),
        homes=(
            Home("parser/_schema_refs.py", "read_ref_value"),
            Home("parser/_schema_documents.py", "ref_value_in"),
            Home("parser/_schema_reading.py", "ref_fragment_tokens"),
        ),
        core=(
            "`parser/_schema_refs.py:read_ref_value` (in the loaded document; with `as_schema`, as a schema); "
            "`parser/_schema_documents.py:ref_value_in` (in a given tree); "
            "`parser/_schema_reading.py:ref_fragment_tokens`"
        ),
        callers=(
            Caller("parser/asyncapi.py"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._get_ref_raw_schema"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_all_of_single_ref"),
            Caller("parser/openapi.py"),
        ),
        unrouted=(
            Caller("parser/_schema_documents.py", "ref_pointer_parts"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_pointer_ref"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_base_stand_in"),
            Caller("parser/jsonschema.py", "JsonSchemaParser.resolve_ref"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_file"),
            Caller("parser/_schema_refs.py", "recursive_ref_target"),
            Caller(
                "parser/openapi_scope.py",
                "",
                "the readers of the parts of a key's pointer, split by the parser's reading",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the directory references from a loaded document resolve from: the document's directory, read from the "
            "file system once per parse, or none for a URL document; and the current base path a context sets again or "
            "the resolver's base path enters, set without reading the file system again (the resolver's base path "
            "joined to itself, read once per parse)"
        ),
        homes=(
            Home("parser/_schema_refs.py", "schema_document_directory"),
            Home("parser/_schema_documents.py", "base_path_context"),
        ),
        core="`parser/_schema_refs.py:schema_document_directory`, `parser/_schema_documents.py:base_path_context`",
        callers=(
            Caller("parser/asyncapi.py"),
            Caller("parser/jsonschema.py"),
            Caller("parser/openapi.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a schema refers to one of its definitions by name: `#/<key>/<name>`, with the key `definitions` or "
            "`$defs` and the name as the reference writes it (the converters write `definitions`, the schemas of input "
            "models and the rewritten local references `$defs`); a reader that tells such a reference by its start "
            "reads the same text without a name"
        ),
        homes=(Home("_json_schema.py", "definition_ref"),),
        core="`_json_schema.py:definition_ref`",
        callers=(
            Caller("input_model.py"),
            Caller("parser/asyncapi.py"),
            Caller("parser/avro.py"),
            Caller("parser/jsonschema.py"),
            Caller("parser/protobuf.py"),
            Caller("parser/xmlschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which JSON types the types a `type` keyword lists admit: the ones it lists, and `integer` where it lists "
            "`number`; the types two lists both admit, in the order of the first (a `number` of the first gives "
            "`integer` where the second admits only integers), and those of them that no other of them admits"
        ),
        homes=(Home("_json_schema.py", "admitted_types"),),
        core="`_json_schema.py:admitted_types`",
        callers=(
            Caller("_client/pagination.py"),
            Caller("parser/_inherited_schemas.py"),
            Caller("parser/_intersection.py"),
            Caller("parser/_schema_reading.py"),
            Caller("parser/_schema_validators.py"),
        ),
        unrouted=(
            Caller(
                "_runtime/model_codecs/media.py", "", "generated packages copy it, and it never imports the generator"
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "which types a `type` list holds other than `null`, in their order: each one it lists (a type listed twice "
            "counts twice where `has_multiple_types` counts them) or, with `distinct`, one of each (the types a "
            "heterogeneous root union under `--field-constraints` counts, and the one type beside `null` whose "
            "constraints a schema takes)"
        ),
        homes=(Home("_json_schema.py", "non_null_types"),),
        core="`_json_schema.py:non_null_types`",
        callers=(
            Caller("parser/_all_of_values.py"),
            Caller("parser/_inherited_schemas.py", "copy_carries_override"),
            Caller("parser/_inherited_schemas.py", "merge_inherited_type_shape_dict"),
            Caller("parser/_intersection.py"),
            Caller("parser/_schema_object.py"),
            Caller("parser/_value_keywords.py"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._build_constrained_type_union"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._get_array_union_non_array_types"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._get_data_type"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._iter_non_object_union_types"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._should_skip_root_field_constraints_for_multiple_types"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._with_open_enum_type"),
        ),
        unrouted=(
            Caller("parser/jsonschema.py", "JsonSchemaParser._has_shared_numeric_union_constraints"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._get_type_array_data_type"),
            Caller("parser/_schema_reading.py", "_object_map_other_types"),
            Caller(
                "parser/_inherited_schemas.py",
                "get_inherited_schema_types",
                "tests of every listed type against a set that holds `null`, which read no order",
            ),
            Caller("parser/_inherited_schemas.py", "is_inherited_type_narrowing"),
            Caller("_client/pagination.py", "", "it keeps `null` where the value writes it"),
        ),
    ),
    DecisionHome(
        decision=(
            "the type of a member of a `type` list other than `null` that is not the object of its own model: where "
            "the constraints of the schema are localized into the members, the annotated alias that takes those of "
            "them that apply to the member's type (where none apply, the type it takes otherwise); otherwise the map "
            "of an object member whose map values the run types, and any other member's type and format without "
            "constraints"
        ),
        homes=(Home("parser/jsonschema.py", "JsonSchemaParser._type_list_branch"),),
        core="`parser/jsonschema.py:JsonSchemaParser._type_list_branch`",
        callers=(
            Caller("parser/jsonschema.py", "JsonSchemaParser._add_array_union_non_array_types"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._build_constrained_type_union"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._iter_non_object_union_types"),
        ),
        unrouted=(
            Caller("parser/jsonschema.py", "JsonSchemaParser._get_constrained_data_type"),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.get_data_type",
                "the members beside an object map that keep their constraints",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "which models the passes leave out as unused, by identity: the passes between the module loop and "
            "unused-model removal leave out every unused model of the run (`run_unused_models`), the render "
            "preparation of a module the unused models it added, and the nested-default-factory decision and "
            "unused-model removal the unused models whose module writes the list they leave (`unused_model_lists`, "
            "which says whether it does)"
        ),
        homes=(
            Home("parser/_passes/_shared.py", "UnusedModels"),
            Home("parser/_passes/_shared.py", "run_unused_models"),
            Home("parser/_passes/_shared.py", "unused_model_lists"),
        ),
        core="`parser/_passes/_shared.py`: `UnusedModels`, `run_unused_models`, `unused_model_lists`",
        callers=(
            Caller("parser/_passes/decide.py"),
            Caller("parser/_passes/imports.py"),
            Caller("parser/_passes/modules.py"),
            Caller("parser/_passes/defaults.py"),
            Caller("parser/_passes/type_aliases.py"),
            Caller("parser/_passes/render_prep.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how the client runtime reads received text: the bytes in the charset their raw content type names, UTF-8 "
            "when it names none or an unknown one, a byte that charset cannot decode raising `UnicodeDecodeError` for "
            "each reader to turn into its own failure"
        ),
        homes=(Home("_runtime/client/media.py", "charset_text"),),
        core="`_runtime/client/media.py:charset_text` (copied into every client package)",
        callers=(
            Caller("_runtime/client/multipart_responses.py"),
            Caller("_runtime/client/operations.py"),
            Caller("_runtime/client/raw.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how the generator fetches the text of a URL input or of a remote reference: with the HTTP options of the "
            "config or the parser that asks for it (the headers each request sends, TLS verification, the query "
            "parameters of the first request, its timeout or the default one, whether a private network host may be "
            "named, the encoding the body is read in, and its HTTP backend unless a parser's session brings its own "
            "client stack and response observer)"
        ),
        homes=(Home("http.py", "_get_configured_body"),),
        core="`http.py:_get_configured_body`",
        callers=(
            Caller("_generation.py"),
            Caller("_recommend/__init__.py"),
            Caller("parser/base.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "how an operation that replaced an entry of a process-wide mapping puts it back: the entry saved before "
            "(`mapping.get(key, ABSENT)`), or no entry when the mapping held none"
        ),
        homes=(
            Home("_process_state.py", "ABSENT"),
            Home("_process_state.py", "restore_entry"),
        ),
        core="`_process_state.py`: `ABSENT`, `restore_entry`",
        callers=(
            Caller("dynamic.py", "_execute_multi_module"),
            Caller("input_model.py"),
        ),
        unrouted=(
            Caller("dynamic.py", "_execute_single_module"),
            Caller(
                "format.py",
                "_restore_watch_package",
                (
                    "a single dynamic module under a name no module holds, and the parent package attribute a "
                    "failed formatter refresh puts back"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "whether an annotation of an input model names a class itself: no generic alias or other special form "
            "(`get_origin` gives none) and a `type`"
        ),
        homes=(Home("input_model.py", "_plain_class"),),
        core="`input_model.py:_plain_class`",
    ),
    DecisionHome(
        decision=(
            "whether an object is a Pydantic model class: a `type` that subclasses `BaseModel`, `BaseModel` itself "
            "included"
        ),
        homes=(Home("input_model.py", "_model_class"),),
        core="`input_model.py:_model_class`",
        unrouted=(Caller("dynamic.py", "", "the models of a generated module are classes already"),),
    ),
    DecisionHome(
        decision=(
            "the family of a class of an input model: an enum, a Pydantic model, a class with typed fields that is no "
            "Pydantic model (a dataclass, of the Pydantic family where it is one of Pydantic; a TypedDict; a msgspec "
            "Struct), or another"
        ),
        homes=(
            Home("input_model.py", "_get_type_family"),
            Home("input_model.py", "_typed_fields_family"),
        ),
        core="`input_model.py`: `_get_type_family`, `_typed_fields_family` (the classes with typed fields)",
    ),
    DecisionHome(
        decision=(
            "the JSON Schema a root class of an input model is written to, and the generator that writes it: a "
            "Pydantic model, a dataclass or a TypedDict, with the Python types JSON Schema cannot express added"
        ),
        homes=(Home("input_model.py", "_model_schema_with_python_types"),),
        core="`input_model.py:_model_schema_with_python_types`",
    ),
    DecisionHome(
        decision=(
            "the typed fields of a class of an input model: the fields Pydantic holds for it (the `model_fields` of a "
            "Pydantic model, asked of `_model_class`: an attribute of that name on another class is a field of its "
            "own; under `--read-input-model-dataclass-fields-by-alias` also those of a Pydantic dataclass) and the "
            "annotation of each field: of those fields for a Pydantic model, else the type hints of the class; a "
            "native field path reads the raw annotations of the class instead (its own only, `Annotated` kept, strings "
            "under `from __future__ import annotations`), as the generated code that evaluates the path does"
        ),
        homes=(
            Home("input_model.py", "_pydantic_fields"),
            Home("input_model.py", "_model_field_annotations"),
        ),
        core="`input_model.py`: `_pydantic_fields`, `_model_field_annotations`",
    ),
    DecisionHome(
        decision=(
            "how an annotation of an input model is descended: the annotation, then each argument below it "
            "(`get_args`) in written order, with the argument indexes that lead to it; the metadata of an `Annotated` "
            "is an argument like any other"
        ),
        homes=(Home("input_model.py", "_annotation_nodes"),),
        core="`input_model.py:_annotation_nodes`",
    ),
    DecisionHome(
        decision=(
            "the local path a file URI names (RFC 8089): the path of the URI, percent-decoded, a host other than "
            "`localhost` making it a UNC share, its query and fragment left out"
        ),
        homes=(Home("_paths.py", "file_uri_path"),),
        core="`_paths.py:file_uri_path`",
        callers=(
            Caller("_target_documents.py"),
            Caller("parser/_schema_documents.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the exit code of each outcome of the command line: 0 done, 1 a difference found (a check or an input "
            "diff), 2 an error, 3 interrupted"
        ),
        homes=(Home("enums.py", "_ExitCode"),),
        core="`enums.py`: `_ExitCode` (`OK`, `DIFF`, `ERROR`, `INTERRUPTED`)",
        callers=(
            Caller("_shared_types.py", "Exit", "the public enum of the exit codes takes its members from the home"),
            Caller("__main__.py", "_print_json_schema"),
            Caller("_agent_skill_cli.py"),
            Caller("_target_cli.py"),
        ),
        unrouted=(
            Caller(
                "__main__.py",
                MODULE_SCOPE,
                (
                    "the `sys.exit(0)` of the module-level fast paths (`--version`, `--help`, the prompt) run "
                    "before its import block"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the schema default the property a field is built from declares, as the field keeps it for default value "
            "overrides: its value, none declared (`_RAW_SCHEMA_DEFAULT_UNDEFINED`) or no record (a run without "
            "overrides, a field no property builds)"
        ),
        homes=(
            Home("parser/_passes/_keys.py", "raw_schema_default"),
            Home("parser/_passes/_keys.py", "declares_raw_schema_default"),
        ),
        core="`parser/_passes/_keys.py:raw_schema_default`, `declares_raw_schema_default`",
        callers=(Caller("parser/_passes/_shared.py"),),
        unrouted=(
            Caller("parser/jsonschema.py", "JsonSchemaParser.get_object_field"),
            Caller("parser/_field_copies.py", "_copy_resolved_inherited_field", "the writes of the record"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether the schema at a key splits under `--read-only-write-only-model-type request-response`, as the "
            "parser caches it: one answer for both variants, `Request` and `Response`, which split together"
        ),
        homes=(Home("parser/_rw_split.py", "_cache_request_response_split"),),
        core="`parser/_rw_split.py:_cache_request_response_split`",
        unrouted=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._register_root_model_as",
                "a root model's split records each variant after preparing it",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "which JSON types a `type` keyword lists, in order: the one a string names, or the string items of a list, "
            "and none for any other value"
        ),
        homes=(Home("_json_schema.py", "declared_types"),),
        core="`_json_schema.py:declared_types`",
        callers=(
            Caller("_recommend/_signals.py"),
            Caller("parser/_all_of_values.py"),
            Caller("parser/_inherited_schemas.py"),
            Caller("parser/_intersection.py"),
            Caller("parser/_schema_object.py"),
            Caller("parser/_schema_validators.py"),
            Caller("parser/_value_keywords.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a generation class is one of the built-ins: a model, field or type class that the model package "
            "defines (its module is under `datamodel_code_generator.model.`), not a custom one"
        ),
        homes=(Home("model/base.py", "_model_package_class"),),
        core="`model/base.py:_model_package_class`",
        callers=(Caller("parser/base.py"),),
        unrouted=(
            Caller("model/_render_plan.py", "_package_class"),
            Caller("model/pydantic_v2/version.py"),
            Caller(
                "parser/_inheritance_check.py",
                "",
                (
                    "another rule: whether a class is one of the package's at all, a built-in Pydantic v2 "
                    "model, and the backend modules the inheritance check names"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a built-in template is rendered with its compiled renderer, whose output equals the Jinja output: "
            "the class is one of the built-ins and no custom template directory is set; a custom class or a custom "
            "template directory renders it with Jinja, and so does a model rendered with positional arguments"
        ),
        homes=(Home("model/base.py", "_builtin_renderer"),),
        core="`model/base.py:_builtin_renderer`",
        callers=(Caller("model/pydantic_v2/base_model.py"),),
    ),
    DecisionHome(
        decision=(
            "the type a Python type expression spells: the expression bound for the target "
            "(`parser/_type_overrides.py:bind_python_type`: its names and the imports they take), written as the bound "
            "expression rendered, with the bound type as its `python_type`"
        ),
        homes=(Home("parser/_type_overrides.py", "python_type_data_type"),),
        core="`parser/_type_overrides.py:python_type_data_type`",
        callers=(Caller("parser/jsonschema.py"),),
        unrouted=(
            Caller(
                "parser/_passes/_import_aliases.py",
                "_alias_data_type_structured_imports",
                "another rule: the import aliases a bound type takes later, rewritten through the store",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the arguments a code formatter of generated modules takes from the model settings: the target Python "
            "version, string wrapping, quotes (`skip_string_normalization` unless `--use-double-quotes`), the custom "
            "formatters and their arguments, the encoding, the formatters, the built-in line length, and whether "
            "imports used only for type checking move into `TYPE_CHECKING` blocks (unset, the model class and whether "
            "the output has several modules decide)"
        ),
        homes=(Home("format.py", "_model_formatter_arguments"),),
        core="`format.py:_model_formatter_arguments`",
        callers=(
            Caller("_api_generation.py"),
            Caller("_generation.py"),
            Caller("parser/base.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a name can name the shared schema validator base class (`--schema-validator-base-class-name`): a "
            "name the target Python binds (row `target` of `is_python_name`), or none given; the message when it cannot"
        ),
        homes=(Home("base_config.py", "_schema_validator_base_class_name_error"),),
        core="`base_config.py:_schema_validator_base_class_name_error`",
        callers=(
            Caller("_cli_config.py"),
            Caller("config.py"),
            Caller("parser/base.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a reference or an input names a URL, not a path: it starts with `https://`, `http://` or "
            "`file://`, the schemes the generator fetches"
        ),
        homes=(Home("_url_redaction.py", "is_url"),),
        core="`_url_redaction.py:is_url` (also `reference.is_url`)",
        callers=(
            Caller("__main__.py"),
            Caller("_cli_config.py"),
            Caller("parser/_schema_documents.py"),
            Caller("parser/_schema_object.py"),
            Caller("parser/_schema_refs.py"),
            Caller("parser/_union_tags.py"),
            Caller("parser/jsonschema.py"),
            Caller("reference.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the field whose default an override of an inherited field takes where its class defers the inherited "
            "default: the inherited field where `--allof-merge-mode` inherits `default` "
            "(`parser/_intersection.py:inherits_keyword`) and the override declares no default, else the override"
        ),
        homes=(Home("parser/_passes/_shared.py", "inherited_default_source"),),
        core="`parser/_passes/_shared.py:inherited_default_source`",
        callers=(
            Caller("parser/_rw_split.py"),
            Caller("parser/jsonschema.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the schema version a document is read by and its features (whether the keywords beside a `$ref` apply, "
            "`ref_sibling_keywords`: every draft but draft 4, 6 and 7, OpenAPI 3.1 and later, AsyncAPI 3, and `auto`): "
            "the configured version unless `auto`, else the one the document declares (`$schema`, `openapi`, "
            "`asyncapi`), else that of the document that loads it, else the document's own content; a JSON Schema "
            "document a specification loads keeps the specification's own fields"
        ),
        homes=(
            Home("parser/schema_version.py", "document_dialect"),
            Home("parser/schema_version.py", "DocumentDialect"),
            Home("parser/schema_version.py", "_DRAFT_FLAG_CHANGES"),
            Home("parser/schema_version.py", "configured_version"),
        ),
        core=(
            "`parser/schema_version.py:document_dialect` (`DocumentDialect`, the draft flags of `_DRAFT_FLAG_CHANGES`; "
            "`configured_version`, the configured version unless `auto`, which the Protocol Buffers and XML Schema "
            "parsers read too)"
        ),
        callers=(
            Caller("_recommend/_signals.py"),
            Caller("parser/_schema_documents.py"),
            Caller("parser/jsonschema.py"),
            Caller("parser/protobuf.py"),
            Caller("parser/xmlschema.py"),
        ),
    ),
    DecisionHome(
        decision="which fields of an AsyncAPI 2 channel hold an operation, in order: `publish`, then `subscribe`",
        homes=(Home("_document_reader.py", "CHANNEL_OPERATIONS"),),
        core="`_document_reader.py:CHANNEL_OPERATIONS`",
        callers=(
            Caller("_asyncapi_connections.py"),
            Caller("_recommend/_signals.py"),
            Caller("parser/asyncapi.py"),
        ),
    ),
    DecisionHome(
        decision=(
            'what a read of nested schemas ends in when it exceeds the Python recursion limit: the error "Schema '
            'nesting is too deep to generate", for a document whose schemas nest too deep and for one that holds a '
            "schema in itself through a YAML alias"
        ),
        homes=(Home("_document_reader.py", "nesting_limit"),),
        core="`_document_reader.py:nesting_limit`",
        callers=(
            Caller("_recommend/__init__.py"),
            Caller("parser/_passes/settle.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "which schema a media type object holds, and whether it is its `itemSchema`: the `schema`, else the "
            "`itemSchema` of OpenAPI 3.2; a key set to null holds nothing, so `schema: null` reads the `itemSchema` as "
            "an absent `schema` does"
        ),
        homes=(Home("_openapi_objects.py", "media_schema"),),
        core="`_openapi_objects.py:media_schema`",
        callers=(Caller("_recommend/_signals.py"), Caller("parser/openapi.py"), Caller("parser/openapi_scope.py")),
    ),
    DecisionHome(
        decision=(
            "whether an AsyncAPI value is a Multi Format Schema Object, the wrapper of a schema in its `schema`: a "
            "mapping with a `schemaFormat`, or one whose keys other than `x-` extensions and keys that are no string "
            "are `schema` alone; an OpenAPI or JSON Schema document has no such wrapper, so a `schema` key there is an "
            "unknown keyword"
        ),
        homes=(Home("_document_reader.py", "_is_multi_format_schema_object"),),
        core="`_document_reader.py:_is_multi_format_schema_object`",
    ),
    DecisionHome(
        decision=(
            "the schema an AsyncAPI Multi Format Schema Object holds and the `schemaFormat` it is read in: its "
            "`schema`, in its own `schemaFormat`, else in the one it inherits (a message's, for its payload), so an "
            "empty or null `schemaFormat` inherits too"
        ),
        homes=(Home("_document_reader.py", "held_schema"),),
        core="`_document_reader.py:held_schema`",
        callers=(
            Caller("_asyncapi_connections.py"),
            Caller("_recommend/_signals.py"),
            Caller("parser/_schema_documents.py"),
            Caller("parser/asyncapi.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the order an AsyncAPI operation or message and its traits apply in, the strongest last: the traits in "
            "their order, then the object, whose own fields win; under AsyncAPI 2, which merges each trait into the "
            "object by JSON Merge Patch, the object first, so each trait's fields win (row `legacy-own-headers-win-v2` "
            "keeps the message's own headers winning in the models under both versions)"
        ),
        homes=(Home("_document_reader.py", "trait_layers"),),
        core="`_document_reader.py:trait_layers`",
        callers=(
            Caller("_asyncapi_connections.py"),
            Caller("parser/asyncapi.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the media type an AsyncAPI `schemaFormat` or `contentType` names: its text before any `;` parameter, "
            "stripped and lowercased, so `application/vnd.apache.avro+json;version=1.9.0` names "
            "`application/vnd.apache.avro+json`"
        ),
        homes=(Home("_document_reader.py", "schema_format_media_type"),),
        core="`_document_reader.py:schema_format_media_type`",
        callers=(
            Caller("_asyncapi_connections.py"),
            Caller("parser/asyncapi.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the kind of schema an AsyncAPI `schemaFormat` names: the kind `SCHEMA_FORMAT_KIND_BY_MEDIA_TYPE` gives "
            "its media type (`asyncapi`, `jsonschema`, `openapi`, `avro`, `protobuf` or `xmlschema`), `asyncapi` where "
            "none is given, and none for a media type the table does not list"
        ),
        homes=(Home("parser/asyncapi.py", "schema_format_kind"),),
        core="`parser/asyncapi.py:schema_format_kind`",
        callers=(
            Caller("_asyncapi_connections.py"),
            Caller("_recommend/_signals.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the array schema OpenAPI 3.2 `itemSchema` stands for: an array whose items are the item schema, for the "
            "media type object a document is read from as a validated object and as a raw one"
        ),
        homes=(Home("_openapi_objects.py", "item_schema_array"),),
        core="`_openapi_objects.py:item_schema_array`",
        callers=(Caller("_recommend/_signals.py"), Caller("parser/openapi.py")),
        unrouted=(
            Caller("parser/openapi_scope.py"),
            Caller("_target_binding.py", "", "they project the stream array over a generated item declaration"),
        ),
    ),
    DecisionHome(
        decision=(
            "the data type a media type object's schema parses into: the schema `_get_media_schema` reads (its "
            "`schema`, or the array `itemSchema` stands for), parsed at the path of the media type, the special path "
            "of `itemSchema` for that array, with the location of a boolean schema; none for a media type with no "
            "schema"
        ),
        homes=(Home("parser/openapi.py", "OpenAPIParser._parse_media_schema"),),
        core="`parser/openapi.py:OpenAPIParser._parse_media_schema`",
        callers=(Caller("parser/openapi.py"),),
    ),
    DecisionHome(
        decision=(
            "how the walk reads a declared schema: as the value it declares (`value`) or as the array of the items of "
            "a stream (`item_stream_array`, the `itemSchema` of a media type)"
        ),
        homes=(Home("_site_facts.py", "Projection"),),
        core="`_site_facts.py:Projection`",
        callers=(
            Caller("_target_binding.py"),
            Caller("_target_contract.py"),
            Caller("parser/openapi_scope.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "where the walk finds a declared schema: among the schemas of a document (`schema`), in a parameter "
            "(`parameter`), in a request or a response body (`request_body`, `response_body`), in a response header "
            "(`response_header`) or in a header of the encoding of a request or a response body "
            "(`request_encoding_header`, `response_encoding_header`)"
        ),
        homes=(Home("_site_facts.py", "TypeUseRole"),),
        core="`_site_facts.py:TypeUseRole`",
        callers=(
            Caller("_target_binding.py"),
            Caller("_target_contract.py"),
            Caller("parser/openapi_scope.py"),
        ),
        unrouted=(Caller("_json_schema.py", "SchemaRole", "another rule: what a subschema keyword does"),),
    ),
    DecisionHome(
        decision=(
            "the reference a discriminator mapping value names: a value with a `/` or a `#` is a reference or a path "
            "and stays as it is, any other value is a schema name of `#/components/schemas/` (a bare file name is a "
            "schema name too)"
        ),
        homes=(Home("_document_reader.py", "discriminator_mapping_ref"),),
        core="`_document_reader.py:discriminator_mapping_ref`",
        callers=(
            Caller("_fastapi/source_document.py"),
            Caller("parser/openapi.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "the directory the documents that a JSON option value names resolve against: the directory of the JSON "
            "file it names (a relative file joined to the given directory, the directory of a link kept as given), "
            "else the directory its settings come from (the working directory for options, the pyproject.toml "
            "directory for its keys)"
        ),
        homes=(Home("json_config.py", "document_base"),),
        core="`json_config.py:document_base`",
        callers=(
            Caller("_project_config.py"),
            Caller("_target_cli.py"),
        ),
    ),
    DecisionHome(
        decision=(
            "what both JSON reports of a target record of it: its package, the runtime dependencies of the generated "
            "project and the settings the run implied"
        ),
        homes=(Home("_target_cli.py", "_payload_fields"),),
        core="`_target_cli.py:_payload_fields`",
    ),
    DecisionHome(
        decision=(
            "which `generate()` field takes the value of a command-line option whose field it names differently: "
            "`use_default` is `apply_default_values_for_required_fields`, `force_optional` is "
            "`force_optional_for_required_fields` and `default_values` is `default_value_overrides`"
        ),
        homes=(Home("_option_names.py", "GENERATE_FIELD_NAMES"),),
        core="`_option_names.py:GENERATE_FIELD_NAMES`",
        callers=(
            Caller("__main__.py"),
            Caller("_project_config.py"),
        ),
    ),
    DecisionHome(
        decision="whether a `--url` input allows the remote references it names: an unset `--allow-remote-refs` is on",
        homes=(Home("__main__.py", "_imply_remote_refs"),),
        core="`__main__.py:_imply_remote_refs`",
    ),
    DecisionHome(
        decision=(
            "the words of a recommendation that its JSON report spells as the recommender does: the mode (`quick` or "
            "`full`), where the input was read from (`file`, `url`, `stdin`, `directory` or `input-model`), a config "
            "value as pyproject.toml spells it (a bool, a string or a list of strings) and why a configured value "
            "stays although a rule suggests another (`explicit`, `preset` or `newer-preset`)"
        ),
        homes=(
            Home("_recommend_vocabulary.py", "RecommendMode"),
            Home("_recommend_vocabulary.py", "InputSource"),
            Home("_recommend_vocabulary.py", "OptionValue"),
            Home("_recommend_vocabulary.py", "DisagreementKind"),
        ),
        core="`_recommend_vocabulary.py`: `RecommendMode`, `InputSource`, `OptionValue`, `DisagreementKind`",
        callers=(
            Caller("_recommend/"),
            Caller("_recommend/__init__.py"),
            Caller("_recommend/_rules.py"),
            Caller("_recommend/_trial.py"),
            Caller("_structured_output.py"),
        ),
        unrouted=(
            Caller(
                "_option_table.py", "_recommend_mode", "the modes the argument parser accepts, which it keeps a copy of"
            ),
        ),
    ),
)

BUILDER_HOMES: Final[tuple[BuilderHome, ...]] = (
    BuilderHome(
        output="the parse of a definition, a root, a reserved target, an AsyncAPI payload or the `api` scope",
        prose=(
            "`_DEFINITION_TABLE` in `_parse_schema_obj` (definitions, roots, reserved targets, AsyncAPI payloads and "
            "the `api` scope)"
        ),
        builder=Home("parser/jsonschema.py", "JsonSchemaParser._parse_schema_obj"),
        table=Home("parser/jsonschema.py", "JsonSchemaParser._DEFINITION_TABLE"),
    ),
    BuilderHome(
        output="the parse of a field, an item or a map value",
        prose="`_FIELD_TABLE` in `parse_item` (fields, items and map values)",
        builder=Home("parser/jsonschema.py", "JsonSchemaParser.parse_item"),
        table=Home("parser/jsonschema.py", "JsonSchemaParser._FIELD_TABLE"),
    ),
    BuilderHome(
        output="the parse of a body, a response or a parameter of the legacy OpenAPI scopes",
        prose=(
            "`_OPENAPI_OPERATION_TABLE` in `OpenAPIParser.parse_schema` (the bodies, responses and parameters of the "
            "legacy scopes)"
        ),
        builder=Home("parser/openapi.py", "OpenAPIParser.parse_schema"),
        table=Home("parser/openapi.py", "OpenAPIParser._OPENAPI_OPERATION_TABLE"),
    ),
    BuilderHome(
        output="the parse of an object-kind schema",
        prose=(
            "the rows of an object-kind schema (`_OBJECT_KIND_ROWS`) are shared by the definition table and the "
            "object-kind table that `_parse_object_kind_schema` chooses from"
        ),
        builder=Home("parser/jsonschema.py", "JsonSchemaParser._parse_object_kind_schema"),
        table=Home("parser/jsonschema.py", "JsonSchemaParser._OBJECT_KIND_TABLE"),
    ),
    BuilderHome(
        output="the dict of an object map",
        prose="is built by one builder at every position (`_parse_object_map`)",
        builder=Home("parser/jsonschema.py", "JsonSchemaParser._parse_object_map"),
        marks=(
            Mark(callee="datamodel_code_generator.types.DataType", keyword="is_dict", value=True),
            Mark(
                callee="datamodel_code_generator.parser.jsonschema.JsonSchemaParser._container_flags",
                keyword="slot",
                value="dict",
            ),
        ),
        parts=(
            Home("parser/_object_maps.py", "parse_additional_properties_map"),
            Home("parser/_object_maps.py", "parse_pattern_map"),
            Home("parser/_object_maps.py", "pattern_map_type"),
            Home("parser/jsonschema.py", "JsonSchemaParser.parse_property_names"),
            Home("parser/_object_maps.py", "parse_property_names"),
        ),
        within="parser/",
    ),
    BuilderHome(
        output="the reference that names a model",
        prose="Names come from `ModelResolver.add`.",
        builder=Home("reference.py", "ModelResolver.add"),
        marks=(Mark(callee="datamodel_code_generator.reference.Reference"),),
        parts=(Home("reference.py", "ModelResolver._register_reference"),),
    ),
)
"""The builder homes of the L1 prose, checked by ``tests/test_decision_homes.py`` and heki's contracts."""

PLACEMENTS: Final[tuple[Placement, ...]] = (
    Placement(
        reads="raw keywords of one schema object (`const`, `enum`, `nullable`, `uniqueItems`, extension keys)",
        facts=frozenset(),
        place="L1 at that object, or record them on the field for a later pass",
    ),
    Placement(
        reads="names settled by `--model-name-map` or yielding names",
        facts=frozenset({RenderFact.CLASS_NAMES}),
        place="after L2 `settle_yielding_names`",
        after=("settle_yielding_names",),
    ),
    Placement(
        reads="the names of the models once every model has claimed one (the naming plan)",
        facts=frozenset({RenderFact.CLASS_NAMES, RenderFact.PLANS}),
        place="after L2 `name_models`",
        after=("name_models",),
    ),
    Placement(
        reads="field set, required or nullable of a model in the same module, without discriminator tags",
        facts=frozenset({Fact.FIELD_SET, Fact.REQUIRED, Fact.NULLABLE}),
        place="after that module's `set_one_literal_on_default`",
        after=("set_one_literal_on_default",),
    ),
    Placement(
        reads="a fact of a model in another module that the module loop can still change",
        facts=frozenset(),
        place="L6, after the module loop (facts that settle earlier, such as mapped names, follow their own row)",
    ),
    Placement(
        reads="discriminator tags or msgspec ClassVars",
        facts=frozenset({Fact.DISCRIMINATOR_TAGS}),
        place="L6, after `tag_fields_of_tagged_bases`",
        after=("tag_fields_of_tagged_bases",),
    ),
    Placement(
        reads="type overrides",
        facts=frozenset({Fact.TYPE_OVERRIDES, Fact.FIELD_TYPES, Fact.BASES}),
        place=(
            "field types of a model in the same module: after that module's `apply_field_type_overrides`; of a model "
            "in another module: after the module loop; base classes: after the model's "
            "`apply_base_class_type_overrides`"
        ),
        after=("apply_field_type_overrides", "apply_base_class_type_overrides"),
    ),
    Placement(
        reads="bases including the generic base class",
        facts=frozenset({Fact.BASES}),
        place="L6, after `apply_generic_base_class`",
        after=("apply_generic_base_class",),
    ),
    Placement(
        reads="class names",
        facts=frozenset({RenderFact.CLASS_NAMES}),
        place="L6, after `change_imported_model_name`",
        after=("change_imported_model_name",),
    ),
    Placement(
        reads="where a model comes from in its document",
        facts=frozenset(),
        place="after L1, through `location_of(model.reference)`, never from `Reference.path` or a parse path",
    ),
    Placement(
        reads="imports or names written in annotations",
        facts=frozenset({RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES, RenderFact.CLASS_NAMES}),
        place="end of `_finalize_modules`, or at render",
    ),
    Placement(
        reads="the target Python or Pydantic version a generated construct needs",
        facts=frozenset(),
        place=(
            "any pass: read its row in `_requirements.py` (`python_target_meets`, `pydantic_target_meets`, or "
            "`model_target_meets` for the target recorded on a Pydantic model); a new construct gets a row instead "
            "of a version comparison"
        ),
    ),
)
"""The rows of the placement table of the Placement Guide, in its order."""
