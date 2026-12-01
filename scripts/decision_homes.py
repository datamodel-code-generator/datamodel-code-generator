"""The decisions that have one home: the pure core each decision lives in, and the adapters that hand it its facts.

One ``DecisionHome`` per row of the table under "One home per decision" in ``docs/architecture.md``, in its order;
``scripts/build_architecture_docs.py`` writes that table from ``DECISION_HOMES``. The decision and core cells stay the
Markdown the page shows; ``homes`` is what checks read: every definition of the pure core that the core cell names,
where it is defined (never where it is imported). The adapters cell is written from ``callers``, the places besides the
home modules that may read a home (a def or class, a module, a directory or a layer of
``scripts/_package_layers.py``), and ``unrouted``, the places that decide again without the home, which never may.
``tests/test_decision_homes.py`` fails for a home or place that ``src/`` does not define, for one its cell does not
name, and for a module, directory or layer that holds a read of a home ``scripts/heki_baseline.toml`` records; heki's
contracts (``scripts/build_heki_contracts.py``) report a reader of a home outside its callers that the baseline does
not record.

One ``BuilderHome`` per builder home that the L1 prose of the page states (the parse method a dispatch table
chooses at each position, the one builder of object maps, the resolver that names models): the builder, the passage of
the page that states it, and the mark of what it builds. The prose stays as written; ``tests/test_decision_homes.py``
checks the records and heki's contracts (``scripts/build_heki_contracts.py``) report the code that bypasses them.

One ``Placement`` per row of the table of the Placement Guide that says where a decision reading some facts goes, in
its order; ``scripts/build_architecture_docs.py`` writes that table from ``PLACEMENTS``. The two cells stay the Markdown
the page shows; ``facts`` (members of ``Fact`` and ``RenderFact`` of ``scripts/fact_tables.py``) and ``after`` (passes
of ``scripts/pass_decls.py``) are what ``tests/test_decision_homes.py`` checks: every pass a place names is declared,
writes a fact its row reads and is named by the place cell, which names no other pass.
"""

from __future__ import annotations

from typing import Final, NamedTuple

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
]

LAYER = "layer:"
"""The prefix of a caller path that names a layer of ``scripts/_package_layers.py`` (``layer:target``)."""
PATH = "{path}"
"""What a note writes where its place's path goes."""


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
    """The qualified name the module defines (``Class.method``), or ``""`` for the whole module, directory or layer."""
    note: str = ""
    """The Markdown of the adapters cell from where it names the place up to where it names the next one, with
    ``PATH`` for the place's path; ``""``: the cell lists the place after the others (`DecisionHome.adapters`)."""


def _listing(places: tuple[Caller, ...]) -> str:
    """Return places as the cell lists them: a def by its module and name, a module, a directory or a layer."""
    parts: list[str] = []
    for place in places:
        if place.path.startswith(LAYER):
            parts.append(f"the `{place.path.removeprefix(LAYER)}` layer")
        elif place.name and parts and parts[-1].startswith(f"`{place.path}`: "):
            parts[-1] += f", `{place.name}`"
        elif place.name:
            parts.append(f"`{place.path}`: `{place.name}`")
        else:
            parts.append(f"`{place.path}`")
    return "; ".join(parts)


class DecisionHome(NamedTuple):
    """One decision: what it decides, its home, the Markdown of its first two cells, and the places that read it."""

    decision: str
    """What the decision decides: the Markdown of its first cell, which no other record repeats."""
    homes: tuple[Home, ...]
    """Every definition of the pure core that ``core`` names, in its order."""
    core: str
    """The Markdown of the pure core cell."""
    callers: tuple[Caller, ...]
    """The places besides the home modules that read the facts and call the core, in the order of the cell: heki's
    contracts (``scripts/build_heki_contracts.py``) report a read of a home anywhere else."""
    unrouted: tuple[Caller, ...] = ()
    """The places that decide again without the home, after ``callers`` in the cell; none of them may read a home."""

    @property
    def adapters(self) -> str:
        """The Markdown of the adapters cell: the notes of the places, the places without one listed after."""
        cell = "".join(place.note.replace(PATH, place.path) for place in self.callers if place.note)
        if listed := _listing(tuple(place for place in self.callers if not place.note)):
            cell = f"{cell}; other callers: {listed}" if cell else listed
        cell += "".join(place.note.replace(PATH, place.path) for place in self.unrouted if place.note)
        if listed := _listing(tuple(place for place in self.unrouted if not place.note)):
            cell = f"{cell}; not routed: {listed}" if cell else f"not routed: {listed}"
        return cell or "-"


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
    """The passes of ``scripts/pass_decls.py`` that ``place`` puts the decision after; empty where the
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
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._legacy_intersection",
                (
                    "`{path}`: `JsonSchemaParser._legacy_intersection` (the kept rows, read by every site the "
                    "options change; `legacy-all-of-null-as-written` through "
                    "`NullMode.type_excludes_member_null`; `legacy-enum-outside-type-kept` as "
                    "`removes_enum_outside_type` of every site's intersection, which "
                ),
            ),
            Caller(
                "parser/_schema_reading.py",
                "_intersect_dumps",
                "`{path}:_intersect_dumps` hands the core as the value check ",
            ),
            Caller("parser/_schema_reading.py", "_json_value_admitted", "`_json_value_admitted`, also read by "),
            Caller("parser/_schema_validators.py", note="`{path}`), "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._combined_branch_row",
                "`JsonSchemaParser._combined_branch_row` (each inline branch ",
            ),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._combined_schema_members", "`_combined_schema_members` gives "
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.parse_combined_schema",
                "`parse_combined_schema` and the request/response walk, over `all_of_member_row` without bounds), ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._value_ref_branch_with_site",
                (
                    "`JsonSchemaParser._value_ref_branch_with_site` (a `$ref` branch that names no object, "
                    "merged with the value keywords beside its union as with siblings, then an inline branch, "
                    "unless `legacy-ref-branch-without-site-parts`) and "
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_ref_branch_model",
                (
                    "`JsonSchemaParser._parse_ref_branch_model` (the class of a `$ref` branch: with the allOf "
                    "members beside its union, "
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.parse_all_of",
                (
                    "`parse_all_of` of both, unless that row; a `$ref` branch a discriminator expanded is one "
                    "such class per subtype, read from the `$ref` the expansion records on each member, "
                ),
            ),
            Caller("parser/jsonschema.py", "_expanded_variants", "`_expanded_variants` over "),
            Caller("types.py", "_with_subtype_ref", "`{path}:_with_subtype_ref`), "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_all_of_union_parts",
                "`JsonSchemaParser._parse_all_of_union_parts` and ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._all_of_union_combinations",
                (
                    "`_all_of_union_combinations` (the union parts of an allOf, a part at `union_part-<p>` "
                    "below the site, and a union model per combination of one branch of each over "
                    "`branch_combinations` by model, unless `legacy-union-parts-joined`); "
                ),
            ),
            Caller(
                "parser/_schema_refs.py",
                "intersect_ref_siblings_schema",
                (
                    "`{path}`: `intersect_ref_siblings_schema` (the merged schema of the intersection, its "
                    "unsatisfiable `enum` or "
                ),
            ),
            Caller("parser/_passes/_shared.py", "_FieldTagFacts.const", "`const` marked as reported, for "),
            Caller(
                "parser/_schema_refs.py",
                "merge_ref_with_schema",
                (
                    "`merge_ref_with_schema`, which adds the item bounds of a `contains` beside the `$ref` "
                    "through `holder` and keeps the reference it ends at through `target_ref`, and "
                ),
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "resolve_inherited_parent_property",
                "`{path}:resolve_inherited_parent_property`) over ",
            ),
            Caller("parser/_schema_refs.py", "intersect_ref_siblings", "`intersect_ref_siblings`; "),
            Caller(
                "parser/_rw_split.py",
                "overlay_inherited_field",
                "`{path}`: the inherited field overlay `overlay_inherited_field`; ",
            ),
            Caller(
                "parser/_passes/_shared.py",
                "inherited_default_source",
                "`{path}`: the field whose default an override takes, `inherited_default_source`; ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "merge_properties_with_parent_constraints",
                "`{path}`: `merge_properties_with_parent_constraints` and its one entry per property ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "inherited_override_schema",
                "`inherited_override_schema` (the type shape of `--allof-merge-mode none`: ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "merge_inherited_type_shape_dict",
                "`merge_inherited_type_shape_dict`, the length of a closed tuple through ",
            ),
            Caller("parser/_inherited_schemas.py", "get_inherited_type_shape", "`get_inherited_type_shape`), "),
            Caller(
                "parser/_inherited_schemas.py",
                "override_row",
                (
                    "`override_row` (the presentation row under the parse's merge mode, maps name by name "
                    "unless `legacy-schema-maps-merged-as-schemas`, also for the allOf of maps in "
                ),
            ),
            Caller("parser/_all_of_values.py", note="`{path}`), "),
            Caller(
                "parser/_inherited_schemas.py",
                "get_deferred_inherited_property_names",
                "`get_deferred_inherited_property_names` with ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "copy_carries_override",
                "`copy_carries_override` (which partial overrides stay a copy of the inherited field), and ",
            ),
            Caller("parser/_inherited_schemas.py", "all_of_members", "`all_of_members` with "),
            Caller(
                "parser/_inherited_schemas.py", "alias_target", "`alias_target`, the one reader of allOf members for "
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_all_of", "`JsonSchemaParser.parse_all_of` ("),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_all_of_item",
                "`_parse_all_of_item` and the declared property names), ",
            ),
            Caller("parser/_inherited_schemas.py", "iter_allof_refs", "`iter_allof_refs` and "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._typed_model_children",
                (
                    "`JsonSchemaParser._typed_model_children` (a `$ref` member's siblings as a part where the "
                    "dialect reads them, unless `legacy-all-of-ref-siblings-ignored`, and the target an alias "
                    "names, unless `legacy-all-of-alias-member-base`, and a `$ref` member naming an allOf "
                    "that holds a union read in its place, marked with the locations read through, unless "
                    "`legacy-ref-member-union-dropped`: "
                ),
            ),
            Caller("parser/_inherited_schemas.py", "_read_through_members", "`_read_through_members` over "),
            Caller(
                "parser/_all_of_values.py",
                "holds_union_member",
                (
                    "`{path}:holds_union_member`, and a property such a member and another member both "
                    "declare is one field, the intersection of the declarations over `all_of_member_row`: "
                ),
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "property_conjunctions",
                "`property_conjunctions`, written where first declared by ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "with_conjoined_properties",
                (
                    "`with_conjoined_properties`, which also gives each declaration of a property that "
                    "members within one location declare the bounds, `multipleOf` and `pattern` of all of "
                    "them, in every dialect and without the options: "
                ),
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "checked_declarations",
                (
                    "`checked_declarations`; the class of a union member of an allOf declares a property its "
                    "bases declare with the check keywords of all: "
                ),
            ),
            Caller("parser/_inherited_schemas.py", "union_model_properties", "`union_model_properties` over "),
            Caller(
                "parser/_inherited_schemas.py",
                "model_declarations",
                "`model_declarations`); the allOf merges read its helpers (",
            ),
            Caller(
                "parser/_lightweight_types.py",
                "_intersect_constraint",
                (
                    "`{path}:_intersect_constraint`, `intersect_enum_values`) and its rows "
                    "`concatenating_row` and `all_of_member_row`; "
                ),
            ),
            Caller(
                "parser/_all_of_values.py",
                "all_of_value_union_site",
                "`{path}:all_of_value_union_site` (the allOf of value unions of ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.parse_all_of",
                (
                    "`JsonSchemaParser.parse_all_of`, before it parses a member, and of a field under "
                    "`--distribute-allof-over-unions`) and "
                ),
            ),
            Caller(
                "parser/_all_of_values.py",
                "all_of_value_variants",
                (
                    "`all_of_value_variants` (the value branches beside object branches there), unless "
                    "`legacy-value-union-members-unread`"
                ),
            ),
            Caller("layer:parser"),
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
            Caller(
                "parser/_intersection.py",
                "inherited_override_row",
                "`{path}:inherited_override_row` (row `inherited-typed-without-null` from a dump); ",
            ),
            Caller("parser/jsonschema.py", "_null_sources", "`{path}:_null_sources` and "),
            Caller("parser/_schema_object.py", "_read_type", "`{path}`: `_read_type` and "),
            Caller("parser/_schema_object.py", "_type_null_sources", "`_type_null_sources` (the facts), "),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._null_mode", "`JsonSchemaParser._null_mode` (overridden by "
            ),
            Caller("parser/openapi.py", "OpenAPIParser._null_mode", "`{path}:OpenAPIParser._null_mode`) and "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._null_facts", "`JsonSchemaParser._null_facts`; sites "),
            Caller("parser/_schema_object.py", "JsonSchemaObject.type_has_null", "`JsonSchemaObject.type_has_null`, "),
            Caller("parser/jsonschema.py", "_excluded_null_members", "`_excluded_null_members` (for "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.parse_combined_schema",
                "`JsonSchemaParser.parse_combined_schema`), `_enum_entries_skip_null`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser", "`JsonSchemaParser`: "),
            Caller("parser/jsonschema.py", "JsonSchemaParser.get_object_field", "`get_object_field`, "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._get_data_type", "`_get_data_type`, "),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._get_python_type_override", "`_get_python_type_override`, "
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._object_nullable", "`_object_nullable`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._create_registered_root_model",
                "`_create_registered_root_model`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser.get_ref_data_type", "`get_ref_data_type` and "),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._cache_ref_data_type_facts", "`_cache_ref_data_type_facts`, "
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_ref_nullable_only_item",
                "`_parse_ref_nullable_only_item`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._build_constrained_type_union",
                "`_build_constrained_type_union`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_array_fields", "`parse_array_fields`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_root_type_with_context",
                "`_parse_root_type_with_context`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_multiple_types_with_properties",
                "`_parse_multiple_types_with_properties`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_enum", "`parse_enum`, "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._literal_values_type", "`_literal_values_type`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._add_nullable_combined_schema_branches",
                "`_add_nullable_combined_schema_branches`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._enforced_value_keywords", "`_enforced_value_keywords`, "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._reads_enum_as_const", "`_reads_enum_as_const`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._all_of_part_admits_null",
                "`_all_of_part_admits_null` (site `all-of-union`, read by ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.parse_all_of",
                (
                    "`parse_all_of` for the union of an allOf member's variants unless "
                    "`legacy-all-of-union-null-dropped`); "
                ),
            ),
            Caller(
                "parser/_schema_documents.py",
                "document_as_written",
                "`{path}:document_as_written`, the document rewrite; ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "merge_inherited_type_shape_dict",
                "`{path}`: `merge_inherited_type_shape_dict`, ",
            ),
            Caller(
                "parser/_inherited_schemas.py", "mark_partial_inherited_fields", "`mark_partial_inherited_fields`, "
            ),
            Caller("parser/_inherited_schemas.py", "get_inherited_schema_types", "`get_inherited_schema_types`; "),
            Caller(
                "parser/_value_keywords.py",
                "resolve_array_field_required_nullable",
                "`{path}`: `resolve_array_field_required_nullable`, ",
            ),
            Caller(
                "parser/_value_keywords.py", "extract_const_enum_from_combined", "`extract_const_enum_from_combined`; "
            ),
            Caller("parser/_all_of_values.py", "merge_all_of_root_schema", "`{path}`: `merge_all_of_root_schema`, "),
            Caller("parser/_all_of_values.py", "all_of_root_value_schema", "`all_of_root_value_schema`; "),
            Caller("parser/_object_maps.py", "object_map_admits_null", "`{path}`: `object_map_admits_null`, "),
            Caller(
                "parser/_object_maps.py",
                "with_item_null",
                "`with_item_null` (site `item`, read where an array item, a tuple item or a map value is typed); ",
            ),
            Caller("parser/graphql.py", "GraphQLParser.parse_field", "`{path}:GraphQLParser.parse_field` ("),
            Caller("parser/graphql.py", "GraphQLParser._null_mode", "`GraphQLParser._null_mode`); the converters "),
            Caller("parser/avro.py", note="`{path}` (`NULL_SCHEMA`), "),
            Caller("parser/protobuf.py", note="`{path}` (`WELL_KNOWN_SCHEMAS`) and "),
            Caller(
                "parser/xmlschema.py",
                "_XMLSchemaConverter._apply_common_element_metadata",
                "`{path}:_XMLSchemaConverter._apply_common_element_metadata` (`nillable`)",
            ),
            Caller("parser/_schema_reading.py", "_enum_entries_skip_null"),
            Caller("parser/jsonschema.py", "_type_excludes_member_null"),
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
            Caller("types.py", "DataType.admits_none", "`{path}:DataType.admits_none`, "),
            Caller(
                "types.py",
                "DataType.items_admit_none",
                "`items_admit_none` (the None of a container's item union, inside it), ",
            ),
            Caller("types.py", "DataType.names_nullable_model", "`names_nullable_model`, "),
            Caller("types.py", "DataType.adds_reference_null", "`adds_reference_null`, "),
            Caller(
                "types.py",
                "DataType._rendered_null_source",
                "`_rendered_null_source` (the type's own facts into `rendered_nullability`) and ",
            ),
            Caller("types.py", "_hint_null", "`_hint_null` (the same with the members answering by their hints); "),
            Caller(
                "model/_field_imports.py",
                "field_none_source",
                "`{path}:field_none_source` (the field's facts into `field_renders_none`, for ",
            ),
            Caller(
                "model/base.py",
                "DataModelFieldBase._field_null_source",
                "`{path}:DataModelFieldBase._field_null_source` and ",
            ),
            Caller("model/_field_imports.py", "field_admits_none", "`field_admits_none`); writes: "),
            Caller(
                "types.py",
                "DataType._materialize_render_state",
                "`{path}:DataType._materialize_render_state` (see L7) and the record, through ",
            ),
            Caller(
                "types.py",
                "DataType._update_type_null",
                (
                    "`DataType._update_type_null`, from the store operations `redirect_reference_users`, "
                    "`redirect_model_reference_users`, `mark_target_null`, `clear_target_null`, "
                    "`write_rendered_null` and `drop_held_null` of "
                ),
            ),
            Caller("parser/generation.py", "GenerationStore", "`{path}:GenerationStore`; the targets read them: "),
            Caller("_target_binding.py", "_Projector._admits_none", "`{path}:_Projector._admits_none` ("),
            Caller(
                "types.py",
                "DataType.admits_none",
                (
                    "`DataType.admits_none` of a node; a reference that binds no symbol is read through as "
                    "the type it stands for, which holds the None of its model already, and adds only its own None), "
                ),
            ),
            Caller("_target_binding.py", "_Projector._structural", "`_Projector._structural` ("),
            Caller(
                "types.py",
                "DataType.items_admit_none",
                "`DataType.items_admit_none` of a container whose items are several schemas), ",
            ),
            Caller("model/_field_imports.py", "field_admits_none", "`field_admits_none` for an annotation ("),
            Caller(
                "_target_binding.py",
                "_Models.field_facts",
                (
                    "`_Models.field_facts`, whose field type takes the None the annotation adds where the "
                    "wire admits null, and "
                ),
            ),
            Caller(
                "_target_binding.py",
                "_Models.alias_nullable",
                (
                    "`_Models.alias_nullable`, whose field's own null is `field_renders_none`'s); not yet: "
                    "the null of the wire, "
                ),
            ),
            Caller("_target_binding.py", "_Models.wire_null", "`_Models.wire_null` over "),
            Caller(
                "_target_binding.py",
                "_Models.preexisting_null",
                "`_Models.preexisting_null` (row `legacy-wire-null-unknown-type`)",
            ),
            Caller("_target_binding.py", "_Binder._reference_null"),
            Caller("model/_field_imports.py", "write_pre_render_nullability"),
        ),
    ),
    DecisionHome(
        decision="whether a member of a union is the None it adds: the type None without members of its own",
        homes=(Home("types.py", "_is_plain_none"),),
        core="`types.py:_is_plain_none`",
        callers=(
            Caller(
                "types.py",
                "DataType._gives_member_null",
                (
                    "the `is_none` that a member gives `member_null` (`{path}:DataType._gives_member_null`), "
                    "the members whose keywords a union takes ("
                ),
            ),
            Caller(
                "types.py",
                "DataTypeManager.constraint_keywords",
                "`{path}:DataTypeManager.constraint_keywords`) and whose leaves it enforces (",
            ),
            Caller(
                "parser/_value_keywords.py",
                "_enforcing_leaves",
                "`{path}:_enforcing_leaves`), and the None members an override drops from an inherited union (",
            ),
            Caller("parser/_field_copies.py", "_without_null_members", "`{path}:_without_null_members`)"),
            Caller("parser/_value_keywords.py", "can_hold_array"),
        ),
        unrouted=(
            Caller(
                "types.py",
                "DataType._is_bare_none",
                (
                    "; left out: the bare None a hint writes (`{path}:DataType._is_bare_none`), which has no "
                    "alias, reference or callable either"
                ),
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
        callers=(
            Caller("types.py", "DataType.type_hint", "`{path}:DataType.type_hint` and "),
            Caller(
                "types.py",
                "DataType.base_type_hint",
                (
                    "`base_type_hint`; the expression frozen with each field render plan is checked against "
                    "the type hint when the modules are written (`DATAMODEL_CODE_GENERATOR_CHECK_RENDER_PLANS`)"
                ),
            ),
            Caller("parser/_passes/render_prep.py", "freeze_field_render_plans"),
        ),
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
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_enum_model_class",
                (
                    "`{path}:JsonSchemaParser._get_enum_model_class` (schema enums, also those merged from "
                    "`const` branches and those of the converted formats); "
                ),
            ),
            Caller(
                "parser/graphql.py",
                "GraphQLParser.parse_enum_as_enum_class",
                "`{path}:GraphQLParser.parse_enum_as_enum_class`; ",
            ),
            Caller(
                "parser/_passes/modules.py", "extract_inherited_enum", "`{path}:extract_inherited_enum` (L5); classes: "
            ),
            Caller("model/enum.py", "_enum_class", "`{path}:_enum_class`"),
            Caller("parser/graphql.py", "GraphQLParser._enum_kind"),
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
            Caller("model/enum.py", "Enum.value_base", "`{path}:Enum.value_base` (read by "),
            Caller(
                "types.py",
                "DataTypeManager._constraint_keywords",
                "`{path}:DataTypeManager._constraint_keywords` through `DataModel.value_base`); ",
            ),
            Caller(
                "parser/_tag_plan.py",
                "_member_choice_keys",
                "`{path}:_member_choice_keys` (the keys of the choices that members make, read by ",
            ),
            Caller(
                "parser/_tag_plan.py",
                "_written_enum_member_keys",
                "`_written_enum_member_keys` before the tags are written and by ",
            ),
            Caller("parser/_tag_plan.py", "settle_site", "`settle_site` after), "),
            Caller(
                "parser/_tag_plan.py",
                "writes_member_values",
                (
                    "`{path}:writes_member_values` (the members of a plain Enum that "
                    "`--use-enum-values-in-discriminator` writes as tags hold their values beside them, "
                    "`Literal[Kind.a, 'a']`, written by "
                ),
            ),
            Caller(
                "parser/base.py",
                "Parser._create_discriminator_data_type",
                "`{path}:Parser._create_discriminator_data_type`); ",
            ),
            Caller(
                "parser/_passes/imports.py", "_msgspec_mixed_enum_message", "`{path}`: `_msgspec_mixed_enum_message`, "
            ),
            Caller("parser/_passes/imports.py", "_msgspec_wide_int_enum_message", "`_msgspec_wide_int_enum_message`; "),
            Caller(
                "parser/_passes/modules.py",
                "extract_inherited_enum",
                "`{path}:extract_inherited_enum` and its L1 prediction ",
            ),
            Caller("parser/_all_of_values.py", "merged_enum_fails", "`{path}:merged_enum_fails`"),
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
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser",
                "`should_parse_enum_as_literal` of `{path}:JsonSchemaParser` and ",
            ),
            Caller("parser/graphql.py", "GraphQLParser", "`{path}:GraphQLParser`; the sites of "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._enum_site_form", "`_enum_site_form`: "),
            Caller("parser/jsonschema.py", "JsonSchemaParser", "`{path}:JsonSchemaParser` "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_enum_item", "`_parse_enum_item`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.parse_array_fields",
                "`parse_array_fields` (row `legacy-array-enum-class-only`), ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_root_type_with_context",
                "`_parse_root_type_with_context`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._definition_enum_applies", "`_definition_enum_applies`, "),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._parse_all_of_merged_root", "`_parse_all_of_merged_root`, "
            ),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._parse_combined_const_enum", "`_parse_combined_const_enum`, "
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._should_create_type_alias_for_title",
                "`_should_create_type_alias_for_title` (row `legacy-title-alias-literal-unread-as-const`); ",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._operation_literal_enum_applies",
                "`{path}:OpenAPIParser._operation_literal_enum_applies`; ",
            ),
            Caller("parser/_all_of_values.py", "merged_enum_fails", "`{path}:merged_enum_fails`"),
            Caller("parser/_value_keywords.py", "enum_as_literal_under"),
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
            Caller("parser/base.py", "Parser", "`{path}:Parser`: "),
            Caller("parser/base.py", "Parser._enum_is_open", "`_enum_is_open`, "),
            Caller("parser/base.py", "Parser._open_enum_base", "`_open_enum_base` (the class through "),
            Caller("model/enum.py", "enum_class_base", "`{path}:enum_class_base`); "),
            Caller("parser/jsonschema.py", "JsonSchemaParser", "`{path}:JsonSchemaParser`: "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._schema_enum_is_open", "`_schema_enum_is_open` ("),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_enum", "`parse_enum`), "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._open_enum_without_base",
                (
                    "`_open_enum_without_base` (an open enum whose class has no entry is a `Literal` whatever "
                    "`enum_as_literal` says: "
                ),
            ),
            Caller("parser/_value_keywords.py", "enum_as_literal_under", "`{path}:enum_as_literal_under`), "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._with_open_enum_type",
                (
                    "`_with_open_enum_type` (the `Literal` of an open enum joined with the type of its "
                    "schema, the keywords beside it on that type: "
                ),
            ),
            Caller("parser/_value_keywords.py", "enum_literal", "`{path}:enum_literal`, "),
            Caller(
                "parser/_object_maps.py", "parse_property_name_key_schema", "`{path}:parse_property_name_key_schema`); "
            ),
            Caller(
                "parser/graphql.py",
                "GraphQLParser._graphql_enum_is_open",
                "`{path}:GraphQLParser._graphql_enum_is_open` (",
            ),
            Caller("parser/graphql.py", "GraphQLParser.parse_enum_as_enum_class", "`parse_enum_as_enum_class`, "),
            Caller("parser/_value_keywords.py", "should_parse_enum_as_literal", "`should_parse_enum_as_literal`, "),
            Caller(
                "parser/graphql.py",
                "GraphQLParser.parse_enum_as_literal",
                "`parse_enum_as_literal`: `Literal[...] | str`); ",
            ),
            Caller("parser/_passes/modules.py", "_merged_open_enum_base", "`{path}:_merged_open_enum_base` ("),
            Caller(
                "parser/_passes/modules.py",
                "extract_inherited_enum",
                (
                    "`extract_inherited_enum`: the base of the first merged enum when every one has one); the "
                    "stdlib import a base replaces is left out by "
                ),
            ),
            Caller("model/enum.py", "Enum._default_imports", "`{path}:Enum._default_imports`"),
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
            Caller("types.py", "DataTypeManager.constraint_keywords", "`{path}:DataTypeManager.constraint_keywords`, "),
            Caller(
                "types.py", "DataTypeManager.member_constraint_keywords", "`member_constraint_keywords` (one walk, "
            ),
            Caller(
                "types.py",
                "DataTypeManager._constraint_keywords",
                (
                    "`_constraint_keywords`: the model a type names is read only for a union member's value, "
                    "row `legacy-reference-takes-every-keyword`), "
                ),
            ),
            Caller(
                "types.py",
                "DataTypeManager.model_value_constraint_keywords",
                (
                    "`model_value_constraint_keywords` (what one value of a type whose values are the "
                    "instances of models takes, over that walk) and "
                ),
            ),
            Caller(
                "types.py",
                "DataTypeManager.type_constraint_keywords",
                (
                    "`type_constraint_keywords` (its `CONSTRAINT_KEYWORDS`, `NUMBER_VALUE_TYPES`, "
                    "`TARGET_NUMBER_KEYWORDS`, `CONSTRAINED_TYPE_CONSUMED_KEYS` and the flags, the keyword groups of "
                ),
            ),
            Caller("types.py", note="`{path}` and the `con*` filters of "),
            Caller("model/pydantic_v2/types.py", note="`{path}` read the rows); "),
            Caller("parser/_value_keywords.py", "split_constraint_values", "`{path}`: `split_constraint_values`, "),
            Caller("parser/_value_keywords.py", "keywords_taken", "`keywords_taken`, "),
            Caller("parser/_value_keywords.py", "declared_kinds", "`declared_kinds`, "),
            Caller("parser/_value_keywords.py", "schema_kinds", "`schema_kinds`, "),
            Caller(
                "parser/_value_keywords.py",
                "type_list_keywords",
                "`type_list_keywords` (also for the array builder of a type list, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.parse_array_fields",
                "`JsonSchemaParser.parse_array_fields`); the field assembly ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._assemble_field_constraints",
                "`{path}:JsonSchemaParser._assemble_field_constraints` and ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._mark_assembled_constraints",
                "`_mark_assembled_constraints` (sites `_PROPERTY_SITE` for ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.get_object_field",
                "`get_object_field`, with the zero-bound keywords of an object property, and `_ROOT_SITE` for ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_root_type_with_context",
                "`_parse_root_type_with_context`); the zero-bound keywords of ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "drop_incompatible_inherited_constraints",
                "`{path}:drop_incompatible_inherited_constraints`; the format step of ",
            ),
            Caller(
                "parser/_all_of_values.py",
                "handle_allof_root_model_with_constraints",
                "`{path}:handle_allof_root_model_with_constraints`; the format step of ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_constrained_data_type",
                "`{path}:JsonSchemaParser._get_constrained_data_type`, ",
            ),
            Caller(
                "types.py", "DataTypeManager.format_keyword_form", "`{path}:DataTypeManager.format_keyword_form` and "
            ),
            Caller("types.py", "DataTypeManager.writes_format_as_text", "`writes_format_as_text`, and "),
            Caller(
                "model/pydantic_v2/types.py",
                "DataTypeManager._annotated_format_type",
                "`{path}:DataTypeManager._annotated_format_type`; ",
            ),
            Caller(
                "parser/_type_overrides.py",
                "decide_overridden_constraints",
                "`{path}`: `decide_overridden_constraints` (with ",
            ),
            Caller("parser/_type_overrides.py", "_untaken_container_counts", "`_untaken_container_counts`) and "),
            Caller("parser/_type_overrides.py", "mark_untaken_constraints", "`mark_untaken_constraints`; "),
            Caller(
                "parser/_passes/modules.py",
                "_discriminator_tag_constraints",
                "`{path}:_discriminator_tag_constraints` (the tag keyword); ",
            ),
            Caller("model/msgspec.py", "DataModelField._meta_keywords", "`{path}:DataModelField._meta_keywords`, "),
            Caller("model/msgspec.py", "DataModelField._dropped_meta_keywords", "`_dropped_meta_keywords` and "),
            Caller(
                "model/msgspec.py",
                "DataModelField._literal_decided_meta_keywords",
                "`_literal_decided_meta_keywords`; ",
            ),
            Caller(
                "types.py",
                "DataTypeManager.constraint_options",
                "`{path}:DataTypeManager.constraint_options` (the options) and ",
            ),
            Caller("types.py", "DataTypeManager.encodes_constrained_base64", "`encodes_constrained_base64`; "),
            Caller("parser/_value_keywords.py", "type_enforced_keywords", "`{path}`: `type_enforced_keywords` (over "),
            Caller("parser/_value_keywords.py", "_enforcing_leaves", "`_enforcing_leaves`), "),
            Caller("parser/_value_keywords.py", "can_hold_array", "`can_hold_array`, "),
            Caller(
                "parser/_value_keywords.py",
                "const_literal_enforces_constraints",
                "`const_literal_enforces_constraints` and ",
            ),
            Caller("parser/_value_keywords.py", "literal_written", "`literal_written`; "),
            Caller(
                "model/pydantic_v2/types.py",
                "DataTypeManager._field_form_kwargs",
                "`{path}:DataTypeManager._field_form_kwargs`, ",
            ),
            Caller("model/pydantic_v2/types.py", "DataTypeManager.get_data_type", "`get_data_type` and "),
            Caller("model/pydantic_v2/types.py", "DataTypeManager.get_data_float_type", "`get_data_float_type`; "),
            Caller(
                "model/base.py",
                "DataModelFieldBase._constraints_blocked_by",
                "`{path}:DataModelFieldBase._constraints_blocked_by`, ",
            ),
            Caller(
                "model/pydantic_base.py",
                "DataModelField._warned_omissions",
                "`{path}:DataModelField._warned_omissions` and ",
            ),
            Caller(
                "model/pydantic_base.py",
                "DataModelField._normalized_constraint_arguments",
                "`_normalized_constraint_arguments`, ",
            ),
            Caller(
                "model/pydantic_base.py",
                "DataModelField._untaken_beside_models",
                (
                    "`{path}:DataModelField._untaken_beside_models`; capability "
                    "`DataTypeManager._WRITES_CONSTRAINED_TYPES` through "
                ),
            ),
            Caller(
                "model/output.py",
                "OutputModelContext.writes_constrained_types",
                (
                    "`{path}:OutputModelContext.writes_constrained_types`; the string and bytes types whose "
                    "pattern the regex engine choice reads ("
                ),
            ),
            Caller("model/pydantic_v2/base_model.py", "_pattern_data_type", "`{path}:_pattern_data_type`); not yet: "),
            Caller(
                "parser/_value_keywords.py",
                "has_effective_constraints",
                (
                    "`{path}:has_effective_constraints` (its own keywords of a type) and the array builder's "
                    "own assembly ("
                ),
            ),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser.parse_array_fields", "`JsonSchemaParser.parse_array_fields`: "
            ),
            Caller(
                "parser/_value_keywords.py",
                "get_array_constraints",
                "`get_array_constraints` and the lengths of a fixed tuple)",
            ),
            Caller("layer:output-model"),
            Caller("layer:parser"),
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
            Caller("parser/base.py", "_ModelShapeSource", "`{path}`: `_ModelShapeSource` (the facts); "),
            Caller(
                "model/base.py",
                "DataModel._fresh_dedup_key",
                "`{path}:DataModel._fresh_dedup_key` (writes what the rendering decides, then renders the key; ",
            ),
            Caller("model/base.py", "DataModel.get_dedup_key", "`get_dedup_key` keeps it in the parse's memo); "),
            Caller(
                "parser/_passes/_shared.py",
                "compared_models",
                (
                    "`{path}:compared_models` (the models a user compares: those reuse may change, without "
                    "the root models its row leaves out); user "
                ),
            ),
            Caller(
                "parser/_stdout_repair.py", "stdout_model_fingerprint", "`{path}:stdout_model_fingerprint` (behind "
            ),
            Caller("parser/base.py", "Parser._stdout_model_fingerprint", "`Parser._stdout_model_fingerprint`); "),
            Caller(
                "parser/_passes/settle.py",
                "settle_yielding_names",
                "`{path}:settle_yielding_names` (records the plan); ",
            ),
            Caller("parser/_passes/modules.py", "reuse_model", "`{path}`: user `reuse_model`; "),
            Caller(
                "parser/_passes/plans.py",
                "find_possible_reuse_duplicates",
                "`{path}`: user `find_possible_reuse_duplicates`; ",
            ),
            Caller(
                "parser/_passes/structure.py", "delete_duplicate_models", "`{path}`: users `delete_duplicate_models` ("
            ),
            Caller("parser/_passes/structure.py", "renders_as_duplicate", "`renders_as_duplicate`), "),
            Caller(
                "parser/_passes/structure.py",
                "replace_duplicate_name_in_module",
                "`replace_duplicate_name_in_module`, ",
            ),
            Caller(
                "parser/_passes/structure.py",
                "find_duplicate_models_across_modules",
                "`find_duplicate_models_across_modules`, ",
            ),
            Caller(
                "parser/_passes/structure.py",
                "replace_typed_map_value_duplicates",
                "`replace_typed_map_value_duplicates`; ",
            ),
            Caller("parser/_passes/imports.py", "record_model_placement", "`{path}:record_model_placement`; "),
            Caller(
                "parser/_stdout_repair.py",
                "model_inventory",
                "`{path}:model_inventory` (behind `Parser.generated_model_inventory`); not yet: L4 ",
            ),
            Caller(
                "parser/_passes/plans.py",
                "find_possible_reuse_duplicates",
                (
                    "`find_possible_reuse_duplicates` predicts with the first model of a candidate key, "
                    "without the yield"
                ),
            ),
            Caller("layer:parser"),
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
            Caller(
                "parser/_passes/structure.py",
                "delete_duplicate_models",
                "`{path}`: `delete_duplicate_models` (same-name and collapse-reuse merges), ",
            ),
            Caller(
                "parser/_passes/structure.py",
                "replace_typed_map_value_duplicates",
                "`replace_typed_map_value_duplicates`, ",
            ),
            Caller(
                "parser/_passes/structure.py",
                "create_shared_module_from_duplicates",
                "`create_shared_module_from_duplicates`; ",
            ),
            Caller("parser/_passes/modules.py", "reuse_model", "`{path}`: `reuse_model` ("),
            Caller(
                "parser/_passes/modules.py",
                "redirect_removed_reuse_users",
                (
                    "`redirect_removed_reuse_users` records the users whose module already imported the "
                    "duplicate, for `import_removed_reuse_canonicals`); not routed: a root model that names "
                    "the model of its own name (`_drop_duplicate_root_model`: its users name what its root "
                    "names, without a merge)"
                ),
            ),
            Caller("parser/_passes/structure.py", "_drop_duplicate_root_model"),
            Caller("parser/_passes/modules.py", "replace_merged_unique_list_to_set"),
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
        callers=(
            Caller("parser/jsonschema.py", "JsonSchemaParser", "`{path}:JsonSchemaParser`: "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._literal_view", "`_literal_view` ("),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_enum", "`parse_enum`, "),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser.parse_enum_as_literal", "`parse_enum_as_literal`), warning "
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._admitted_or_warn", "`_admitted_or_warn`; "),
            Caller("parser/_value_keywords.py", "check_literal_const", "`{path}`: `check_literal_const` ("),
            Caller("parser/_value_keywords.py", "get_const_data_type", "`get_const_data_type`), "),
            Caller("parser/_value_keywords.py", "combined_values_admitted", "`combined_values_admitted` ("),
            Caller(
                "parser/_value_keywords.py", "extract_const_enum_from_combined", "`extract_const_enum_from_combined`), "
            ),
            Caller("parser/_value_keywords.py", "literal_written", "`literal_written` (the const of "),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._get_data_type", "`_get_data_type`, the enum and const of "
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_root_type_with_context",
                "`_parse_root_type_with_context`); ",
            ),
            Caller("parser/_intersection.py", "warn_unsatisfiable", "`{path}:warn_unsatisfiable`; "),
            Caller(
                "model/msgspec.py",
                "DataModelField._literal_decided_meta_keywords",
                (
                    "`{path}:DataModelField._literal_decided_meta_keywords`; not yet: `pattern` (the static "
                    "pattern scanner) and the literals of "
                ),
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._build_lightweight_type", "`_build_lightweight_type`"),
            Caller("layer:parser"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a JSON value is a number: an int or a float, a `bool` being none (the generated runtime keeps its "
            "own copy, `_runtime/model_codecs/media.py:json_number`, as it never imports the generator)"
        ),
        homes=(Home("_constraint_applicability.py", "json_number"),),
        core="`_constraint_applicability.py:json_number`",
        callers=(
            Caller(
                "_constraint_applicability.py",
                "_meets",
                (
                    "the values the literal check compares with a bound or `multipleOf` (`{path}:_meets`), "
                    "the zero bounds and the `multipleOf` divisors the recommender counts ("
                ),
            ),
            Caller("_recommend/_signals.py", "_redundant_constraint", "`{path}`: `_redundant_constraint`, "),
            Caller(
                "_recommend/_signals.py",
                "_Walker.count_validation_keywords",
                "`_Walker.count_validation_keywords`) and a protocol helper's seconds (",
            ),
            Caller("_client/protocols.py", "_Validator.seconds", "`{path}:_Validator.seconds`)"),
            Caller("_constraint_applicability.py", "json_integer"),
        ),
        unrouted=(
            Caller(
                "_option_names.py",
                "toml_text",
                (
                    "; left out: an integer (`json_integer`, the row below) and the dispatch that tells a "
                    "bool before a number (`{path}:toml_text`); not yet: this test and `json_integer` read "
                    "from the kind of a value ("
                ),
            ),
            Caller(
                "_json_schema.py",
                "literal_value_kind",
                (
                    "`{path}:literal_value_kind`, which the JSON equality of a number reads), as the "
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
            Caller(
                "parser/_value_keywords.py",
                "get_contains_count_constraints",
                "the counts `minContains` and `maxContains` give (`{path}`: `get_contains_count_constraints`, ",
            ),
            Caller(
                "parser/_value_keywords.py",
                "contains_false_requires_match",
                "`contains_false_requires_match`), the int constraint values the schema models keep exact (",
            ),
            Caller(
                "types.py",
                "_preserve_float_constraint_precision",
                "`{path}:_preserve_float_constraint_precision`) and a builtin formatter line length (",
            ),
            Caller("_builtin_formatter.py", "_is_valid_builtin_line_length", "`{path}:_is_valid_builtin_line_length`)"),
            Caller("parser/_value_keywords.py", "_contains_count"),
        ),
        unrouted=(
            Caller(
                "_client/protocols.py",
                note="; left out: an int of exactly the `int` class (`type(value) is int`: `{path}`, ",
            ),
            Caller("_client/config.py", note="`{path}`, "),
            Caller("parser/avro.py", note="`{path}`, "),
            Caller("python_literal.py", note="`{path}`, "),
            Caller("_target_binding.py", note="`{path}`), which refuses the subclasses of `int` too"),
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
            Caller(
                "types.py",
                "normalize_integer_constraint",
                "`{path}:normalize_integer_constraint` (the bounds of an integer field), ",
            ),
            Caller(
                "model/msgspec.py",
                "_integer_bounds",
                (
                    "`{path}:_integer_bounds` (which integers the int member of a union admits beside a float "
                    "member, over "
                ),
            ),
            Caller(
                "model/msgspec.py",
                "_UnionLeaf.read",
                ("`_UnionLeaf.read`: the `Meta` values or every schema bound of a side that `Meta` takes, together, "),
            ),
            Caller(
                "model/msgspec.py",
                "DataModelField._union_meta_constraints",
                "`DataModelField._union_meta_constraints`; the options reach ",
            ),
            Caller(
                "model/msgspec.py",
                "DataModelField.unconstrain_union_members",
                "`DataModelField.unconstrain_union_members` from ",
            ),
            Caller(
                "parser/_passes/plans.py",
                "unconstrain_union_members_in_modules",
                "`{path}:unconstrain_union_members_in_modules`)",
            ),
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
            Caller("parser/_passes/_shared.py", "_set_item_facts", "`{path}:_set_item_facts` (for "),
            Caller(
                "parser/_passes/_shared.py",
                "unique_items_plan",
                (
                    "`unique_items_plan`, which reads a type alias as its value and a model as a value that "
                    "hashes, and for "
                ),
            ),
            Caller(
                "parser/_passes/_shared.py",
                "unhashable_unique_sets",
                "`unhashable_unique_sets`, which reads the class of a model once root models collapsed); ",
            ),
            Caller(
                "model/base.py",
                "set_item_models_keeping_builtin_hash",
                "`{path}`: `set_item_models_keeping_builtin_hash` (for ",
            ),
            Caller(
                "parser/_passes/render_prep.py",
                "mark_set_item_models_hashable",
                "`{path}:mark_set_item_models_hashable`), ",
            ),
            Caller("model/base.py", "DataModel._keys_take_root_type", "`DataModel._keys_take_root_type` (for "),
            Caller(
                "parser/_passes/modules.py", "type_dict_keys_by_root_types", "`{path}:type_dict_keys_by_root_types`), "
            ),
            Caller("model/base.py", "DataModel._hash_class_facts", "`DataModel._hash_class_facts`, "),
            Caller(
                "model/base.py",
                "DataModel._instances_never_hash",
                (
                    "`DataModel._instances_never_hash` (rows `typed_dict.py:TypedDict`, "
                    "`dataclass.py:_DataclassReuseMixin` for both dataclass backends, `msgspec.py:Struct` "
                    "over its struct chain and the generic base class configuration, "
                    "`pydantic_v2/root_model_type_alias.py:RootModelTypeAlias`); rows "
                ),
            ),
            Caller(
                "model/pydantic_v2/base_model.py",
                "BaseModel._hash_class_facts",
                "`{path}`: `BaseModel._hash_class_facts` (`frozen` of its `ConfigDict`, the builtin class ",
            ),
            Caller(
                "model/pydantic_v2/base_model.py",
                "BaseModel._uses_builtin_hash_implementation",
                "`_uses_builtin_hash_implementation`, also of `RootModel`), ",
            ),
            Caller(
                "model/pydantic_v2/base_model.py", "_validated_value_hashes", "`_validated_value_hashes` (its exact "
            ),
            Caller(
                "model/pydantic_v2/base_model.py",
                "DataModelField",
                (
                    "`DataModelField` class); capabilities `DataModel._FIELD_VALUE_HASHES` (None: every set "
                    "item model hashes by identity; Pydantic v2 "
                ),
            ),
            Caller("model/pydantic_v2/base_model.py", "BaseModel", "`BaseModel`: "),
            Caller(
                "model/pydantic_v2/base_model.py",
                "_validated_value_hashes",
                "`_validated_value_hashes`) and `DataModel._DICT_KEYS_TAKE_ROOT_TYPE` (Pydantic v2 `RootModel`)",
            ),
            Caller("model/typed_dict.py", "TypedDict"),
            Caller("model/pydantic_v2/root_model_type_alias.py", "RootModelTypeAlias"),
            Caller("model/base.py", "DataModel.set_item_hash"),
            Caller("model/pydantic_v2/base_model.py", "_value_hash_facts"),
            Caller("parser/_passes/_shared.py", "_items_can_hash"),
            Caller("parser/_passes/_shared.py", "_set_item_step"),
            Caller("parser/_passes/_shared.py", "takes_hashable_value"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether `--collapse-root-models` keeps a root model named at a site that names it or inlines it there (it "
            "stays named without a root field, when a model-level `--type-overrides` key replaces it, when circular, "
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
        callers=(
            Caller("parser/_passes/modules.py", "collapse_site_facts", "`{path}`: `collapse_site_facts` (for "),
            Caller(
                "parser/_passes/modules.py",
                "collapse_root_models_in_scope",
                "`collapse_root_models_in_scope`; the string type of a member that writes the constraints through ",
            ),
            Caller(
                "parser/_passes/modules.py",
                "annotated_member_type",
                "`annotated_member_type`; the hashability of the root type through ",
            ),
            Caller("parser/_passes/_shared.py", "takes_hashable_value", "`{path}:takes_hashable_value`), "),
            Caller("parser/_passes/modules.py", "first_holder_facts", "`first_holder_facts`, "),
            Caller(
                "parser/_passes/modules.py",
                "settle_kept_parent_roots",
                "`settle_kept_parent_roots`; capability `Parser._collapses_list_item_root_models` (False in ",
            ),
            Caller("parser/graphql.py", note="`{path}`)"),
        ),
    ),
    DecisionHome(
        decision=(
            "how the constraints of two fields overlay (the overriding values win): the class of the result comes from "
            "the first given argument (inherited field copies) or the first `ConstraintsBase` (collapsing root models, "
            "`ConstraintsBase.merge_constraints`)"
        ),
        homes=(Home("model/base.py", "_overlay_constraints"),),
        core="`model/base.py:_overlay_constraints`, rows `first-given` and `first-constraints`",
        callers=(
            Caller(
                "parser/_field_copies.py", "_copy_resolved_inherited_field", "`{path}:_copy_resolved_inherited_field`; "
            ),
            Caller(
                "parser/_passes/modules.py",
                "collapse_root_models_in_scope",
                "`{path}:collapse_root_models_in_scope` through `ConstraintsBase.merge_constraints`",
            ),
        ),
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
            Caller(
                "parser/_passes/modules.py",
                "collapse_site_facts",
                "`declared`: `{path}:collapse_site_facts` (`CollapseSiteFacts.constrained_root_field`), ",
            ),
            Caller(
                "_target_binding.py",
                "_Binder.constrains",
                "`{path}:_Binder.constrains` (an alias or root model the target checks); `with-consumed`: ",
            ),
            Caller("parser/_passes/modules.py", "collapse_site_facts", "`collapse_site_facts` (`constrained_root`), "),
            Caller(
                "parser/base.py",
                "Parser._get_duplicate_root_reference",
                (
                    "`{path}:Parser._get_duplicate_root_reference` (under "
                    "`--use-site-models-for-constrained-refs`); another rule: the constraints but "
                    "`uniqueItems` a root field writes ("
                ),
            ),
            Caller("model/base.py", "_root_constraint_keywords", "`{path}:_root_constraint_keywords`, "),
            Caller(
                "model/pydantic_v2/root_model_type_alias.py",
                "_constrained_root_model",
                "`{path}:_constrained_root_model`)",
            ),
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
            Caller("model/_decisions/enum_kind.py", note="`{path}` (keeps "),
            Caller("_json_schema.py", "literal_value_kind", "`literal_value_kind` and "),
            Caller("_json_schema.py", "json_type", "`json_type` under their names for the readers of the row below); "),
            Caller(
                "_json_schema.py",
                "json_value_key",
                (
                    "`{path}:json_value_key` (the kind of an instance of a scalar subclass; a value of a "
                    "scalar type itself is keyed by the table `_KEY_KINDS`, where a bool and a number are two "
                    "entries); "
                ),
            ),
            Caller("parser/_schema_reading.py", "_get_json_value_type", "`{path}:_get_json_value_type` ("),
            Caller("_json_schema.py", "json_value_type", "`json_value_type`: a value outside JSON has no type); "),
            Caller("_target_binding.py", "_Models.symbols", "`{path}:_Models.symbols` and "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._with_open_enum_type",
                "`{path}:JsonSchemaParser._with_open_enum_type` (",
            ),
            Caller("_json_schema.py", "json_type", "`json_type` of enum values); the literals of a protocol helper ("),
            Caller("_json_schema.py", "json_type", "`json_type`: "),
            Caller("_client/pagination.py", "_Pages", "`{path}:_Pages` "),
            Caller("_client/pagination.py", "_Pages.ends", "`ends` and "),
            Caller("_client/pagination.py", "_Pages.bindings", "`bindings`, "),
            Caller(
                "_client/polling.py",
                "_Polls.states",
                "`{path}:_Polls.states`); the str values of a `Literal`, which msgspec counts as its str member: ",
            ),
            Caller(
                "model/_decisions/msgspec_str_like.py",
                "msgspec_str_like_leaf",
                (
                    "`{path}:msgspec_str_like_leaf` (read by the msgspec decoding warnings and "
                    "`--merge-msgspec-str-like-union-members`) and "
                ),
            ),
            Caller(
                "parser/_str_like_unions.py",
                "_other_literals",
                "`{path}:_other_literals` (the values that merge keeps); not yet: ",
            ),
            Caller("_constraint_applicability.py", "json_number", "`{path}` (`json_number`, "),
            Caller("_constraint_applicability.py", "json_integer", "`json_integer`, the rows above)"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:shared-model"),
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
            Caller("parser/_value_keywords.py", "partition_enum_values", "`{path}`: `partition_enum_values`, "),
            Caller("parser/_value_keywords.py", "get_const_data_type", "`get_const_data_type`, "),
            Caller(
                "parser/_value_keywords.py", "extract_const_enum_from_combined", "`extract_const_enum_from_combined`, "
            ),
            Caller(
                "parser/_value_keywords.py",
                "get_scalar_data_type_from_json_value",
                "`get_scalar_data_type_from_json_value` (the type of each scalar kind); ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._widened",
                "`{path}:JsonSchemaParser._widened` (`values_no_literal_holds`, kept for ",
            ),
            Caller("parser/_passes/imports.py", "widened_values_warning", "`{path}:widened_values_warning`); "),
            Caller(
                "parser/_passes/imports.py",
                "_msgspec_enum_kinds",
                "`{path}`: `_msgspec_enum_kinds` (`enum_member_kinds`, read by ",
            ),
            Caller("parser/_passes/imports.py", "_msgspec_enum_clashes", "`_msgspec_enum_clashes`, "),
            Caller("parser/_passes/imports.py", "_msgspec_member_slots", "`_msgspec_member_slots`, "),
            Caller("parser/_passes/imports.py", "_msgspec_null_enum_message", "`_msgspec_null_enum_message`, "),
            Caller(
                "parser/_passes/imports.py",
                "_msgspec_mixed_enum_message",
                "`_msgspec_mixed_enum_message` and the decision of `--merge-msgspec-str-like-union-members`, ",
            ),
            Caller(
                "parser/_str_like_unions.py",
                "_Classifier.slot",
                "`{path}:_Classifier.slot`); discriminator tags through ",
            ),
            Caller("model/_decisions/tag_value.py", "field_tag", "`{path}` (`field_tag`, "),
            Caller("model/_decisions/tag_value.py", "enum_tag_literal", "`enum_tag_literal`, "),
            Caller(
                "model/_decisions/tag_value.py", "union_tag_values", "`union_tag_values`); the type of a const through "
            ),
            Caller("model/_decisions/literal_default.py", "const_type", "`{path}:const_type`"),
            Caller("model/_decisions/tag_value.py", "is_tag_value"),
            Caller("parser/_tag_plan.py", "writes_member_values"),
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
            Caller("model/enum.py", "Enum", "`{path}:Enum` ("),
            Caller("model/enum.py", "Enum.find_member", "`find_member`, "),
            Caller(
                "model/enum.py",
                "Enum._index_members",
                "`_index_members`: the members by `_member_key`, the key with both rows on); ",
            ),
            Caller(
                "parser/_intersection.py",
                note="`{path}` (`json_values_equal` under its name, read by the enum and const intersections, and ",
            ),
            Caller("parser/_intersection.py", "_retained_indices", "`_retained_indices` and "),
            Caller(
                "parser/_intersection.py",
                "enum_metadata",
                "`enum_metadata`, which find the values of one enum among the keys of another), ",
            ),
            Caller("parser/_inherited_schemas.py", note="`{path}`, "),
            Caller("parser/_schema_validators.py", note="`{path}`, "),
            Caller("parser/_all_of_values.py", note="`{path}`, "),
            Caller(
                "parser/jsonschema.py",
                note=(
                    "`{path}`; a const is still compared with each value of an enum (`json_values_equal`, two "
                    "keys per pair) in "
                ),
            ),
            Caller("parser/_intersection.py", "_Reconciler._const", "`{path}:_Reconciler._const`, "),
            Caller(
                "parser/_all_of_values.py",
                "_enum_narrowed_by_part_consts",
                "`{path}:_enum_narrowed_by_part_consts` and ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._enum_positions_outside_const",
                "`{path}:JsonSchemaParser._enum_positions_outside_const`",
            ),
            Caller("layer:shared-model"),
        ),
        unrouted=(
            Caller(
                "model/pydantic_v2/root_model.py",
                "RootModel.add_literal_validation",
                (
                    "; not routed: the JSON literal check a generated root model carries writes its own key "
                    "(`{path}:RootModel.add_literal_validation`), as generated code cannot import this module"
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
            Caller(
                "parser/_passes/_shared.py",
                "_get_discriminator_field_value",
                "`{path}`: `_get_discriminator_field_value` with ",
            ),
            Caller("parser/_passes/_shared.py", "_FieldTagFacts", "`_FieldTagFacts` ("),
            Caller(
                "parser/_passes/_shared.py",
                "_FieldTagFacts.values",
                "`_FieldTagFacts.values`: every value a tag field admits), ",
            ),
            Caller("parser/_passes/_shared.py", "_tag_field_matches", "`_tag_field_matches`, "),
            Caller("parser/_passes/_shared.py", "_keeps_instance_field", "`_keeps_instance_field`, "),
            Caller(
                "parser/_passes/_shared.py",
                "_get_mapping_discriminator_values",
                "`_get_mapping_discriminator_values`, ",
            ),
            Caller("parser/_passes/_shared.py", "enum_discriminator_literal", "`enum_discriminator_literal` (also as "),
            Caller(
                "parser/base.py",
                "Parser._get_enum_discriminator_literal",
                "`{path}:Parser._get_enum_discriminator_literal`), ",
            ),
            Caller(
                "parser/_passes/_shared.py",
                "enum_discriminator_members",
                "`enum_discriminator_members` (read with `enum_tag_as_values` by L6 ",
            ),
            Caller(
                "parser/_passes/cross_module.py",
                "write_enum_member_tags_as_values",
                "`write_enum_member_tags_as_values` in ",
            ),
            Caller("parser/_passes/cross_module.py", note="`{path}`); "),
            Caller("parser/_tag_plan.py", "tags_of_variant", "`{path}`: `tags_of_variant` with "),
            Caller("parser/_tag_plan.py", "_VariantTagFacts", "`_VariantTagFacts` ("),
            Caller("parser/_tag_plan.py", "UnionView.tags", "`UnionView.tags`), "),
            Caller(
                "parser/_tag_plan.py",
                "site_tag_values",
                (
                    "`site_tag_values` (the values each variant of a union admits, read before the union "
                    "writes any); read by L3 "
                ),
            ),
            Caller("parser/_tag_plan.py", "declared_union_tags", "`declared_union_tags`, L4 "),
            Caller("parser/_tag_plan.py", "possible_tag_names", "`possible_tag_names` and the L5 decisions "),
            Caller("parser/_tag_plan.py", "site_validity", "`site_validity`, "),
            Caller("parser/_tag_plan.py", "iter_tag_field_decisions", "`iter_tag_field_decisions` and "),
            Caller("parser/_tag_plan.py", "tag_msgspec_unions", "`tag_msgspec_unions` ("),
            Caller("parser/_tag_plan.py", note="`{path}`), which L5 "),
            Caller("parser/_passes/modules.py", "apply_discriminator_type", "`apply_discriminator_type` ("),
            Caller("parser/_passes/modules.py", note="`{path}`) writes, and the L6 decision "),
            Caller("parser/_tag_plan.py", "iter_struct_tag_decisions", "`iter_struct_tag_decisions` ("),
            Caller("parser/_tag_plan.py", note="`{path}`), which L6 "),
            Caller("parser/_passes/cross_module.py", "tag_fields_of_tagged_bases", "`tag_fields_of_tagged_bases` ("),
            Caller("parser/_passes/cross_module.py", note="`{path}`) writes, "),
            Caller("parser/_passes/imports.py", "_msgspec_refused_structs", "`{path}:_msgspec_refused_structs`; "),
            Caller(
                "parser/_union_tags.py",
                "get_single_literal_value",
                "`{path}:get_single_literal_value` (also as `JsonSchemaParser._get_single_literal_value`) with ",
            ),
            Caller("parser/_union_tags.py", "_SchemaTagFacts", "`_SchemaTagFacts`, "),
            Caller("parser/_union_tags.py", "get_union_variant_literal_values", "`get_union_variant_literal_values`, "),
            Caller("parser/_union_tags.py", "get_tagged_union_field_values", "`get_tagged_union_field_values`, "),
            Caller(
                "parser/_union_tags.py", "set_tagged_union_discriminator", "`set_tagged_union_discriminator` (L1); "
            ),
            Caller("model/msgspec.py", "Struct._tag_options", "`{path}:Struct._tag_options`, "),
            Caller(
                "model/msgspec.py",
                "Struct.discriminator_tag",
                "`Struct.discriminator_tag`; not here: tag defaults and nullability (next row) and tag patterns (",
            ),
            Caller(
                "parser/_passes/modules.py", "_drop_discriminator_tag_patterns", "`_drop_discriminator_tag_patterns`)"
            ),
            Caller("_client/codec_plan.py", "_Planner.discriminator"),
            Caller("model/msgspec.py", "Struct._own_tag_options"),
            Caller("parser/_union_tags.py", "_part_property_schema"),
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
            Caller("parser/_passes/structure.py", "snapshot_union_tags", "`{path}:snapshot_union_tags` (L3); "),
            Caller("parser/_passes/plans.py", "reset_per_run_state", "`{path}`: `reset_per_run_state`, "),
            Caller(
                "parser/_passes/plans.py",
                "flatten_conflicting_base_layouts",
                "`flatten_conflicting_base_layouts` (L4); ",
            ),
            Caller("parser/_passes/modules.py", "tag_reading", "`{path}`: `tag_reading`, "),
            Caller("parser/_passes/modules.py", "collapse_root_models_in_scope", "`collapse_root_models_in_scope`, "),
            Caller("parser/_passes/modules.py", "apply_discriminator_type", "`apply_discriminator_type` ("),
            Caller("parser/_passes/modules.py", "_tag_discriminator_unions", "`_tag_discriminator_unions`), "),
            Caller("parser/_passes/modules.py", "settle_discriminated_unions", "`settle_discriminated_unions`, "),
            Caller("parser/_passes/modules.py", "process_each_module", "`process_each_module` (L5); "),
            Caller(
                "parser/_passes/cross_module.py",
                "tag_fields_of_tagged_bases",
                "`{path}:tag_fields_of_tagged_bases` (L6); ",
            ),
            Caller(
                "parser/_passes/render_prep.py",
                "fix_tag_opt_out_field_ordering",
                "`{path}:fix_tag_opt_out_field_ordering`; ",
            ),
            Caller(
                "parser/_passes/imports.py",
                "warn_about_variant_discriminator_tags",
                "`{path}`: `warn_about_variant_discriminator_tags`, ",
            ),
            Caller("parser/_passes/imports.py", "alias_reused_variant_literal", "`alias_reused_variant_literal`; "),
            Caller("parser/base.py", "Parser._model_shapes", "`{path}`: `Parser._model_shapes`, "),
            Caller(
                "parser/base.py",
                "Parser._tag_capabilities",
                "`Parser._tag_capabilities` (the `when` of the tag passes in ",
            ),
            Caller("parser/_passes/_tables.py", note="`{path}`); not yet: the discriminator reads of "),
            Caller("parser/_passes/modules.py", "get_collapsed_unions", "`get_collapsed_unions` ("),
            Caller("parser/_passes/modules.py", note="`{path}`) and of "),
            Caller(
                "parser/_passes/imports.py",
                "warn_about_msgspec_decoding",
                (
                    "`warn_about_msgspec_decoding`, which also take a discriminator that names no property, "
                    "as the list-item check of "
                ),
            ),
            Caller(
                "parser/_passes/modules.py",
                "collapse_root_models_in_scope",
                (
                    "`collapse_root_models_in_scope` does through `collapsed_item_site` "
                    "(`legacy-collapse-any-discriminator`); the fields of a struct's bases that "
                    "`_base_fields` reads through `DataModel.iter_all_fields` for "
                    "`_has_related_instance_field` and `_bases_keep_instance_field` (the instance fields the "
                    "document names like the tag property, which under an inheritance cycle include the "
                    "struct's own, where `_inherited_tag_fields` leaves them out); and a parser method "
                    "through which the client and server targets ask the tags of a variant after the last "
                    "pass (`tags_of_variant` with the reading of the finished `TagPlan`), which waits for its "
                    "first caller; and "
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._settle_python_type_roots",
                (
                    "`{path}:JsonSchemaParser._settle_python_type_roots`, which reads the union sites of the "
                    "finished parse through `iter_union_sites` to leave the variants a union names as classes"
                ),
            ),
            Caller("parser/_passes/cross_module.py", "flatten_narrowed_inherited_fields"),
            Caller("parser/base.py", "Parser.__init__"),
            Caller("parser/base.py", "Parser._variant_tags"),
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
            Caller(
                "model/base.py",
                "DataModelFieldBase._process_const_as_literal",
                "`{path}:DataModelFieldBase._process_const_as_literal` (the ",
            ),
            Caller(
                "model/base.py",
                "DataModelFieldBase.process_const",
                "`process_const` hook of the Pydantic, dataclass and TypedDict fields: L1, and L5 ",
            ),
            Caller("parser/_passes/modules.py", "collapse_root_models", "`collapse_root_models` again), "),
            Caller("model/msgspec.py", "DataModelField.process_const", "`{path}:DataModelField.process_const`; "),
            Caller(
                "parser/_passes/modules.py",
                "set_one_literal_on_default",
                "`{path}` (L5): `set_one_literal_on_default`, and ",
            ),
            Caller(
                "parser/_passes/modules.py",
                "set_tag_literal_default",
                (
                    "`set_tag_literal_default` for the tags fields hold (also those nested choices give a "
                    "union) and those "
                ),
            ),
            Caller(
                "parser/_passes/modules.py",
                "apply_discriminator_type",
                (
                    "`apply_discriminator_type` writes (also the Enum tags of nested choices where "
                    "`discriminator=` is written; default from "
                ),
            ),
            Caller(
                "parser/_passes/modules.py",
                "_get_single_discriminator_default",
                "`_get_single_discriminator_default`); ",
            ),
            Caller(
                "parser/_value_keywords.py",
                "get_const_data_type",
                "`{path}:get_const_data_type` (L1, which returns the const type before the null a `type` list or ",
            ),
            Caller("model/base.py", "DataModel.nullable", "`nullable` adds); writes: "),
            Caller(
                "model/base.py",
                "_apply_literal_default",
                (
                    "`{path}:_apply_literal_default`; not routed: the tag field `apply_discriminator_type` "
                    "appends is built required and takes no default under `--force-optional`, where a tag "
                    "whose type it writes does"
                ),
            ),
            Caller("parser/_value_keywords.py", "const_is_literal"),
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
            Caller("types.py", "build_union", "`{path}:build_union` (with the builder's `self.data_type`) for "),
            Caller("parser/jsonschema.py", note="`{path}` and "),
            Caller("parser/openapi.py", note="`{path}`, "),
            Caller(
                "model/msgspec.py",
                "DataModelField._ordered_union_data_type",
                "`{path}:DataModelField._ordered_union_data_type`; ",
            ),
            Caller("types.py", "DataType.__init__", "`{path}:DataType.__init__`; "),
            Caller(
                "parser/generation.py",
                "GenerationStore.replace_nested_data_type",
                "`{path}:GenerationStore.replace_nested_data_type` (L5 collapse); ",
            ),
            Caller("parser/graphql.py", "GraphQLParser.parse_union", "`{path}:GraphQLParser.parse_union`; "),
            Caller("types.py", "render_type_expr", "`{path}:render_type_expr` ("),
            Caller("types.py", "_render_union", "`_render_union`, with "),
            Caller(
                "types.py", "_merge_union_members", "`_merge_union_members`, which hands it the hints of the members); "
            ),
            Caller(
                "types.py",
                "_link_parts",
                "`{path}:_link_parts` (`constructed`, for every `DataType` built with members); ",
            ),
            Caller("_target_binding.py", "_ordered_union", "`{path}` (`_ordered_union`, the structural projection); "),
            Caller(
                "model/pydantic_v2/base_model.py",
                "DataModelField._type_hint_with_missing_sentinel",
                "`{path}:DataModelField._type_hint_with_missing_sentinel`; ",
            ),
            Caller(
                "parser/_passes/render_prep.py",
                "_flatten_union_members",
                "`{path}:_flatten_union_members` (`flattened`); ",
            ),
            Caller(
                "types.py",
                "union_members",
                "`{path}:union_members` gives the members of a type that is a union at its top level and ",
            ),
            Caller(
                "types.py",
                "written_union_members",
                (
                    "`{path}:written_union_members` the members of a union as written, with such member "
                    "unions spread (msgspec's plain-union checks, and the nested-union checks of "
                ),
            ),
            Caller("parser/_passes/imports.py", note="`{path}` and "),
            Caller(
                "parser/_passes/_shared.py",
                "_iter_discriminator_data_types",
                "`{path}:_iter_discriminator_data_types`), through ",
            ),
            Caller(
                "types.py",
                "_union_members",
                "`{path}:_union_members` and `_written_union_members`, which the decisions call; ",
            ),
            Caller(
                "parser/_passes/_shared.py",
                "msgspec_union_members",
                (
                    "`{path}:msgspec_union_members` the union a msgspec type writes (its own, or the items of "
                    "a list, set or map), which the msgspec decoding warnings and "
                ),
            ),
            Caller(
                "parser/_str_like_unions.py", note="`{path}` read; a container's item union takes `constructed` from "
            ),
            Caller(
                "types.py",
                "DataType.__init__",
                "`DataType.__init__`, and the None of its items stays inside the container (",
            ),
            Caller(
                "model/_decisions/nullability.py",
                "takes_member_null",
                "`{path}:takes_member_null`: a container is no union; ",
            ),
            Caller(
                "model/_decisions/nullability.py",
                "takes_item_null",
                "`takes_item_null`: its item union takes it, read by the targets through ",
            ),
            Caller(
                "types.py",
                "DataType.items_admit_none",
                "`DataType.items_admit_none`); not yet: msgspec's decode view (",
            ),
            Caller(
                "model/msgspec.py",
                "DataModelField._union_leaves",
                "`{path}:DataModelField._union_leaves`) spreads alias unions by its own rule",
            ),
            Caller("_target_binding.py", "_Projector._structural"),
            Caller("model/msgspec.py", "DataModelField._get_simple_unset_type_hint"),
            Caller("parser/generation.py"),
            Caller("parser/graphql.py"),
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
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_root_type_with_context",
                (
                    "the map positions of `{path}`: the object and typed nullable map rows of the field table "
                    "(`parse_item`), the map branches of `_parse_root_type_with_context`, the dict root of "
                ),
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_object", "`parse_object` ("),
            Caller(
                "parser/_object_maps.py",
                "get_additional_properties_root_field",
                (
                    "`{path}:get_additional_properties_root_field`, whose counts read the object's own "
                    "keywords; where schema validators check the patterns its dict is `dict[<propertyNames "
                    "key or str>, Any]`); the dict is built by the public hooks "
                ),
            ),
            Caller("parser/_object_maps.py", "parse_pattern_properties", "`parse_pattern_properties` and "),
            Caller("parser/_object_maps.py", "parse_property_names", "`parse_property_names` and by "),
            Caller(
                "parser/_object_maps.py", "parse_additional_properties_map", "`parse_additional_properties_map` and "
            ),
            Caller("parser/_object_maps.py", "parse_nullable_map", "`parse_nullable_map` ("),
            Caller(
                "parser/_object_maps.py",
                note="`{path}`); a dict that is the only member of a type array of object and null, built by ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._get_data_type", "`_get_data_type`, is the type itself ("),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._get_type_array_data_type", "`_get_type_array_data_type`); "
            ),
            Caller("parser/_object_maps.py", "legacy_object_maps", "`{path}:legacy_object_maps` (cached as "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._legacy_object_maps",
                (
                    "`JsonSchemaParser._legacy_object_maps`), the only reader of "
                    "`--use-single-dict-for-object-maps`, `--check-pattern-maps-strictly` and "
                    "`--keep-constrained-map-roots-as-classes`, gives the rows of earlier maps they leave out "
                    "(`legacy-map-*`, `legacy-validated-pattern-maps`; the dict root of "
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.parse_object",
                (
                    "`parse_object` takes the class form of `JsonSchemaParser._concrete_root_model_type` "
                    "unless `legacy-map-roots-keep-alias`), and "
                ),
            ),
            Caller(
                "parser/_object_maps.py",
                "typed_nullable_map_value_schema",
                (
                    "`typed_nullable_map_value_schema` the values `--use-typed-nullable-map-values` and "
                    "`--use-typed-map-values-beside-other-types` type; "
                ),
            ),
            Caller(
                "parser/_object_maps.py",
                "object_map_key_type",
                (
                    "`{path}:object_map_key_type` gives the key type of every map position (rows "
                    "`pattern-map`, `property-names-map`, `extra-field`)"
                ),
            ),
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
                "model/base.py",
                "DataModel._field_assignment_facts",
                (
                    "`{path}:DataModel._field_assignment_facts` (the row of the class, or its own hooks when "
                    "it replaces them without naming a row) over "
                ),
            ),
            Caller("model/base.py", "_assignment_inputs", "`_assignment_inputs` and the field hook "),
            Caller(
                "model/base.py",
                "DataModelFieldBase._written_assignment",
                (
                    "`DataModelFieldBase._written_assignment` (overridden by the dataclass, Pydantic "
                    "dataclass and msgspec fields, and by the Pydantic model field for the stripped `None` "
                    "its template keeps for a type rendered with None, `ModelWritten.keeps_none`); readers: "
                    "the L1 construction key, "
                ),
            ),
            Caller(
                "_target_binding.py",
                "_field_facts",
                (
                    "`{path}:_field_facts` (the targets' constructor requiredness and `in_init`, "
                    "`ModelFieldFacts.constructor_required` and `.in_init`), "
                ),
            ),
            Caller(
                "parser/_passes/render_prep.py",
                "fix_constructor_field_ordering",
                "`{path}`: `fix_constructor_field_ordering` and ",
            ),
            Caller(
                "parser/_passes/render_prep.py",
                "fix_tag_opt_out_field_ordering",
                "`fix_tag_opt_out_field_ordering` (after the decision phase), ",
            ),
            Caller(
                "model/base.py", "DataModel.field_binds_class_attribute", "`DataModel.field_binds_class_attribute` (L5 "
            ),
            Caller("parser/_passes/modules.py", "hides_named_type", "`hides_named_type` of "),
            Caller("parser/_passes/modules.py", note="`{path}`, "),
            Caller("model/base.py", "_is_hidden_by_earlier_field", "`_is_hidden_by_earlier_field`), "),
            Caller(
                "parser/_passes/render_prep.py",
                "warn_required_assignments_after_defaults",
                "`warn_required_assignments_after_defaults` (",
            ),
            Caller(
                "parser/_passes/render_prep.py",
                note=(
                    "`{path}`); views: `FIELD_ASSIGNMENT_CHECKER`, `FIELD_DEFAULT_CLASSIFIER`, "
                    "`FIELD_PARTICIPATES_IN_CONSTRUCTOR`, `FIELD_CONSTRUCTION_ORDER_KEY` of the built-in outputs and "
                ),
            ),
            Caller(
                "model/base.py",
                "DataModelFieldBase._get_constructor_default_info",
                (
                    "`DataModelFieldBase._get_constructor_default_info`; `requires_value` readers: the "
                    "`Field(...)`, default and default-factory choices of "
                ),
            ),
            Caller("model/pydantic_base.py", note="`{path}`, "),
            Caller("model/pydantic_v2/dataclass.py", note="`{path}`, "),
            Caller("model/dataclass.py", note="`{path}` and "),
            Caller("model/msgspec.py", note="`{path}`, the nested-factory tests of "),
            Caller("model/base.py", note="`{path}`, "),
            Caller("parser/_passes/render_prep.py", "_applies_default", "`_applies_default` ("),
            Caller("parser/_passes/render_prep.py", note="`{path}`) and the constructor ordering conflicts ("),
            Caller(
                "parser/_passes/_shared.py",
                note="`{path}`); the four model templates (`model/template/`) spell the same test themselves; ",
            ),
            Caller("model/base.py", "_default_state", "`_default_state` readers: "),
            Caller("model/base.py", "_model_written", "`_model_written`, the `field()` items of "),
            Caller("model/dataclass.py", note="`{path}`, the default and default-factory choices of "),
            Caller("model/pydantic_base.py", note="`{path}`, "),
            Caller("model/dataclass.py", note="`{path}` and "),
            Caller("model/msgspec.py", note="`{path}`, the nested-factory tests of "),
            Caller("model/base.py", note="`{path}`, the `MISSING` default of "),
            Caller("model/pydantic_v2/base_model.py", note="`{path}`, "),
            Caller("parser/_passes/render_prep.py", "_applies_default", "`_applies_default` ("),
            Caller("parser/_passes/render_prep.py", note="`{path}`) and "),
            Caller(
                "_target_binding.py",
                "_emitted_default",
                "`{path}:_emitted_default`; `excluded_from_init` readers (a declared `init=False`): ",
            ),
            Caller(
                "model/base.py",
                "_assignment_inputs",
                "`_assignment_inputs`, the constructor participation hooks of the neutral model, ",
            ),
            Caller("model/dataclass.py", note="`{path}` and "),
            Caller(
                "model/pydantic_v2/dataclass.py",
                note="`{path}`, the `field()` items and the inherited `init=False` a required copy keeps (",
            ),
            Caller(
                "model/dataclass.py",
                "DataClass.prepare_required_inherited_field",
                "`DataClass.prepare_required_inherited_field`), which ",
            ),
            Caller(
                "model/dataclass.py",
                "DataClass.restore_required_inherited_field_state",
                (
                    "`DataClass.restore_required_inherited_field_state` removes and tests as it pops it; a "
                    "declared `default_factory` is "
                ),
            ),
            Caller(
                "model/base.py",
                "DataModelFieldBase.has_default_factory",
                "`DataModelFieldBase.has_default_factory`, read by ",
            ),
            Caller(
                "model/base.py", "_model_written", "`_model_written`, the inherited factory a required copy drops ("
            ),
            Caller(
                "model/base.py",
                "DataModel.prepare_required_inherited_field",
                "`DataModel.prepare_required_inherited_field`), the nested-model factory of ",
            ),
            Caller("model/dataclass.py", note="`{path}` and the declared factory of "),
            Caller("model/pydantic_base.py", note="`{path}`"),
            Caller(
                "model/dataclass.py",
                "_has_constructor_default",
                (
                    "; not routed: `{path}:_has_constructor_default` (nested mapping defaults, which skips "
                    "rendering structured values) and the nested-factory metadata "
                    "(`_set_nested_model_default_factory_metadata`)"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "which model or field an option keyed by a class name, `<class>.<field>` or a field name applies to, per "
            "option at the pass that reads it and under the names models have there: the order of the keys "
            "(`<class>.<field>` before `field`), the class part of a key (the pairs it splits into at its dots: row "
            "`every-dot`, `first-dot` for `--type-overrides`), model-level against scoped `--type-overrides` keys, and "
            "which of a model's names the class part is compared with (`class_key` rows `predicted`, `reference-name`, "
            "`original-name`, `class-name`, named where a model is looked up; `model_type_override` rows `class-name`, "
            "read by the removal, the references and the bases alike, and `predicted-class-name` for a model-level "
            "`--type-overrides` key); row `legacy-reparse-for-final-names` keeps the options read while models are "
            "built on the name a model is created under, and parses again with the final names when a yielding name "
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
            Caller(
                "_generation.py",
                "_parse_generation",
                "`{path}:_parse_generation` (the run without the class-name keys); ",
            ),
            Caller(
                "reference.py",
                "ModelResolver._get_model_name_map_value",
                "`{path}`: `ModelResolver._get_model_name_map_value`, ",
            ),
            Caller(
                "reference.py",
                "ModelResolver.apply_model_name_keys",
                "`ModelResolver.apply_model_name_keys`, the allocations and the settle it records; ",
            ),
            Caller(
                "parser/_passes/imports.py",
                "record_generated_class_names",
                "`{path}:record_generated_class_names` (the final names), ",
            ),
            Caller(
                "parser/_passes/imports.py",
                "translate_final_name_keys",
                "`translate_final_name_keys` (the output names keys name, by path); ",
            ),
            Caller(
                "_generation.py",
                "_parse_generation_run",
                "`{path}:_parse_generation_run` (the parse again with them); ",
            ),
            Caller("reference.py", "ModelResolver.class_scope", "`{path}:ModelResolver.class_scope`; "),
            Caller(
                "reference.py",
                "FieldNameResolver.prepare_explicit_field_aliases",
                "`{path}`: `FieldNameResolver.prepare_explicit_field_aliases`, ",
            ),
            Caller(
                "reference.py",
                "FieldNameResolver.get_valid_field_name_and_alias",
                "`FieldNameResolver.get_valid_field_name_and_alias`, ",
            ),
            Caller("reference.py", "ModelResolver.resolve_default_value", "`ModelResolver.resolve_default_value`; "),
            Caller("parser/base.py", "Parser.get_serialization_alias", "`{path}`: `Parser.get_serialization_alias`, "),
            Caller(
                "parser/base.py",
                "Parser._apply_final_class_field_aliases",
                "`Parser._apply_final_class_field_aliases`, ",
            ),
            Caller("parser/base.py", "Parser._resolve_base_class", "`Parser._resolve_base_class`; "),
            Caller("parser/_passes/settle.py", "settle_yielding_names", "`{path}`: `settle_yielding_names`; "),
            Caller(
                "parser/_passes/modules.py", "apply_field_type_overrides", "`{path}`: `apply_field_type_overrides`, "
            ),
            Caller("parser/_passes/modules.py", "remove_overridden_models", "`remove_overridden_models`, "),
            Caller(
                "parser/_passes/modules.py",
                "derived_override_import",
                "`derived_override_import`, the reused tag fields; ",
            ),
            Caller(
                "parser/_passes/_shared.py",
                "_ReuseOptimizationContext.from_type_overrides",
                "`{path}`: `_ReuseOptimizationContext.from_type_overrides`, ",
            ),
            Caller("parser/_passes/_shared.py", "enum_site_override_import", "`enum_site_override_import`; "),
            Caller(
                "parser/_type_overrides.py", "apply_override_to_data_type", "`{path}:apply_override_to_data_type`; "
            ),
            Caller("parser/_passes/plans.py", note="`{path}` (the base layouts); "),
            Caller("parser/_tag_plan.py", note="`{path}` (tag field names); "),
            Caller("parser/avro.py", note="`{path}`; "),
            Caller("parser/graphql.py", note="`{path}`; "),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser.parse_all_parameters",
                "`{path}:OpenAPIParser.parse_all_parameters`; ",
            ),
            Caller("parser/jsonschema.py", note="`{path}` (the root models, `parse_object`, allOf, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._extra_template_data_for_reference",
                "`JsonSchemaParser._extra_template_data_for_reference`); ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "parse_inherited_schema_fields",
                "`{path}:parse_inherited_schema_fields`; ",
            ),
            Caller("parser/_rw_split.py", note="`{path}`; "),
            Caller("model/base.py", "DataModel.__init__", "`{path}:DataModel.__init__` (template data keys); "),
            Caller("model/scalar.py", "_DataTypeScalarBase.__init__", "`{path}:_DataTypeScalarBase.__init__`; "),
            Caller("_target_naming.py", "TargetNames.alias", "`{path}:TargetNames.alias`"),
            Caller("parser/_field_copies.py", "_copy_resolved_inherited_field"),
            Caller("parser/_passes/_shared.py", "site_display_name"),
            Caller("parser/_passes/modules.py", "collapse_site_facts"),
            Caller("parser/base.py", "Parser.__init__"),
            Caller("parser/base.py", "Parser._take_field_aliases"),
            Caller("reference.py", "FieldNameResolver.explicit_field_alias"),
            Caller("reference.py", "ModelResolver.record_model_names"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether a model keeps the keys it does not declare (`extra='allow'`), forbids or ignores them: read from "
            "the template data of the model (`DataModel.extra_template_data`, where the parser stored what the "
            "schema's `additionalProperties` and `unevaluatedProperties` say), where `extra_fields` and "
            "`allow_extra_fields` come before the schema's keywords"
        ),
        homes=(
            Home("model/_decisions/extra_keys.py", "get_config_extra"),
            Home("model/_decisions/extra_keys.py", "keeps_extra_keys"),
        ),
        core="`model/_decisions/extra_keys.py`: `get_config_extra`, `keeps_extra_keys`",
        callers=(
            Caller(
                "model/pydantic_v2/_config.py",
                "build_base_config_parameters",
                "`{path}:build_base_config_parameters` (the `extra` of the config, from the data of the model); ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._settle_python_type_roots",
                (
                    "`{path}:JsonSchemaParser._settle_python_type_roots` (the same data, to leave a model "
                    "that keeps keys as the model it is)"
                ),
            ),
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
            Caller("__main__.py", "_watch_remote_lock_setup", "`{path}`: `_watch_remote_lock_setup`, "),
            Caller("__main__.py", "_recommend_lock_observer", "`_recommend_lock_observer`, "),
            Caller("__main__.py", "_run_jobs", "`_run_jobs`, "),
            Caller("__main__.py", "_run_watched_jobs", "`_run_watched_jobs`, "),
            Caller("__main__.py", "_run_config", "`_run_config` (each calls `_remote_lock_plan`); "),
            Caller("_target_cli.py", "_run", "`{path}`: `_run`; "),
            Caller(
                "_generation.py", "_resolve_generation_remote_lock", "`{path}`: `_resolve_generation_remote_lock`, "
            ),
            Caller(
                "_generation.py", "_prepare_atomic_generation_remote_lock", "`_prepare_atomic_generation_remote_lock`"
            ),
            Caller("_api_generation.py", "_remote_lock"),
            Caller("_facade.py", "generate"),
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
            Caller(
                "_generation.py",
                "_generate_with_atomic_remote_update",
                "`{path}:_generate_with_atomic_remote_update`, ",
            ),
            Caller("__main__.py", "_RemoteLockTransaction", "`{path}:_RemoteLockTransaction`, "),
            Caller("_api_generation.py", "_stage", "`{path}:_stage`, "),
            Caller("remote_lock.py", "RemoteReferenceLock.commit", "`{path}:RemoteReferenceLock.commit`"),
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
            Caller(
                "_generation.py",
                "_generate_with_atomic_remote_update",
                "`{path}:_generate_with_atomic_remote_update`; ",
            ),
            Caller("__main__.py", "_get_job_config", "`{path}`: `_get_job_config`, "),
            Caller("__main__.py", "_single_job_plan", "`_single_job_plan`, "),
            Caller("__main__.py", "_stage_job_plan", "`_stage_job_plan`"),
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
        callers=(
            Caller(
                "_publication.py", "stage_artifact", "`{path}:stage_artifact` (the command line and `generate()`), "
            ),
            Caller("_api_generation.py", "_staging", "`{path}:_staging` (the models and the formatting of a target)"),
            Caller("_publication.py", "publication_anchor"),
        ),
        unrouted=(
            Caller(
                "_api_generation.py",
                "_stage",
                "; left out: `{path}:_stage` (stages in the anchor `publication_anchor` holds) and ",
            ),
            Caller(
                "_target_selection.py", "_render", "`{path}:_render` (a render directory under the working directory)"
            ),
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
        callers=(
            Caller(
                "_publication.py",
                "stage_artifact",
                "`{path}:stage_artifact` (the output and model metadata of the command line and `generate()`), ",
            ),
            Caller(
                "_api_generation.py",
                "_generate_models",
                "`{path}:_generate_models` (the models of a target and their model metadata)",
            ),
        ),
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
            Caller("_api_generation.py", "_Planner.encoding", "`{path}:_Planner.encoding`; "),
            Caller("_target_cli.py", "_target_json", "`{path}`: `_target_json`, "),
            Caller(
                "_target_cli.py",
                "_compare_target",
                "`_compare_target` (the files a directory comparison compares one by one); ",
            ),
            Caller("_target_selection.py", "_render", "`{path}:_render`"),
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
            Caller("format.py", "CodeFormatter.apply_ruff_lint", "`{path}`: `CodeFormatter.apply_ruff_lint`, "),
            Caller("format.py", "CodeFormatter.apply_ruff_formatter", "`CodeFormatter.apply_ruff_formatter`, "),
            Caller(
                "format.py",
                "CodeFormatter.apply_ruff_check_and_format",
                "`CodeFormatter.apply_ruff_check_and_format`, ",
            ),
            Caller("format.py", "CodeFormatter._ruff_check", "`CodeFormatter._ruff_check`, "),
            Caller(
                "format.py", "CodeFormatter._run_ruff_command", "`CodeFormatter._run_ruff_command` (its messages), "
            ),
            Caller("format.py", "_held_as_utf8", "`_held_as_utf8`; "),
            Caller("_api_generation.py", "_Planner.defer", "`{path}:_Planner.defer`"),
        ),
        unrouted=(
            Caller(
                "format.py",
                "_read_by_ruff",
                "; left out: `{path}:_read_by_ruff` (reads `utf-8-sig`, as Ruff skips a byte order mark)",
            ),
        ),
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
            Caller("_generation.py", "_refuse_uncreatable_paths", "`{path}`: `_refuse_uncreatable_paths`, "),
            Caller(
                "_generation.py",
                "chdir",
                "`chdir` (the working directory of a run whose output directory does not exist yet); ",
            ),
            Caller("_publication.py", "publication_anchor", "`{path}`: `publication_anchor`, "),
            Caller("_publication.py", "staging_directory_for", "`staging_directory_for`, "),
            Caller("_publication.py", "_create_target_parent", "`_create_target_parent`; "),
            Caller("remote_lock.py", "_nearest_existing_directory", "`{path}:_nearest_existing_directory`; "),
            Caller("watch_dependencies.py", "_nearest_existing_directory", "`{path}:_nearest_existing_directory`"),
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
            Caller("_publication.py", "_planned_staged_file", "`{path}`: `_planned_staged_file`, "),
            Caller("_publication.py", "_validate_planned_target", "`_validate_planned_target`; "),
            Caller("remote_lock.py", "RemoteReferenceLock.commit", "`{path}:RemoteReferenceLock.commit`; "),
            Caller("watch_dependencies.py", "_path_variants", "`{path}:_path_variants`; "),
            Caller("_api_generation.py", "_Planner.check_collisions", "`{path}`: `_Planner.check_collisions`, "),
            Caller("_api_generation.py", "_stage", "`_stage`, "),
            Caller("_api_generation.py", "_unshared", "`_unshared`; "),
            Caller("_publication.py", "artifact_roots", "`{path}:artifact_roots`; "),
            Caller("_generation.py", "_prepare_directory_input", "`{path}:_prepare_directory_input`"),
        ),
        unrouted=(
            Caller(
                "_target_cli.py",
                "_stage_implementations",
                (
                    "; left out: `{path}:_stage_implementations` (resolves an existing services directory to "
                    "compare it with the output root)"
                ),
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
            Caller(
                "_generation.py",
                "_validate_generation_path_conflicts",
                "`{path}`: `_validate_generation_path_conflicts`, ",
            ),
            Caller("_generation.py", "_prepare_generation_input", "`_prepare_generation_input`; "),
            Caller(
                "__main__.py",
                "_config_artifacts",
                "`{path}`: `_config_artifacts` (the artifacts of the job and lock checks), ",
            ),
            Caller("__main__.py", "_preflight_job_plans", "`_preflight_job_plans` (the job inputs), "),
            Caller("__main__.py", "_validate_staged_job_plans", "`_validate_staged_job_plans`; "),
            Caller("_api_generation.py", "_root_input", "`{path}`: `_root_input`, "),
            Caller("_api_generation.py", "_remote_lock", "`_remote_lock`, "),
            Caller("_api_generation.py", "_Planner", "`_Planner`; "),
            Caller("_publication.py", "staging_directory_for", "`{path}`: `staging_directory_for`, "),
            Caller("_publication.py", "artifact_roots", "`artifact_roots`; "),
            Caller("_lock_plan.py", "remote_lock_plan", "`{path}:remote_lock_plan`; "),
            Caller("watch_dependencies.py", "_path_variants", "`{path}`: `_path_variants`, "),
            Caller("watch_dependencies.py", "_symlink_event_paths", "`_symlink_event_paths`, "),
            Caller("watch_dependencies.py", "_resolved_path", "`_resolved_path`; "),
            Caller("_cli_config.py", note="`{path}` (the path validator of the command-line config); "),
            Caller("_project_config.py", "load_pyproject_config", "`{path}:load_pyproject_config`"),
            Caller("_generation.py", "_refuse_uncreatable_paths"),
            Caller("_lock_plan.py", "_literal_lockfile"),
            Caller("watch_dependencies.py", "WatchDependencies.accepts_event"),
            Caller("watch_dependencies.py", "_watch_roots"),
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
            Caller(
                "_generation.py",
                "_validate_generation_path_conflicts",
                "`{path}:_validate_generation_path_conflicts`; ",
            ),
            Caller(
                "__main__.py",
                "_paths_overlap_or_samefile",
                "`{path}:_paths_overlap_or_samefile` (the job and lock checks); ",
            ),
            Caller("_api_generation.py", "_remote_lock", "`{path}:_remote_lock`; "),
            Caller("_publication.py", "_restore_backup", "`{path}:_restore_backup`; "),
            Caller("watch_dependencies.py", "_logical_working_directory", "`{path}:_logical_working_directory`"),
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
            Caller(
                "__main__.py",
                "_run_config",
                "`{path}`: `_run_config` (the refusal and the single-file switch of `--check`), ",
            ),
            Caller("__main__.py", "_copy_generated_output", "`_copy_generated_output`, "),
            Caller("__main__.py", "_generated_files_from_output", "`_generated_files_from_output`; "),
            Caller("_output_comparison.py", "_compare_directories", "`{path}:_compare_directories`; "),
            Caller("_generation.py", "_write_results_to_output", "`{path}`: `_write_results_to_output`, "),
            Caller("_generation.py", "_generate_with_atomic_remote_update", "`_generate_with_atomic_remote_update`; "),
            Caller("_facade.py", "generate", "`{path}:generate`; "),
            Caller("_publication.py", "StagedArtifact.files", "`{path}:StagedArtifact.files`; "),
            Caller("_api_generation.py", "_staged_models", "`{path}`: `_staged_models`, "),
            Caller("_api_generation.py", "_generate_models", "`_generate_models`"),
            Caller("_generation.py", "_emit_results"),
            Caller("_generation.py", "_refuse_output_layout"),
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
            Caller("model/base.py", "DataModel", "constructs: `_pydantic_constructs` of `{path}:DataModel` and "),
            Caller("model/base.py", "DataModelFieldBase", "`DataModelFieldBase`, "),
            Caller("model/type_alias.py", note="`{path}`, and "),
            Caller("model/pydantic_v2/base_model.py", "DataModelField", "`{path}` (`DataModelField`, "),
            Caller("model/pydantic_v2/base_model.py", "BaseModel", "`BaseModel`, and "),
            Caller("model/pydantic_v2/base_model.py", "_PydanticV2Model", "`_PydanticV2Model` for "),
            Caller(
                "model/pydantic_v2/base_model.py",
                "BaseModel",
                "`BaseModel` and `dataclass.py:DataClass`), whose config keys come from ",
            ),
            Caller(
                "model/pydantic_v2/base_model.py",
                "_PydanticV2Model._rendered_config_items",
                "`_rendered_config_items` (",
            ),
            Caller(
                "model/pydantic_v2/base_model.py",
                "_PydanticV2Model",
                (
                    "`_PydanticV2Model`, `RootModel`), the items the renderer, the imports and the alias "
                    "decisions read too; record: "
                ),
            ),
            Caller(
                "parser/_passes/imports.py",
                "record_pydantic_floor",
                "`{path}:record_pydantic_floor` at the end of L6, into `pydantic_floors_recorded`; statement: ",
            ),
            Caller("_generation.py", "_parse_generation", "`{path}:_parse_generation`, for the parse it keeps"),
            Caller("layer:entrypoint"),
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
            "verbose pattern; `is_portable_pattern`, a pattern it leaves on the default engine, is what the allOf "
            "intersection and the pattern conjunction read); the rows disagree only on a verbose pattern that Rust "
            "accepts; row `legacy-dataclass-overwrites-engine` (a `pydantic_v2.dataclass` replaces an engine its "
            "config names); row `legacy-dataclass-follows-every-reference` (a `pydantic_v2.dataclass` also reads the "
            "patterns of every model its fields reach); a lone surrogate selects the engine only where every other "
            "pattern the config builds holds one too or needs the engine (#6320), otherwise the config keeps the "
            "default engine and warns"
        ),
        homes=(
            Home("_regex_syntax.py", "pattern_engine"),
            Home("_regex_syntax.py", "selects_python_engine"),
            Home("_regex_syntax.py", "is_portable_pattern"),
        ),
        core="`_regex_syntax.py`: `pattern_engine`, `selects_python_engine`, `is_portable_pattern`",
        callers=(
            Caller(
                "model/pydantic_v2/base_model.py",
                "_model_pattern_engine",
                "`{path}`: `_model_pattern_engine` (the string type or `Literal` a field's pattern constrains), ",
            ),
            Caller(
                "model/pydantic_v2/base_model.py",
                "_pattern_needs_holder_engine",
                "`_pattern_needs_holder_engine` (a type-alias root before compiled patterns, read at L1 by ",
            ),
            Caller(
                "parser/_all_of_values.py", "patterns_need_holder_engine", "`{path}:patterns_need_holder_engine`), "
            ),
            Caller(
                "model/pydantic_v2/base_model.py",
                "_select_surrogate_regex_engines",
                (
                    "`_select_surrogate_regex_engines` (the lone surrogates, at render preparation once every "
                    "model is final: the patterns the config of a model builds, of its fields, of the bases "
                    "it inherits and of the type aliases it reaches, and those of the models that take its config); "
                ),
            ),
            Caller(
                "model/runtime_validation.py",
                "_adapter_pattern_engines",
                (
                    "`{path}:_adapter_pattern_engines` (the types of an adapter and the string patterns of "
                    "the aliases they name); "
                ),
            ),
            Caller(
                "model/pydantic_v2/base_model.py",
                "_PydanticV2Model._select_python_regex_engine",
                "`{path}:_PydanticV2Model._select_python_regex_engine` (the config a model or dataclass writes)",
            ),
            Caller("layer:output-model"),
            Caller("layer:parser"),
            Caller("layer:shared-model"),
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
        callers=(
            Caller(
                "parser/_schema_object.py",
                "JsonSchemaObject.read_pattern_as_the_engines_compile_it",
                "`{path}:JsonSchemaObject.read_pattern_as_the_engines_compile_it`, reported by ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._report_parse_diagnostics",
                "`{path}:JsonSchemaParser._report_parse_diagnostics`",
            ),
        ),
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
        callers=(Caller("model/pydantic_v2/types.py", "_get_regex_literal", "`{path}:_get_regex_literal`"),),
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
            Caller(
                "model/pydantic_v2/dataclass.py",
                "DataClass._apply_lookaround_regex_engine",
                (
                    "`BaseModel.refresh_field_config` (called by `BaseModel.__init__`, the pass "
                    "`refresh_field_config` and `type_dict_keys_by_root_types`), "
                    "`_PydanticV2Model.finalize_type_alias_users` (again from the final patterns of every "
                    "BaseModel), `{path}`: `DataClass._apply_lookaround_regex_engine` (lazily, from "
                ),
            ),
            Caller("model/pydantic_v2/dataclass.py", "DataClass.imports", "`imports` and "),
            Caller("model/pydantic_v2/dataclass.py", "DataClass.render", "`render`), "),
            Caller(
                "model/pydantic_v2/dataclass.py",
                "DataClass._config_owner",
                "`DataClass._config_owner` (the first dataclass base whose config it applies), ",
            ),
            Caller(
                "model/pydantic_v2/dataclass.py",
                "DataClass._taken_config",
                "`DataClass._taken_config` (that base's config, which `_select_python_regex_engine` keeps), ",
            ),
            Caller(
                "model/pydantic_v2/dataclass.py",
                "DataClass._store_inherited_configs",
                (
                    "`DataClass._store_inherited_configs` (writes the items a dataclass takes from its first "
                    "base once every config is final), `_PydanticV2Model._store_own_config` (the one writer "
                    "of an item a later step sets: `regex_engine`, `arbitrary_types_allowed`, `extra`); the "
                    "stores of `BaseModel.__init__` and "
                ),
            ),
            Caller(
                "model/pydantic_v2/dataclass.py",
                "DataClass.__init__",
                "`DataClass.__init__`; the readers `_applied_config_items`, `_pydantic_constructs`, ",
            ),
            Caller("model/pydantic_v2/dataclass.py", "DataClass._takes_config_of", "`DataClass._takes_config_of`, "),
            Caller("model/pydantic_v2/dataclass.py", "DataClass._takes_engine_of", "`DataClass._takes_engine_of`, "),
            Caller(
                "model/pydantic_v2/dataclass.py",
                "DataClass._bases_without_inherited_config",
                "`DataClass._bases_without_inherited_config`; ",
            ),
            Caller(
                "model/pydantic_v2/root_model.py",
                "RootModel._decide_config_items",
                (
                    "`{path}`: `RootModel._decide_config_items` stores a root model's items again once its "
                    "literal values and neutral `extra` are final, which no reader before it reads"
                ),
            ),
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
        callers=(
            Caller("_fastapi/source_document.py", note="`{path}` (copies the source as written, #4534)"),
            Caller("_openapi_generation.py", "TargetGenerationSession.asyncapi_attempt"),
        ),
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
        callers=(Caller("_target_documents.py", note="`{path}`"),),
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
            Caller(
                "types.py",
                "_container_name",
                "the class a slot is written as: `{path}` (`_container_name`, the tuple of ",
            ),
            Caller("types.py", "_render_form", "`_render_form`), "),
            Caller("_target_binding.py", "_Projector", "`{path}:_Projector` ("),
            Caller("_target_binding.py", "_Projector._container", "`_container`, which records the slot, "),
            Caller("_target_binding.py", "_Projector._structural", "`_structural`), "),
            Caller(
                "parser/_passes/_shared.py",
                "_set_item_facts",
                "`{path}:_set_item_facts` (whether a set item hashes); the slot of a builtin class: ",
            ),
            Caller("parser/_passes/modules.py", "_is_builtin_type_collision", "`{path}:_is_builtin_type_collision`, "),
            Caller("_target_types.py", note="`{path}` (a container has no lexical kind); every caller asks a kind: "),
            Caller("types.py", "DataType._is_container", "`{path}:DataType._is_container`, "),
            Caller(
                "types.py",
                "DataTypeManager._shape_constraint_keywords",
                "`DataTypeManager._shape_constraint_keywords`, ",
            ),
            Caller("types.py", "_build_type_expr", "`_build_type_expr`; "),
            Caller(
                "model/msgspec.py",
                "DataModelField._shape_meta_keywords",
                "`{path}:DataModelField._shape_meta_keywords`, ",
            ),
            Caller("model/dataclass.py", "_mapping_annotation", "`{path}:_mapping_annotation`, "),
            Caller("model/pydantic_v2/base_model.py", "_value_hash_facts", "`{path}:_value_hash_facts`; "),
            Caller("parser/_sites.py", "position_step", "`{path}:position_step`, "),
            Caller("parser/_value_keywords.py", "dropped_property_counts", "`{path}:dropped_property_counts`, "),
            Caller(
                "parser/_schema_validators.py",
                "get_executable_unique_items_paths",
                "`{path}:get_executable_unique_items_paths`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_root_model_sequence_type",
                "`{path}` (the property counts of a mapping field and root, `_get_root_model_sequence_type`), ",
            ),
            Caller("parser/_passes/modules.py", "collapse_site_facts", "`{path}` (`collapse_site_facts`, "),
            Caller("parser/_passes/modules.py", "root_key_data_type", "`root_key_data_type`), "),
            Caller(
                "parser/_passes/render_prep.py",
                "_is_generic_class_container",
                "`{path}` (`_is_generic_class_container`, ",
            ),
            Caller("parser/_passes/render_prep.py", "collect_set_item_references", "`collect_set_item_references`), "),
            Caller("parser/_passes/_shared.py", "_unique_items_arrays", "`{path}:_unique_items_arrays`, "),
            Caller(
                "parser/base.py",
                "Parser._get_duplicate_root_reference",
                "`{path}:Parser._get_duplicate_root_reference`, ",
            ),
            Caller(
                "model/pydantic_v2/root_model.py",
                "RootModel.finalize_sequence_interface",
                "`{path}:RootModel.finalize_sequence_interface`; ",
            ),
            Caller("_target_binding.py", note="`{path}` (`_ALONE`, "),
            Caller(
                "_target_binding.py", "_Projector._container", "`_Projector._container`); a target's type view through "
            ),
            Caller("_target_types.py", "container_slot", "`{path}:container_slot` ("),
            Caller("_target_types.py", "TypeTables.contained", "`{path}:TypeTables.contained`, "),
            Caller("_client/codec_plan.py", "_Planner.shape", "`{path}:_Planner.shape`, "),
            Caller("_target_types.py", "TypeTables.json_kinds", "`{path}:TypeTables.json_kinds`, "),
            Caller(
                "_target_module.py",
                "TargetModule.generic",
                "`{path}:TargetModule.generic`); the JSON kinds of a class by its name: `CONTAINER_CLASSES` (",
            ),
            Caller(
                "_target_types.py", "_LEAF_KINDS", "`{path}:_LEAF_KINDS`); the key, snapshot and merge of every flag ("
            ),
            Caller("model/_field_imports.py", "data_type_import_key", "`{path}:data_type_import_key`, "),
            Caller(
                "parser/_field_copies.py", note="`{path}`) are other decisions; a kind without a legacy row's slots: "
            ),
            Caller(
                "parser/_value_keywords.py",
                "_carried_constraint_keywords",
                "`{path}` (`_carried_constraint_keywords`, ",
            ),
            Caller("parser/_value_keywords.py", "_enforcing_leaves", "`_enforcing_leaves`), "),
            Caller(
                "parser/_schema_validators.py",
                "data_type_may_accept_array",
                "`{path}` (`data_type_may_accept_array`, the item paths of ",
            ),
            Caller(
                "parser/_schema_validators.py",
                "get_executable_unique_items_paths",
                "`get_executable_unique_items_paths`), ",
            ),
            Caller("parser/jsonschema.py", note="`{path}` (the array of an `allOf` root), "),
            Caller(
                "parser/_passes/modules.py",
                "collapse_site_facts",
                "`{path}:collapse_site_facts` (`holder_has_container`)",
            ),
            Caller("parser/_passes/_shared.py", "_written_hash_slot"),
            Caller("parser/_unique_sets.py", "_ByValue._written_value"),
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
                "types.py",
                "DataTypeManager.copy_data_type",
                (
                    "`{path}:DataTypeManager.copy_data_type` (a leaf prototype takes a node copy, a nested "
                    "one a deep copy), the callers of the overridable "
                ),
            ),
            Caller("parser/base.py", "Parser._copy_model_type", "`{path}:Parser._copy_model_type` hook ("),
            Caller(
                "parser/_passes/modules.py", "collapse_root_models_in_scope", "`{path}:collapse_root_models_in_scope`, "
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._copy_schema_runtime_validation_for_variant",
                "`{path}`: `JsonSchemaParser._copy_schema_runtime_validation_for_variant`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_inherited_field_type",
                "`JsonSchemaParser._get_inherited_field_type`), ",
            ),
            Caller("model/msgspec.py", "DataModelField._copy_data_type", "`{path}:DataModelField._copy_data_type`, "),
            Caller(
                "parser/generation.py",
                "GenerationStore.record_hint_body_types",
                (
                    "`{path}:GenerationStore.record_hint_body_types` (the copies a field keeps of the types "
                    "naming a model that its hint writes from type alias bodies), "
                ),
            ),
            Caller(
                "model/base.py",
                "_alias_values_written",
                (
                    "`{path}:_alias_values_written` (the copy of a field's type that its hint writes, with "
                    "the values of evaluated aliases of other modules in their place)"
                ),
            ),
            Caller("model/base.py", "DataModelFieldBase.copy_owning"),
            Caller("model/pydantic_base.py", "DataModelField._written_type"),
            Caller("parser/_field_copies.py", "_copy_resolved_inherited_field"),
            Caller("parser/_field_copies.py", "_get_inherited_type_modifiers"),
            Caller("parser/_passes/decide.py", "decide"),
            Caller("parser/_passes/modules.py", "replace_merged_unique_list_to_set"),
            Caller("parser/_passes/modules.py", "replace_unhashable_unique_set_to_list"),
            Caller("parser/_passes/modules.py", "root_key_data_type"),
            Caller("parser/_passes/render_prep.py", "defer_recursive_containers"),
            Caller("parser/_passes/render_prep.py", "quote_forward_rule_types"),
            Caller("parser/_type_overrides.py", "_override_node"),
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
                "model/base.py",
                "DataModelFieldBase.copy_deep",
                (
                    "every copy calls the core, `{path}:DataModelFieldBase.copy_deep` (public) directly and "
                    "the others through the overridable `Parser._copy_model_field` hook outside "
                ),
            ),
            Caller(
                "parser/_field_copies.py",
                "_copy_resolved_inherited_field",
                "`{path}`: `{path}:_copy_resolved_inherited_field` (both placeholder kinds), ",
            ),
            Caller(
                "parser/_passes/_shared.py",
                "override_required_field",
                "`{path}:override_required_field` (its plain copy), ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "build_missing_required_field",
                "`{path}:build_missing_required_field`, ",
            ),
            Caller("parser/_passes/plans.py", "flatten_base_layouts", "`{path}:flatten_base_layouts`, "),
            Caller("parser/_passes/render_prep.py", "copy_inherited_conflicts", "`{path}:copy_inherited_conflicts`, "),
            Caller("parser/_rw_split.py", "copy_unregistered_fields", "`{path}`: `copy_unregistered_fields`, "),
            Caller("parser/_rw_split.py", "prepare_rw_model_variant", "`prepare_rw_model_variant`, "),
            Caller(
                "parser/graphql.py",
                "GraphQLParser",
                (
                    "`{path}:GraphQLParser` (inherited typename fields); the target binding records copies "
                    "through the hook ("
                ),
            ),
            Caller(
                "_target_binding.py",
                "_TargetRecording._copy_model_field",
                "`{path}:_TargetRecording._copy_model_field`)",
            ),
        ),
        unrouted=(
            Caller(
                "model/typed_dict.py",
                "TypedDict.all_fields",
                "; not routed: the functional-syntax view of `{path}:TypedDict.all_fields`, and the field ",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser.parse_object_fields",
                "`{path}:OpenAPIParser.parse_object_fields` rebuilds from a field's `__dict__`",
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
        callers=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_object_common_part",
                (
                    "`{path}:JsonSchemaParser._parse_object_common_part` (the object's required names, and a "
                    "property its bases require, which keeps no default beside it), "
                ),
            ),
            Caller(
                "parser/_rw_split.py",
                "collect_inherited_fields_for_request_response",
                "`{path}`: `collect_inherited_fields_for_request_response`, ",
            ),
            Caller(
                "parser/_rw_split.py",
                "get_raw_inherited_fields",
                "`get_raw_inherited_fields` (the inherited fields of the request and response variants), ",
            ),
            Caller(
                "parser/_passes/plans.py",
                "flatten_base_layouts",
                (
                    "`{path}:flatten_base_layouts` (a field a model adopts from a flattened base); a copy "
                    "takes `required` when it is made (`FieldCopyFacts`)"
                ),
            ),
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
            Caller("types.py", "DataType", "every caller calls the core: `{path}:DataType` ("),
            Caller("types.py", "DataType.__init__", "`__init__`, "),
            Caller("types.py", "DataType.replace_reference", "`replace_reference`, "),
            Caller("types.py", "DataType.register_reference", "`register_reference`, "),
            Caller("types.py", "DataType.unregister_reference", "`unregister_reference`), "),
            Caller("parser/_rw_split.py", "unregister_temporary_type", "`{path}:unregister_temporary_type`, "),
            Caller("_target_binding.py", "_Models.lightweight", "`{path}:_Models.lightweight`, "),
            Caller(
                "model/pydantic_v2/base_model.py",
                "BaseModel.create_typed_extra_field",
                "`{path}:BaseModel.create_typed_extra_field`, ",
            ),
            Caller("model/base.py", "DataModel", "`{path}:DataModel` ("),
            Caller("model/base.py", "DataModel.__init__", "`__init__`, "),
            Caller("model/base.py", "DataModel.replace_children_in_models", "`replace_children_in_models`), "),
            Caller(
                "reference.py",
                "Reference.replace_children_references",
                "`{path}:Reference.replace_children_references`, ",
            ),
            Caller("parser/generation.py", "GenerationStore", "`{path}:GenerationStore` ("),
            Caller("parser/generation.py", "GenerationStore._dispose", "`_dispose`, "),
            Caller("parser/generation.py", "GenerationStore.redirect_reference_users", "`redirect_reference_users`, "),
            Caller(
                "parser/generation.py", "GenerationStore.has_users_in_other_modules", "`has_users_in_other_modules`, "
            ),
            Caller(
                "parser/generation.py",
                "GenerationStore.redirect_model_reference_users",
                "`redirect_model_reference_users`, ",
            ),
            Caller("parser/generation.py", "GenerationStore.collapse_root_data_type", "`collapse_root_data_type`, "),
            Caller(
                "parser/generation.py",
                "GenerationStore._replace_data_type_reference",
                "`_replace_data_type_reference`), ",
            ),
            Caller(
                "model/pydantic_v2/types.py",
                "_writes_serialize_as_any",
                (
                    "`{path}:_writes_serialize_as_any` (whether `--use-serialize-as-any` wraps a type naming "
                    "the reference, which "
                ),
            ),
            Caller(
                "model/pydantic_v2/types.py",
                "PydanticV2DataType._should_wrap_with_serialize_as_any",
                "`PydanticV2DataType._should_wrap_with_serialize_as_any` and ",
            ),
            Caller("_target_binding.py", "_Binder.reference", "`{path}:_Binder.reference` ask)"),
            Caller("_target_binding.py", "_Models.free_type"),
            Caller("types.py", "_link_parts"),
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
            Caller(
                "types.py",
                "DataType.walk",
                "every caller calls the core: the walks of a type tree (`{path}`: `DataType.walk`, ",
            ),
            Caller("types.py", "_link_parts", "`_link_parts`; "),
            Caller("_parse_memo.py", "ParseMemo._references", "`{path}:ParseMemo._references`; "),
            Caller("types.py", "_with_type_origin", "`{path}:_with_type_origin`; "),
            Caller("parser/generation.py", "_tree_nodes", "`{path}`: `_tree_nodes`, "),
            Caller(
                "parser/generation.py", "GenerationIndex.inlined_holders_of", "`GenerationIndex.inlined_holders_of`; "
            ),
            Caller(
                "parser/_passes/render_prep.py", "_contains_model_reference", "`{path}`: `_contains_model_reference`, "
            ),
            Caller("parser/_passes/render_prep.py", "_iter_alias_references", "`_iter_alias_references`; "),
            Caller("parser/_passes/modules.py", "_value_positions", "`{path}:_value_positions`; "),
            Caller(
                "parser/_type_overrides.py", "apply_override_to_data_type", "`{path}:apply_override_to_data_type`; "
            ),
            Caller(
                "model/_field_imports.py", "write_pre_render_nullability", "`{path}:write_pre_render_nullability`; "
            ),
            Caller("parser/_held_null.py", "_types", "`{path}:_types`, over the decision's models; "),
            Caller(
                "model/pydantic_base.py",
                "DataModelField._has_anyurl_outside_container",
                "`{path}:DataModelField._has_anyurl_outside_container`), ",
            ),
            Caller("_parse_memo.py", "ParseMemo.bump_node", "`{path}:ParseMemo.bump_node`, "),
            Caller("types.py", "_copy_data_type", "`{path}:_copy_data_type`, "),
            Caller(
                "model/msgspec.py",
                "DataModelField._unconstrained_members",
                "`{path}:DataModelField._unconstrained_members`, ",
            ),
            Caller("model/msgspec.py", "DataModelField._written_type", "`{path}:DataModelField._written_type`, "),
            Caller("model/pydantic_base.py", "DataModelField._written_type", "`{path}:DataModelField._written_type`, "),
            Caller(
                "model/pydantic_v2/base_model.py",
                "BaseModel.create_typed_extra_field",
                "`{path}:BaseModel.create_typed_extra_field`, ",
            ),
            Caller(
                "parser/_passes/_shared.py",
                "_detach_deferred_inherited_field_parents",
                "`{path}:_detach_deferred_inherited_field_parents`, ",
            ),
            Caller(
                "parser/generation.py",
                "GenerationStore._cache_owners_for_data_type",
                "`{path}:GenerationStore._cache_owners_for_data_type`, ",
            ),
            Caller(
                "model/base.py",
                "DataModel.replace_children_in_models",
                "`{path}:DataModel.replace_children_in_models`; the public ",
            ),
            Caller(
                "_internal_utils.py",
                "get_most_of_parent",
                "`{path}:get_most_of_parent` (the nearest holder of a class, re-exported by ",
            ),
            Caller("parser/base.py", note="`{path}`) keeps its own walk"),
            Caller("types.py", "DataType.all_data_types"),
            Caller("types.py", "DataType.all_imports"),
        ),
        unrouted=(
            Caller(
                "parser/generation.py",
                "_walk_tree",
                (
                    "; not this rule: `DataType.all_data_types` (the public postorder a subclass may "
                    "override), `{path}:_walk_tree` (labels the role and position of each child) and "
                    "`DataType.all_imports` (the members only)"
                ),
            ),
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
        callers=(
            Caller(
                "parser/generation.py",
                "GenerationIndexBuilder.build",
                "`GenerationIndexBuilder.build` (every model, with no old ids) and ",
            ),
            Caller(
                "parser/generation.py",
                "GenerationIndexBuilder.update",
                (
                    "`GenerationIndexBuilder.update` (the appended models and the slots of the changed ones, "
                    "whose sites it replaces); only the key order of the base owners differs between the two, "
                    "and nothing reads it"
                ),
            ),
        ),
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
            Caller(
                "model/base.py",
                "_directory_module_name",
                (
                    "every caller calls the core with its row; the parts of a module path: a directory of the "
                    "input that keeps its name (`{path}:_directory_module_name`, the oldest target) and the "
                    "relative imports a module writes ("
                ),
            ),
            Caller(
                "parser/_passes/imports.py",
                "reject_unimportable_imports",
                (
                    "`{path}:reject_unimportable_imports`); untrusted data (template keys and options, "
                    "`--validators` field names and functions, `--additional-imports`, the paths "
                    "`--base-class`, `--base-class-map`, `--class-decorators` and `--type-overrides` name ("
                ),
            ),
            Caller(
                "base_config.py",
                "_NAMED_PATHS",
                "`{path}:_NAMED_PATHS`), `customBasePath`, the type names of template data) goes through ",
            ),
            Caller(
                "python_literal.py",
                "_normalized_safe_python_name",
                (
                    "`{path}:_normalized_safe_python_name` with its target, which reads a `str` past its "
                    "subclass; a check made before the run's target is final (the config validators, "
                ),
            ),
            Caller("validators.py", "ValidatorDefinition", "`{path}:ValidatorDefinition`, "),
            Caller(
                "parser/_schema_object.py",
                "JsonSchemaObject.validate_custom_base_path",
                (
                    "`{path}:JsonSchemaObject.validate_custom_base_path`) refuses only what the newest target "
                    "does not bind, and the run checks again for its target where it writes the name "
                    "(`Parser.__init__`, `Parser._resolve_base_class`, the model's "
                ),
            ),
            Caller("validators.py", "normalize_validators", "`{path}:normalize_validators`), as "),
            Caller("_target_config.py", "TargetConfig", "`{path}:TargetConfig` checks for the newest target and then "),
            Caller(
                "_target_config.py",
                "TargetConfig.check_target",
                (
                    "`check_target`; a model reads its target from `DataModel.target_python_version` (the "
                    "newest by default), which "
                ),
            ),
            Caller(
                "model/base.py",
                "_build_for_target",
                (
                    "`{path}:_build_for_target` sets while the model is constructed, so its constructor's "
                    "decisions read it and no constructor takes an argument for it: the parser builds every "
                    "model through `Parser._new_model`, and a model built from another one takes that one's "
                    "target; the nodes of a Python type expression ("
                ),
            ),
            Caller(
                "_python_type_annotation.py",
                note=(
                    "`{path}`) hold names of the newest target, whichever parser gave them, and a runtime "
                    "class whose name a node refuses is opaque text ("
                ),
            ),
            Caller(
                "_python_type_runtime.py",
                "_runtime_symbol",
                (
                    "`{path}:_runtime_symbol`, which row `legacy-host-identifier-runtime-names` makes read "
                    "the running interpreter's identifiers too); text the running interpreter reads for a "
                    "name does not depend on which characters it knows: the path of a class decorator and the "
                    "decorator the matcher names are read with letters lent for the others ("
                ),
            ),
            Caller("_target_unicode.py", "host_identifiers", "`{path}:host_identifiers`, in "),
            Caller("_python_decorator.py", "python_decorator_path", "`{path}:python_decorator_path` and "),
            Caller(
                "_python_decorator.py",
                "is_named_python_decorator",
                (
                    "`is_named_python_decorator`), and a `--type-overrides` value that is a name or a dotted "
                    "path is read by the target's characters, never by the parser ("
                ),
            ),
            Caller("parser/_type_overrides.py", "_override_expression", "`{path}:_override_expression`, "),
            Caller(
                "base_config.py",
                "_type_override_class_paths",
                "`{path}:_type_override_class_paths`); the field-name resolver's keyword escape (",
            ),
            Caller(
                "reference.py",
                "FieldNameResolver.get_valid_name",
                "`{path}:FieldNameResolver.get_valid_name`) and the decorator matcher's tokens (",
            ),
            Caller(
                "_python_decorator.py", "_parse_direct_target", "`{path}:_parse_direct_target`) are other decisions"
            ),
            Caller("layer:output-model"),
            Caller("layer:reference"),
            Caller("layer:shared"),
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
            Caller(
                "_fastapi/render.py",
                "ServerRenderer.main",
                (
                    "every caller calls the core; the order of the server entrypoint's imports "
                    "(`{path}:ServerRenderer.main`) sorts case-folded and is another decision"
                ),
            ),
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
            Caller(
                "_python_type_import_registry.py",
                "is_python_builtin_type_name",
                "every caller calls the core with its row: `{path}` (`is_python_builtin_type_name`, ",
            ),
            Caller(
                "_python_type_import_registry.py",
                "get_qualified_python_type_import_path",
                "`get_qualified_python_type_import_path`), ",
            ),
            Caller("parser/base.py", "Parser", "`{path}:Parser` (`builtin_names`); "),
            Caller(
                "parser/_passes/imports.py",
                "_alias_builtin_shadowing_module_imports",
                "`{path}` (`_alias_builtin_shadowing_module_imports`, ",
            ),
            Caller(
                "parser/_passes/imports.py",
                "_alias_builtins_hidden_by_submodules",
                "`_alias_builtins_hidden_by_submodules`, ",
            ),
            Caller(
                "parser/_passes/imports.py",
                "_bind_module_field_names",
                "`_bind_module_field_names`, all of the target); ",
            ),
            Caller(
                "reference.py",
                "EnumFieldNameResolver",
                (
                    "`{path}:EnumFieldNameResolver` reads the attributes of its target, or of the oldest "
                    "supported target (`PythonVersionMin`) without one (API only)"
                ),
            ),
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
            Caller(
                "_builtin_formatter.py",
                "_import_category",
                "`{path}:_import_category` (the standard-library import section); ",
            ),
            Caller(
                "parser/_type_overrides.py",
                "bind_python_type",
                (
                    "`{path}:bind_python_type` (a two-part `Literal` value whose first name is such a module "
                    "names one of its symbols, never a member of a class of the same name)"
                ),
            ),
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
            Caller(
                "python_literal.py",
                "represent_python_value",
                "callers of the core: `{path}` (`represent_python_value`, ",
            ),
            Caller("python_literal.py", "represent_untrusted_python_value", "`represent_untrusted_python_value`, "),
            Caller("python_literal.py", "message_repr", "`message_repr`, which the messages of the name checks call: "),
            Caller("validators.py", note="`{path}`, "),
            Caller("parser/_type_overrides.py", note="`{path}`, "),
            Caller("model/base.py", note="`{path}`), the `repr` and `pprint` filters of the model templates ("),
            Caller("model/base.py", note="`{path}`, "),
            Caller("model/_compiled_template_runtime.py", "filter_repr", "`{path}:filter_repr` and "),
            Caller(
                "model/_compiled_template_runtime.py",
                "filter_pprint",
                "`filter_pprint`), the literals the models write themselves (",
            ),
            Caller(
                "model/",
                note=(
                    "`{path}`: validator fields, msgspec tags, discriminators, examples, `extra_items`, "
                    "Literal sources, runtime validation rules, the `deprecated` message), the other messages "
                    "that quote a value and the code that `_client`, `_fastapi` and the other targets write; "
                ),
            ),
            Caller(
                "imports.py",
                note=(
                    "`{path}`, which the literal writer imports, calls `string_repr`; the tool table of a "
                    "client package and the warnings of the operations it leaves out ("
                ),
            ),
            Caller("_client/render.py", "_Tools", "`{path}:_Tools`, "),
            Caller("_client/tools.py", note="`{path}`), and its MCP server module ("),
            Caller("_client/render.py", "_Facades.mcp_server", "`{path}:_Facades.mcp_server`)"),
            Caller("__main__.py", "_run_config"),
            Caller("__main__.py", "_run_jobs_json"),
            Caller("_cli_config.py", "_validate_http_key_value_options"),
            Caller("_document_reader.py", "_array_item"),
            Caller("_document_reader.py", "document_statuses"),
            Caller("_document_reader.py", "string_key"),
            Caller("_openapi_wire_plan.py", "_carrier"),
            Caller("_openapi_wire_plan.py", "_distinct"),
            Caller("_option_names.py", "split_external_ref_mapping"),
            Caller("_option_table.py", "_recommend_mode"),
            Caller("_python_type_annotation.py", "PythonTypeBoundName.__post_init__"),
            Caller("_python_type_annotation.py", "PythonTypeLiteralValue.__post_init__"),
            Caller("_python_type_annotation.py", "PythonTypeMember.__post_init__"),
            Caller("_python_type_annotation.py", "PythonTypeName.__post_init__"),
            Caller("_python_type_annotation.py", "PythonTypeQualifiedName.__post_init__"),
            Caller("_python_type_annotation.py", "PythonTypeRuntimeSymbol.__post_init__"),
            Caller("_python_type_annotation.py", "render_python_type_expr"),
            Caller("_shared_types.py", "InvalidClassNameError.__init__"),
            Caller("_target_binding.py", "_emitted_default"),
            Caller("_target_binding.py", "_frozen_or_source"),
            Caller("_target_binding.py", "_read_required"),
            Caller("_target_contract.py", "scope_problem"),
            Caller("_target_module.py", "TargetModule.argument"),
            Caller("dynamic.py", "_filter_target_models"),
            Caller("dynamic.py", "_normalize_target_model_names"),
            Caller("format.py", "CodeFormatter._load_custom_formatter"),
            Caller("format.py", "_WatchSourceLoader.exec_module"),
            Caller("http.py", "_get_http_stack"),
            Caller("http.py", "_load_http_stack"),
            Caller("json_config.py", "_read_json_or_inline"),
            Caller("layer:entrypoint"),
            Caller("layer:input-model"),
            Caller("layer:parser-passes"),
            Caller("layer:reference"),
            Caller("layer:target"),
            Caller("parser/_all_of_values.py", "conjoined_declarations"),
            Caller("parser/_api_reference.py", "check_pointer_interpretation"),
            Caller("parser/_api_reference.py", "pointer_tokens"),
            Caller("parser/_inherited_schemas.py", "checked_declarations"),
            Caller("parser/_inherited_schemas.py", "merge_properties_with_parent_constraints"),
            Caller("parser/_schema_documents.py", "duplicate_name_location"),
            Caller("parser/_schema_documents.py", "resolve_lenient_resource_ref"),
            Caller("parser/_schema_documents.py", "resolve_schema_resource_ref"),
            Caller("parser/_schema_validators.py", "add_conditional_bounds_validator"),
            Caller("parser/_tag_plan.py", "VariantTags.warning_messages"),
            Caller("parser/_tag_plan.py", "shared_site_names"),
            Caller("parser/_tag_plan.py", "tag_msgspec_unions"),
            Caller("parser/asyncapi.py", "AsyncAPIParser._iter_schema_format_schemas"),
            Caller("parser/asyncapi.py", "_unsupported_schema_format_error"),
            Caller("parser/avro.py", "_AvroSchemaConverter._build_definition"),
            Caller("parser/avro.py", "_AvroSchemaConverter._convert_schema"),
            Caller("parser/avro.py", "_AvroSchemaConverter._convert_schema_dict"),
            Caller("parser/avro.py", "_AvroSchemaConverter._validate_union"),
            Caller("parser/avro.py", "_logical_default_expression"),
            Caller("parser/base.py", "Parser._parse_type_mappings"),
            Caller("parser/base.py", "Parser._refuse_untrusted_code"),
            Caller("parser/base.py", "_format_body_safe"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._enum_positions_outside_const"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._get_ref_body"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_all_of_item"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._report_parse_diagnostics"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._type_imported_references_without_model"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._unescaped_slash_hint"),
            Caller("parser/jsonschema.py", "_get_type"),
            Caller("parser/jsonschema.py", "_shifted_enum_entries_message"),
            Caller("parser/mcp.py", "_tool_validation_error"),
            Caller("parser/openapi.py", "OpenAPIParser._insert_info_version_constant"),
            Caller("parser/protobuf.py", "_ProtoInputPreparer._write_missing_weak_imports"),
            Caller("parser/protobuf.py", "_ProtobufDescriptorConverter._effective_version"),
            Caller("parser/protobuf.py", "_ProtobufDescriptorConverter._map_field_schema"),
            Caller("preset.py", "PresetConfig.__init__"),
            Caller("preset.py", "_coerce_preset_name"),
            Caller("preset.py", "_config_item_to_cli_option"),
            Caller("preset.py", "_ensure_preset_enum_config_value"),
            Caller("preset.py", "_normalize_preset_config_value"),
            Caller("preset.py", "render_presets"),
            Caller("remote_lock.py", "_split_remote_url"),
            Caller("types.py", "DataType._wrap_discriminator_type_hint"),
            Caller("types.py", "_render_apply"),
            Caller("types.py", "_render_form"),
            Caller("util.py", "_construct_yaml_bool_with_warning"),
        ),
        unrouted=(
            Caller(
                "_builtin_line_split.py",
                "_string_split",
                (
                    "; not routed: the builtin formatter (`{path}:_string_split` splits the text of string "
                    "literals that already exist and never writes one), the requirement table's own error ("
                ),
            ),
            Caller(
                "_requirements.py",
                note=(
                    "`{path}`, a leaf that names its ASCII rows), the `AttributeError` of a module "
                    "`__getattr__`, which writes the interpreter's own message and runs while modules import, "
                    "the `repr()` of bytes, which is ASCII, and the keys that compare values only ("
                ),
            ),
            Caller("parser/_all_of_values.py", "schema_signature", "`{path}:schema_signature`, "),
            Caller("parser/avro.py", note="`{path}`, "),
            Caller("_recommend/_signals.py", note="`{path}`)"),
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
        callers=(
            Caller("enums.py", "_pydantic_version_key", "`{path}:_pydantic_version_key`, "),
            Caller("_requirements.py", note="`{path}` (the minimum keys of the rows), "),
            Caller("model/__init__.py", note="`{path}` (`DEFAULT_TARGET_PYTHON_VERSION`), "),
            Caller("_target_unicode.py", note="`{path}` (the identifier rules of the newest target)"),
        ),
    ),
    DecisionHome(
        decision=(
            "the target Python version a generated construct needs, as an option's documentation, a message or an "
            "implied setting names it: the minimum of the construct's row in the requirement table"
        ),
        homes=(Home("_requirements.py", "REQUIREMENTS"),),
        core="`_requirements.py:REQUIREMENTS`",
        callers=(
            Caller(
                "_option_rules.py",
                "OPTION_RELATIONS",
                "`{path}:OPTION_RELATIONS` (the `--keyword-only` and `--use-specialized-enum` relations), ",
            ),
            Caller(
                "base_config.py",
                "implied_target_settings",
                "`{path}:implied_target_settings` (the target a target implies for `StrEnum`), ",
            ),
            Caller(
                "parser/_type_overrides.py",
                "_base_class_refusal",
                "`{path}:_base_class_refusal` (the target that can subclass `typing.Any`)",
            ),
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
            Caller(
                "_target_naming.py",
                "TargetNames.of",
                (
                    "every caller passes its scope's test and its hints, and the target scopes read the "
                    "models' suffix and naming strategy rows (`{path}:TargetNames.of`: the rows of "
                ),
            ),
            Caller("reference.py", "_NAMING_STRATEGIES", "`{path}:_NAMING_STRATEGIES` that "),
            Caller(
                "reference.py",
                "ModelResolver._naming_rows",
                (
                    "`ModelResolver._naming_rows` applies, which say whether a strategy prefixes a held name, "
                    "with which class-name join (the target cases it as a model class name) and by which "
                    "enclosing scopes, and whether it claims declared names first; other names join with "
                    "`_`); the field-name resolver's loop ("
                ),
            ),
            Caller(
                "reference.py",
                "FieldNameResolver.get_valid_name",
                (
                    "`{path}:FieldNameResolver.get_valid_name`) makes a name valid and numbers the name "
                    "before its case is changed"
                ),
            ),
            Caller("_fastapi/routes.py", "route_path"),
            Caller("_fastapi/source_document.py", "SourceDocument.reference"),
            Caller("_naming_hint.py", "numbered_names"),
            Caller("_target_module.py", "TargetModule._claim"),
            Caller("_target_naming.py", "NameScope.claim"),
            Caller("imports.py", "_aliased_name"),
            Caller("input_model.py", "_InputModelDefinitions.name"),
            Caller(
                "model/pydantic_v2/base_model.py", "BaseModel._get_unique_schema_runtime_validation_base_class_name"
            ),
            Caller("parser/_convert_common.py", "_unique_name"),
            Caller("parser/_init_exports.py", "resolve_export_collisions"),
            Caller("parser/_naming.py", "_Allocation.first_free"),
            Caller("parser/_naming.py", "_closure"),
            Caller("parser/_naming.py", "plan_names"),
            Caller("parser/_passes/structure.py", "_hidden_submodule_renames"),
            Caller("parser/_passes/structure.py", "_merged_class_names"),
            Caller("parser/_passes/structure.py", "compute_internal_module_path"),
            Caller("parser/_python_type_imports.py", "_StructuredImportAliasState.unique_alias"),
            Caller("validators.py", "_reserve_validator_name"),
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
            Caller(
                "parser/base.py",
                "title_to_class_name",
                "every caller calls the core with its row: `{path}:title_to_class_name`, ",
            ),
            Caller("parser/_convert_common.py", "_namespace_name", "`{path}:_namespace_name`, "),
            Caller("parser/mcp.py", "_to_definition_name", "`{path}:_to_definition_name`, "),
            Caller("parser/asyncapi.py", "_make_model_name", "`{path}:_make_model_name`, "),
            Caller(
                "_recommend/_rules.py",
                "pascal_case_input_stem",
                "`{path}:pascal_case_input_stem`, the Avro and XML Schema titlers",
            ),
            Caller("layer:parser"),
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
            Caller("parser/jsonschema.py", "JsonSchemaParser", "`{path}:JsonSchemaParser` ("),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_all_of_root_value", "`_parse_all_of_root_value`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_additional_properties_value",
                "`_parse_additional_properties_value`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._build_constrained_type_union",
                "`_build_constrained_type_union`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_array_union_constrained_branch",
                "`_parse_array_union_constrained_branch`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_enum", "`parse_enum`), "),
            Caller(
                "parser/_object_maps.py",
                "get_typed_additional_properties_field",
                "`{path}:get_typed_additional_properties_field`, ",
            ),
            Caller(
                "parser/_schema_validators.py",
                "collect_pattern_property_validators",
                "`{path}:collect_pattern_property_validators`, ",
            ),
            Caller("parser/openapi.py", "OpenAPIParser.parse_responses", "`{path}:OpenAPIParser.parse_responses`, "),
            Caller(
                "parser/_rw_split.py", "get_rw_model_variant_reference", "`{path}:get_rw_model_variant_reference`, "
            ),
            Caller("parser/_union_tags.py", "parse_combined_schema_items", "`{path}:parse_combined_schema_items`"),
            Caller("layer:parser-passes"),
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
            Caller("parser/base.py", "Parser._start_naming_frames", "`{path}:Parser._start_naming_frames` ("),
            Caller("parser/base.py", "Parser._records_naming_claims", "`_records_naming_claims`), "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._model_frame",
                (
                    "`{path}`: the six model builders, whose bodies run in a frame (`_model_frame`), so the "
                    "frames add no call to a nested parse, "
                ),
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_file", "`_parse_file` ("),
            Caller("parser/jsonschema.py", "JsonSchemaParser._detached_naming_frames", "`_detached_naming_frames`), "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._record_schema_location",
                "`JsonSchemaParser._record_schema_location` (",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._is_definition_location", "`_is_definition_location`), "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_rw_model_variant_reference",
                "`JsonSchemaParser._get_rw_model_variant_reference`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_enum", "`parse_enum` ("),
            Caller("parser/jsonschema.py", "JsonSchemaParser._claiming", "`_claiming`); "),
            Caller(
                "parser/_object_maps.py",
                "get_typed_additional_properties_field",
                "`{path}:get_typed_additional_properties_field`, ",
            ),
            Caller("parser/_union_tags.py", "parse_combined_schema_items", "`{path}:parse_combined_schema_items`, "),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_all_of", "`JsonSchemaParser.parse_all_of`, "),
            Caller("reference.py", "ModelResolver", "`{path}:ModelResolver` ("),
            Caller("reference.py", "ModelResolver.add", "`add`, "),
            Caller(
                "reference.py",
                "ModelResolver._add_ref_at",
                "`_add_ref_at`); `tests/checks/model_graph.py:check_model_owners` reads the records",
            ),
            Caller("layer:parser-passes"),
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
            Caller(
                "parser/_passes/naming.py",
                "name_models",
                (
                    "`{path}:name_models` (the claims, the resolver's names as a `Namer`, the renames of "
                    "scheme `plan` and the names a parse again assigns, `planned_names_to_assign`); "
                ),
            ),
            Caller(
                "parser/base.py",
                "_naming_rules_of",
                (
                    "`{path}`: `_naming_rules_of` (a resolver class outside the package that overrides how "
                    "models are named keeps them, with a warning), "
                ),
            ),
            Caller(
                "parser/base.py",
                "_ModelShapeSource.own_class_name",
                "`_ModelShapeSource.own_class_name` (the dedup of one class name renders a model under its base); ",
            ),
            Caller("reference.py", "ModelResolver", "`{path}:ModelResolver` ("),
            Caller("reference.py", "ModelResolver.add", "`add`, "),
            Caller("reference.py", "ModelResolver._add_ref_at", "`_add_ref_at` take `_assigned_names`); "),
            Caller("_generation.py", "_parse_generation", "`{path}:_parse_generation` (the parse again); "),
            Caller(
                "parser/_passes/structure.py",
                "delete_duplicate_models",
                "`{path}`: `delete_duplicate_models` (groups the models of a module by their base), ",
            ),
            Caller(
                "parser/_passes/structure.py",
                "replace_duplicate_name_in_module",
                "`replace_duplicate_name_in_module` (gives the base back); the L1 allocation stays in ",
            ),
            Caller("reference.py", "ModelResolver", "`{path}:ModelResolver` ("),
            Caller("reference.py", "ModelResolver.add", "`add`, "),
            Caller("reference.py", "ModelResolver._add_ref_at", "`_add_ref_at`, "),
            Caller("reference.py", "ModelResolver.get_class_name", "`get_class_name`, "),
            Caller("reference.py", "ModelResolver._get_unique_name", "`_get_unique_name`, "),
            Caller(
                "reference.py",
                "ModelResolver._rename_external_ref_with_same_name",
                "`_rename_external_ref_with_same_name`, ",
            ),
            Caller("reference.py", "ModelResolver._find_parent_reference", "`_find_parent_reference`, "),
            Caller("reference.py", "ModelResolver._is_primary_definition", "`_is_primary_definition`) and "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_all_of_union_model",
                (
                    "`{path}:JsonSchemaParser._parse_all_of_union_model`; `tests/checks/naming.py` replays "
                    "the resolver's naming calls of a parse and requires the names it ends with"
                ),
            ),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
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
            Caller(
                "parser/avro.py",
                "_AvroSchemaConverter._prepare_definition_names",
                (
                    "every converter calls the core with its rows: "
                    "`{path}:_AvroSchemaConverter._prepare_definition_names`, "
                ),
            ),
            Caller(
                "parser/xmlschema.py",
                "_XMLSchemaConverter._prepare_definition_names",
                "`{path}:_XMLSchemaConverter._prepare_definition_names`",
            ),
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
            Caller(
                "parser/avro.py",
                "_logical_default_expression",
                (
                    "Avro's date, time and datetime logical defaults (`{path}:_logical_default_expression`; "
                    "its timedelta defaults import `timedelta` directly), XML Schema's temporal defaults ("
                ),
            ),
            Caller(
                "parser/_xmlschema_literals.py",
                note=(
                    "`{path}`, which reads XML Schema lexical forms with Python's reader), and the JSON text "
                    "of a strict date, time or datetime in a default Pydantic validates ("
                ),
            ),
            Caller("parser/_passes/render_prep.py", "_deserialized_value", "`{path}:_deserialized_value`)"),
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
            Caller(
                "parser/_passes/render_prep.py",
                "deserialize_decimal_default",
                "Decimal defaults (`{path}`: `deserialize_decimal_default`, ",
            ),
            Caller("parser/_passes/render_prep.py", "_deserialized_value", "`_deserialized_value`) and constraints ("),
            Caller(
                "parser/_passes/_shared.py",
                "normalize_default_value_constraints",
                "`{path}:normalize_default_value_constraints`), compiled patterns (",
            ),
            Caller(
                "model/pydantic_v2/base_model.py",
                "_compiled_python_pattern",
                "`{path}:_compiled_python_pattern`); Avro's `Decimal` defaults keep the call as their value (",
            ),
            Caller("parser/avro.py", "_logical_default_expression", "`{path}:_logical_default_expression`)"),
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
            Caller(
                "parser/protobuf.py",
                "_ProtobufDescriptorConverter._parse_default",
                (
                    "the converters' float literals, each with its grammar's non-finite forms: "
                    "`{path}:_ProtobufDescriptorConverter._parse_default`, "
                ),
            ),
            Caller("parser/_xmlschema_literals.py", "_safe_float", "`{path}:_safe_float`"),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_enum"),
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
            Caller(
                "parser/base.py",
                note="every caller calls the core: the module files and the result keys of the parser (`{path}`, ",
            ),
            Caller(
                "parser/_passes/imports.py",
                "render_modules",
                "`{path}:render_modules`), the directories of a model's module path (",
            ),
            Caller("model/base.py", "_directory_module_name", "`{path}:_directory_module_name`), the stdout repair ("),
            Caller("parser/_stdout_repair.py", note="`{path}`), the imported module names ("),
            Caller(
                "parser/_passes/_import_binding.py",
                "reference_import_target",
                "`{path}:reference_import_target`), the `--all-exports-scope` exports (",
            ),
            Caller("parser/_init_exports.py", note="`{path}`), the written submodules of a package ("),
            Caller("parser/_passes/imports.py", note="`{path}`), the packages of the import cycles ("),
            Caller("parser/_passes/_import_edges.py", note="`{path}`) and the targets' result keys ("),
            Caller("_target_binding.py", note="`{path}`); left out: option and config keys and the alias generators"),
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
            Caller("parser/base.py", note="every caller calls the core: the parser's module names (`{path}`, "),
            Caller("parser/_passes/plans.py", note="`{path}`, "),
            Caller("parser/_passes/imports.py", note="`{path}`), the `--all-exports-scope` exports ("),
            Caller("parser/_init_exports.py", note="`{path}`), the written submodules of a package ("),
            Caller(
                "parser/_passes/imports.py",
                "_package_submodule_names",
                "`{path}:_package_submodule_names`), the targets' model imports (",
            ),
            Caller("_openapi_codec_plan.py", "artifact_module", "`{path}:artifact_module`), the dynamic models ("),
            Caller("dynamic.py", note="`{path}`), the import of the generic base class ("),
            Caller(
                "parser/_passes/_import_binding.py",
                "generic_base_class_import",
                (
                    "`{path}:generic_base_class_import`), and the `__init__.py` tests of the target CLI, the "
                    "API generation and the source filter"
                ),
            ),
            Caller("__init__.py"),
            Caller("_source.py", "DirectoryInputFilter.iter_files"),
            Caller("layer:parser-passes"),
            Caller("layer:target"),
        ),
        unrouted=(
            Caller("_shadowed_modules.py", note="; left out: the files on disk beside a written module (`{path}`)"),
        ),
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
            Caller(
                "types.py",
                "DataType.full_name",
                "every caller calls the core: the models a data type names (`{path}:DataType.full_name`, ",
            ),
            Caller(
                "parser/_passes/_shared.py",
                "_get_data_type_target_full_name",
                "`{path}:_get_data_type_target_full_name`), the enum classes of enum member literals (",
            ),
            Caller("parser/_passes/cross_module.py", note="`{path}`), the inner models collapsed roots name ("),
            Caller("parser/_passes/modules.py", note="`{path}`), the released names of an internal module ("),
            Caller("parser/_passes/imports.py", note="`{path}`), the nested models of a dotted class name ("),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.parse_object_fields",
                "`{path}:JsonSchemaParser.parse_object_fields`), the paths of imported types (",
            ),
            Caller("types.py", note="`{path}`, "),
            Caller("parser/_value_keywords.py", note="`{path}`, "),
            Caller("parser/_type_overrides.py", note="`{path}`, "),
            Caller("_target_binding.py", note="`{path}`, "),
            Caller("_client/model_facts.py", note="`{path}`), runtime symbols ("),
            Caller("_python_type_annotation.py", note="`{path}`) and the server packages beside a server package ("),
            Caller("_fastapi/packages.py", note="`{path}`); left out: Avro full names"),
            Caller("parser/_passes/_import_binding.py", "generic_base_class_import"),
            Caller("parser/_passes/_import_binding.py", "reimport_module_references"),
            Caller("parser/_passes/_import_edges.py", "_first_failing_read"),
            Caller("parser/_passes/_import_edges.py", "_import_graph"),
            Caller("parser/_passes/_import_edges.py", "module_import_edges"),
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
        callers=(
            Caller(
                "_python_type_annotation_codec.py",
                "_python_type_expr_from_ast",
                (
                    "the string constants the codec admits only inside a `Literal` "
                    "(`{path}:_python_type_expr_from_ast`); "
                ),
            ),
            Caller("_python_type_annotation.py", "_iter_names", "`{path}`: `_iter_names` (row `all`, the names of "),
            Caller("_python_type_annotation.py", "iter_python_type_expr_names", "`iter_python_type_expr_names`, "),
            Caller(
                "_python_type_annotation.py",
                "iter_python_type_expr_qualified_names",
                "`iter_python_type_expr_qualified_names` and ",
            ),
            Caller(
                "_python_type_annotation.py",
                "iter_python_type_expr_head_names",
                "`iter_python_type_expr_head_names`), ",
            ),
            Caller("_python_type_annotation.py", "rewrite_python_type_expr", "`rewrite_python_type_expr`, "),
            Caller("_python_type_annotation.py", "write_refused_literal_values", "`write_refused_literal_values`, "),
            Caller("_python_type_annotation.py", "bytes_and_str_literal", "`bytes_and_str_literal` and "),
            Caller("_python_type_annotation.py", "literal_values_as_text", "`literal_values_as_text` (row `all`), "),
            Caller("_python_type_annotation.py", "read_literal_enum_members", "`read_literal_enum_members` and "),
            Caller("_python_type_annotation.py", "iter_literal_members", "`iter_literal_members` (row `values`); "),
            Caller("types.py", "DataTypeManager._literal_value_paths", "`{path}:DataTypeManager._literal_value_paths`"),
            Caller("_python_type_annotation.py", "render_python_type_expr"),
            Caller("_python_type_annotation.py", "python_type_expr_arguments"),
        ),
        unrouted=(
            Caller(
                "model/_decisions/nullability.py",
                "written_annotation_null",
                (
                    "; left out: `render_python_type_expr`, which spells each kind; the decisions that read "
                    "some kinds only (`python_type_expr_arguments`, `{path}:written_annotation_null`, "
                ),
            ),
            Caller(
                "model/_decisions/hashability.py",
                "_python_type_hashes",
                (
                    "`{path}:_python_type_hashes`); a `Literal` told by its import "
                    "(`written_annotation_null`) or by its path ("
                ),
            ),
            Caller(
                "types.py",
                "DataTypeManager._annotation_constraint_keywords",
                "`{path}:DataTypeManager._annotation_constraint_keywords`)",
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
            Caller(
                "_python_type_annotation.py",
                "_with_children",
                (
                    "the node of a Python type annotation rebuilt around its rewritten children "
                    "(`{path}:_with_children`), the containers that hold parser-owned runtime expressions, a "
                    "mapping by its keys and values in order ("
                ),
            ),
            Caller("python_literal.py", "rewrite_runtime_expressions", "`{path}`: `rewrite_runtime_expressions`, "),
            Caller(
                "python_literal.py",
                "_rewrite_runtime_mapping",
                (
                    "`_rewrite_runtime_mapping`), the lists and mappings of a parsed JSON value that hold a "
                    "non-finite float ("
                ),
            ),
            Caller(
                "python_literal.py",
                "_safe_non_finite_value",
                "`{path}:_safe_non_finite_value`), the imports a module writes (",
            ),
            Caller(
                "parser/_imports_plan.py",
                "ModuleImportLedger.rendered",
                (
                    "`{path}:ModuleImportLedger.rendered`, which returns the live imports when no entry "
                    "changed) and the nested values of an inherited schema ("
                ),
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "normalize_inherited_nested_schema_value",
                (
                    "`{path}:normalize_inherited_nested_schema_value`), and the containers of a default whose "
                    "strict values are deserialized ("
                ),
            ),
            Caller("parser/_passes/render_prep.py", "_copied_items", "`{path}`: `_copied_items`, "),
            Caller("parser/_passes/render_prep.py", "_copied_mapping", "`_copied_mapping`)"),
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
            Caller(
                "_module_paths.py",
                "is_ancestor_package_reference",
                (
                    "every caller calls the core: the ancestor package imports "
                    "(`{path}:is_ancestor_package_reference`), the forwarders ("
                ),
            ),
            Caller("parser/base.py", note="`{path}`), the import cycles below a package ("),
            Caller("parser/_passes/_import_edges.py", note="`{path}`), the stdout repair ("),
            Caller("parser/_stdout_repair.py", note="`{path}`), the modules a package's `__init__.py` exports ("),
            Caller(
                "parser/_init_exports.py",
                "collect_exports_for_init",
                "`{path}:collect_exports_for_init`) and the submodules a class of a package hides (",
            ),
            Caller(
                "parser/_passes/imports.py",
                "submodules_hidden_by_packages",
                (
                    "`{path}:submodules_hidden_by_packages`); by dotted name: the loaded modules of a watched "
                    "formatter package and the children its refresh loads from source ("
                ),
            ),
            Caller("format.py", "_local_package_modules", "`{path}`: `_local_package_modules`, "),
            Caller("format.py", "_package_modules", "`_package_modules`, "),
            Caller(
                "format.py",
                "_WatchSourceFinder",
                "`_WatchSourceFinder`), the private inflect package a failed import removes (",
            ),
            Caller(
                "reference.py",
                "_import_inflect_without_typeguard_instrumentation",
                (
                    "`{path}:_import_inflect_without_typeguard_instrumentation`), the optional libraries a "
                    "target's imported names need ("
                ),
            ),
            Caller(
                "_target_render.py",
                "model_dependencies",
                "`{path}:model_dependencies`) and the client helper names that collide (",
            ),
            Caller("_client/protocols.py", "_collides", "`{path}:_collides`)"),
            Caller("__init__.py"),
            Caller("layer:parser-passes"),
        ),
        unrouted=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._is_named_schema_definition_path",
                (
                    "; left out: a schema path below a definitions container "
                    "(`{path}:JsonSchemaParser._is_named_schema_definition_path`)"
                ),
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
        callers=(
            Caller(
                "parser/_passes/imports.py",
                "_loaded_modules",
                (
                    "every caller calls the core: the modules the written modules load "
                    "(`{path}:_loaded_modules`, for the imports of a package's `__init__.py` that a loaded "
                    "submodule hides), the refusal of a block written with a part Python cannot import by ("
                ),
            ),
            Caller(
                "parser/_passes/imports.py",
                "reject_unimportable_imports",
                (
                    "`{path}:reject_unimportable_imports`), the refusal of a class named like a module below "
                    "its package, unless the package loads the module first ("
                ),
            ),
            Caller(
                "parser/_passes/imports.py",
                "reject_class_named_like_submodule",
                "`{path}:reject_class_named_like_submodule`, and ",
            ),
            Caller(
                "parser/_passes/imports.py",
                "_class_named_like_submodule",
                (
                    "`_class_named_like_submodule`, which reads a forwarder with the `--all-exports-scope` "
                    "re-exports it does not write, row `legacy-forwarder-export-loads`, and keeps the reading "
                    "of 0.90.0 to 0.100.0 of an ancestor package's imports where the classes do not evaluate "
                    "their annotations as they are defined, row `legacy-running-packages-load`), the import "
                    "of the models of a submodule from the submodule where its package, defining the class or "
                    "forwarding it, loads it before its class, or forwarding it where the refusal above keeps "
                    "the class ("
                ),
            ),
            Caller(
                "parser/_passes/imports.py",
                "submodules_hidden_by_packages",
                (
                    "`{path}:submodules_hidden_by_packages`) and the packages whose `__init__.py` a module "
                    "writes (the aliases of "
                ),
            ),
            Caller("parser/_passes/imports.py", note="`{path}` for the names a package's submodules hide)"),
            Caller("__init__.py"),
        ),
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
        callers=(
            Caller("parser/_passes/structure.py", "_module_merges", "`{path}:_module_merges` (behind "),
            Caller(
                "parser/_passes/structure.py",
                "resolve_circular_imports",
                (
                    "`resolve_circular_imports`), which leaves the stand-ins out, names the `_internal` "
                    "module of each merge and joins each failing cycle to its merges; the imports that passes "
                    "after the merges add (the module of the generic base class, "
                ),
            ),
            Caller(
                "parser/_passes/cross_module.py",
                "apply_generic_base_class",
                "`{path}:apply_generic_base_class`, which picks it by ",
            ),
            Caller(
                "parser/_passes/_import_edges.py",
                "generic_base_class_module",
                "`{path}:generic_base_class_module`, and the models reuse makes canonical, ",
            ),
            Caller(
                "parser/_passes/modules.py",
                note="`{path}`), which no merge reads, are checked on the written modules instead (next row)",
            ),
        ),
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
        callers=(
            Caller(
                "parser/_passes/imports.py",
                "check_import_reads",
                (
                    "`{path}:check_import_reads` (L7, after the last block is written), which reads the "
                    "definition reads from the final facts ("
                ),
            ),
            Caller(
                "parser/_passes/imports.py",
                "_definition_reads",
                "`_definition_reads`) and maps each written module back to the modules of the module structure; ",
            ),
            Caller("parser/_passes/structure.py", "_module_merges", "`{path}:_module_merges` joins the seeded merges"),
        ),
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
            Caller(
                "parser/_passes/render_prep.py",
                "update_type_aliases",
                (
                    "every caller calls the core with its row: the forward references a module quotes "
                    "(`{path}:update_type_aliases`, row `definition`), the models a class body evaluates first ("
                ),
            ),
            Caller(
                "parser/_passes/_shared.py",
                "_sort_models_by_class_body_references",
                "`{path}:_sort_models_by_class_body_references` and the unresolved models of ",
            ),
            Caller(
                "parser/_passes/settle.py", "sort_data_models", "`{path}:sort_data_models`), `--keep-model-order` ("
            ),
            Caller(
                "parser/_passes/modules.py",
                "_keep_model_order_deps",
                "`{path}:_keep_model_order_deps`) and the root models that name themselves (",
            ),
            Caller(
                "parser/_passes/imports.py",
                "reject_alias_cycles_without_schema",
                "`{path}:reject_alias_cycles_without_schema`); not yet: the module merges (",
            ),
            Caller(
                "parser/_passes/_import_edges.py",
                "module_dependency_graph",
                "`{path}:module_dependency_graph`), which read every reference",
            ),
            Caller("parser/_passes/imports.py", "_definition_reads"),
            Caller("parser/_passes/imports.py", "_evaluated_data_types"),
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
            Caller(
                "parser/_init_exports.py",
                "collect_exports_for_init",
                (
                    "every caller calls the core: the exports of an `__init__.py` "
                    "(`{path}:collect_exports_for_init`) and the names of its own models, which they must not take ("
                ),
            ),
            Caller(
                "parser/base.py", note="`{path}`), the modules the import graph of a package's `__init__.py` targets ("
            ),
            Caller(
                "parser/_passes/_import_edges.py",
                "module_import_edges",
                (
                    "`{path}:module_import_edges`: every module the scope reaches, also one whose models are "
                    "all private, for which the `__init__.py` writes no import; the modules the written "
                    "modules load read them, "
                ),
            ),
            Caller(
                "parser/_passes/imports.py",
                "_loaded_modules",
                (
                    "`{path}:_loaded_modules`) and the import cycles of the module merges, through the "
                    "modules a package re-exports ("
                ),
            ),
            Caller("parser/_passes/_import_edges.py", "_failing_import_cycles", "`{path}:_failing_import_cycles`, "),
            Caller(
                "parser/_passes/structure.py",
                "_module_merges",
                "`{path}:_module_merges`, which counts only the modules with a name to export)",
            ),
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
            Caller(
                "parser/_passes/render_prep.py",
                note=(
                    "every caller calls the core: the quoted forward references, rule types and recursive "
                    "containers (`{path}`), the forward enum member literals ("
                ),
            ),
            Caller(
                "parser/_passes/_shared.py",
                "_forward_enum_member_literals",
                (
                    "`{path}:_forward_enum_member_literals`), the forward references, update actions and "
                    "forward RootModel aliases of a module ("
                ),
            ),
            Caller("parser/base.py", note="`{path}`) and the named types a field hides ("),
            Caller("parser/_passes/modules.py", "hides_named_type", "`{path}:hides_named_type`)"),
        ),
        unrouted=(
            Caller(
                "model/pydantic_v2/base_model.py",
                "assigns_forward_reference_field",
                (
                    "; left out: the fields a target before Pydantic 2.11 writes by assignment "
                    "(`{path}:assigns_forward_reference_field`), a public hook that reads the positions by "
                    "path (`_ModelPositions.paths`) and leaves a reference to the model itself out"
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
            Caller(
                "_fastapi/render.py",
                note=(
                    "every caller calls the core: the stubs, the package initializers, the README and the "
                    "next steps of the server renderer (`{path}`) and the services checks of the API generation ("
                ),
            ),
            Caller(
                "_api_generation.py",
                note=(
                    "`{path}`); left out: the module `services.py` inside the server package, which holds the Protocols"
                ),
            ),
            Caller("_fastapi/_compiled_templates/services.py"),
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
            Caller(
                "parser/_schema_graph.py",
                "pointer_ref_spelling",
                (
                    "the readers of a `$ref` fragment: the parser's spelling of a reference keyword "
                    "(`{path}:pointer_ref_spelling`, read by "
                ),
            ),
            Caller(
                "parser/_schema_graph.py",
                "canonical_ref_spelling",
                "`canonical_ref_spelling`, the keywords the schema graph indexes and ",
            ),
            Caller(
                "parser/_schema_documents.py",
                "rewrite_schema_resource_refs",
                "`{path}:rewrite_schema_resource_refs`), ",
            ),
            Caller("parser/_api_reference.py", "pointer_tokens", "`{path}:pointer_tokens` (strict), "),
            Caller(
                "parser/_schema_reading.py", "unescape_json_pointer_segment", "`{path}:unescape_json_pointer_segment`, "
            ),
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser._schema_reference_location",
                "`{path}:ApiOpenAPIParser._schema_reference_location`, ",
            ),
            Caller("_target_binding.py", "_pointer_tokens", "`{path}:_pointer_tokens`, "),
            Caller("_fastapi/source_document.py", "SourceDocument.resolve", "`{path}:SourceDocument.resolve` and "),
            Caller("_recommend/_signals.py", "_local_tokens", "`{path}:_local_tokens`"),
            Caller(
                "parser/base.py",
                "_source_path_from_reference_path",
                (
                    "; left out: a text that is already decoded (`fragment_tokens`: "
                    "`{path}:_source_path_from_reference_path`, "
                ),
            ),
            Caller("_recommend/_metrics.py", "_identity_steps", "`{path}:_identity_steps`)"),
            Caller("_openapi_generation.py", "SourceLease.exists"),
            Caller("_recommend/_signals.py", "_invalid_operations"),
            Caller("_target_binding.py", "_Contracts.handshake_members"),
            Caller("layer:json-schema"),
            Caller("layer:reference"),
            Caller("layer:schema-graph"),
            Caller("layer:target"),
            Caller("parser/_api_reference.py"),
            Caller("parser/_schema_documents.py", "_searched"),
            Caller("parser/_schema_reading.py", "unescaped_slash_pointer"),
            Caller("parser/_schema_refs.py", "_pointer_ref"),
            Caller("parser/_schema_refs.py", "anchor_ref_path"),
            Caller("parser/_schema_refs.py", "iter_referencing_schemas"),
            Caller("parser/asyncapi.py", "_escape_context_path_part"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._pointer_parse_path"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._pointer_path_tokens"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._reference_location"),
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
            Caller("_json_pointer.py", "reference_tokens", "`{path}`: `reference_tokens`, "),
            Caller("_json_pointer.py", "fragment_tokens", "`fragment_tokens` (row `decoded`); "),
            Caller(
                "parser/_api_reference.py", "check_pointer_interpretation", "`{path}:check_pointer_interpretation`; "
            ),
            Caller(
                "parser/_schema_graph.py",
                "pointer_ref_spelling",
                "`{path}:pointer_ref_spelling` (which writes an opening `%2F` of a reference keyword as `/`); ",
            ),
            Caller(
                "reference.py",
                "ModelResolver.resolve_ref",
                ("`{path}:ModelResolver.resolve_ref` (the anchor of a document and the `$id` of the current scope), "),
            ),
            Caller(
                "parser/_schema_reading.py", "_is_plain_name_fragment", "`{path}:_is_plain_name_fragment` (read by "
            ),
            Caller("parser/_schema_documents.py", note="`{path}` and "),
            Caller("parser/_schema_refs.py", note="`{path}`), "),
            Caller(
                "parser/_schema_documents.py", "resolve_schema_resource_ref", "`{path}:resolve_schema_resource_ref`, "
            ),
            Caller("_json_pointer.py", "uri_entry", "`{path}:uri_entry`"),
            Caller("layer:parser"),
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
            Caller("parser/_schema_graph.py", "ResourceRegistry.location", "`{path}:ResourceRegistry.location`, "),
            Caller(
                "_fastapi/source_document.py",
                "SourceDocument.resolve",
                "`{path}:SourceDocument.resolve` (over the registry's URIs the source lease carries)",
            ),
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
            Caller(
                "_client/codec_render.py",
                "_description",
                "the docstring of a client codec (`{path}:_description`), the tool table of a client package (",
            ),
            Caller("_client/render.py", "_Tools", "`{path}`: `_Tools`, "),
            Caller("_client/render.py", "_Facades.tools", "`_Facades.tools`), and its MCP server module ("),
            Caller("_client/render.py", "_Facades.mcp_server", "`{path}:_Facades.mcp_server`)"),
            Caller("_builtin_formatter.py", "_build_builtin_import_block"),
            Caller("_builtin_formatter.py", "_format_alias"),
            Caller("_builtin_formatter.py", "_format_from_import"),
            Caller("_client/codec_render.py", "_Renderer.call"),
            Caller("_client/codec_render.py", "_Renderer.render"),
            Caller("_client/codec_render.py", "_Renderer.shape"),
            Caller("_client/facade.py", "name_set"),
            Caller("_client/render.py", "ClientRenderer.example"),
            Caller("_client/render.py", "ClientRenderer.files"),
            Caller("_client/render.py", "_Argument.key"),
            Caller("_client/render.py", "_CallShape.function"),
            Caller("_client/render.py", "_Facades.auth"),
            Caller("_client/render.py", "_Facades.bodies"),
            Caller("_client/render.py", "_Facades.errors"),
            Caller("_client/render.py", "_Facades.options"),
            Caller("_client/render.py", "_Facades.package"),
            Caller("_client/render.py", "_Facades.protocols"),
            Caller("_client/render.py", "_Facades.resource_package"),
            Caller("_client/render.py", "_Facades.responses"),
            Caller("_client/render.py", "_Facades.types"),
            Caller("_client/render.py", "_Facades.types_package"),
            Caller("_client/render.py", "_Helpers.bindings"),
            Caller("_client/render.py", "_Helpers.cache"),
            Caller("_client/render.py", "_Helpers.cancel"),
            Caller("_client/render.py", "_Helpers.fetch"),
            Caller("_client/render.py", "_Helpers.handle"),
            Caller("_client/render.py", "_Helpers.methods"),
            Caller("_client/render.py", "_Helpers.plan"),
            Caller("_client/render.py", "_Helpers.polling"),
            Caller("_client/render.py", "_Helpers.socket_method"),
            Caller("_client/render.py", "_Helpers.socket_plan"),
            Caller("_client/render.py", "_Helpers.start"),
            Caller("_client/render.py", "_Helpers.stream_methods"),
            Caller("_client/render.py", "_Helpers.stream_plan"),
            Caller("_client/render.py", "_Helpers.upload"),
            Caller("_client/render.py", "_Helpers.upload_methods"),
            Caller("_client/render.py", "_Registry.branches"),
            Caller("_client/render.py", "_Registry.decoder"),
            Caller("_client/render.py", "_Registry.form"),
            Caller("_client/render.py", "_Registry.media"),
            Caller("_client/render.py", "_Registry.module"),
            Caller("_client/render.py", "_Registry.multipart_members"),
            Caller("_client/render.py", "_Registry.operation"),
            Caller("_client/render.py", "_Registry.parts_branch"),
            Caller("_client/render.py", "_Registry.servers"),
            Caller("_client/render.py", "_Resources._create"),
            Caller("_client/render.py", "_Resources._keywords"),
            Caller("_client/render.py", "_Resources.docstring"),
            Caller("_client/render.py", "_Resources.helper_keywords"),
            Caller("_client/render.py", "_Resources.raw_annotation"),
            Caller("_client/render.py", "_Resources.result"),
            Caller("_client/render.py", "_Resources.signature"),
            Caller("_client/render.py", "_Resources.summaries"),
            Caller("_client/render.py", "_Security.source"),
            Caller("_client/render.py", "_Types.header_accessor"),
            Caller("_client/render.py", "_Types.header_branch"),
            Caller("_client/render.py", "_Types.header_entries"),
            Caller("_client/render.py", "_Typing.body_surface"),
            Caller("_client/render.py", "_Typing.spell"),
            Caller("_client/render.py", "_call"),
            Caller("_client/render.py", "_core_call"),
            Caller("_client/render.py", "_literal"),
            Caller("_client/render.py", "_opened"),
            Caller("_client/render.py", "_route"),
            Caller("_client/target.py", "_HelperDigests.spelled"),
            Caller("_client/webhooks.py", "_Webhooks.decoder"),
            Caller("_client/webhooks.py", "_Webhooks.event"),
            Caller("_client/webhooks.py", "_Webhooks.function"),
            Caller("_client/webhooks.py", "_Webhooks.keys"),
            Caller("_client/webhooks.py", "_Webhooks.plan"),
            Caller("_fastapi/render.py", "Module.annotation"),
            Caller("_fastapi/render.py", "Module.constraints"),
            Caller("_fastapi/render.py", "ServerRenderer.application"),
            Caller("_fastapi/render.py", "ServerRenderer.method"),
            Caller("_fastapi/render.py", "ServerRenderer.owned"),
            Caller("_fastapi/render.py", "ServerRenderer.parameter"),
            Caller("_fastapi/render.py", "ServerRenderer.principal"),
            Caller("_fastapi/render.py", "ServerRenderer.readme"),
            Caller("_fastapi/render.py", "ServerRenderer.results"),
            Caller("_fastapi/render.py", "ServerRenderer.route"),
            Caller("_fastapi/render.py", "ServerRenderer.services_module"),
            Caller("_fastapi/render.py", "ServerRenderer.stub"),
            Caller("_fastapi/render.py", "_body_media"),
            Caller("_fastapi/render.py", "_declared"),
            Caller("_fastapi/render.py", "_default"),
            Caller("_fastapi/render.py", "_default_value"),
            Caller("_fastapi/render.py", "_dependency_sequence"),
            Caller("_fastapi/render.py", "_file_part"),
            Caller("_fastapi/render.py", "_native"),
            Caller("_fastapi/render.py", "_parameter_arguments"),
            Caller("_fastapi/render.py", "_raw_path"),
            Caller("_fastapi/render.py", "_registration"),
            Caller("_fastapi/render.py", "_responses_plan"),
            Caller("_fastapi/render.py", "_scheme"),
            Caller("_fastapi/render.py", "_security"),
            Caller("_fastapi/render.py", "_service"),
            Caller("_fastapi/render.py", "_services"),
            Caller("_python_type_annotation.py", "render_python_type_expr"),
            Caller("_regex_syntax.py", "pattern_engine"),
            Caller("_target_binding.py", "_Projector._reference_value"),
            Caller("_target_module.py", "TargetModule.generic"),
            Caller("_target_module.py", "TargetModule.imports"),
            Caller("_target_render.py", "_record_value"),
            Caller("_target_render.py", "member_plan"),
            Caller("_target_render.py", "parameter_plan"),
            Caller("_target_render.py", "runtime_record"),
            Caller("imports.py", "Imports._set_alias"),
            Caller("imports.py", "Imports._storage_key"),
            Caller("imports.py", "Imports.create_line"),
            Caller("model/_decisions/union_assembly.py", "join_union"),
            Caller("model/_render_plan.py", "_field_argument_text"),
            Caller("model/_render_plan.py", "field_call_text"),
            Caller("model/dataclass.py", "_NestedDataclassFactory.__str__"),
            Caller("model/dataclass.py", "_build_nested_dataclass_default_factory"),
            Caller("model/msgspec.py", "DataModelField.annotated"),
            Caller("model/msgspec.py", "_MetaAnnotatedType.type_hint"),
            Caller("model/msgspec.py", "_MetaType.type_hint"),
            Caller("model/msgspec.py", "_StructConversion.__str__"),
            Caller("model/msgspec.py", "_meta_keywords_text"),
            Caller("model/msgspec.py", "_renamed_field_name_refused"),
            Caller("model/pydantic_base.py", "DataModelField._call_arguments"),
            Caller("model/pydantic_base.py", "DataModelField._plan_text"),
            Caller("model/pydantic_base.py", "DataModelField._render_field_call"),
            Caller("model/pydantic_base.py", "DataModelField._rendered_field_values_from_plan"),
            Caller("model/pydantic_base.py", "DataModelField._written_default"),
            Caller("model/pydantic_base.py", "DataModelField.annotated"),
            Caller("model/pydantic_base.py", "DataModelField.type_hint"),
            Caller("model/pydantic_v2/base_model.py", "DataModelField._put_validation_aliases"),
            Caller("model/pydantic_v2/base_model.py", "_compiled_python_pattern"),
            Caller("model/pydantic_v2/base_model.py", "_holds_lone_surrogate"),
            Caller("model/pydantic_v2/root_model.py", "RootModel._set_sequence_template_data"),
            Caller("model/pydantic_v2/root_model.py", "RootModel.finalize_sequence_interface"),
            Caller("model/pydantic_v2/types.py", "AnnotatedConstraintDataType.type_hint"),
            Caller("model/pydantic_v2/types.py", "AnnotatedStringDataType.type_hint"),
            Caller("model/pydantic_v2/types.py", "EncodedTextDataType.type_hint"),
            Caller("model/pydantic_v2/types.py", "PydanticV2DataType._get_wrapped_alias_type_hint"),
            Caller("model/pydantic_v2/types.py", "PydanticV2DataType._get_wrapped_reference_type_hint"),
            Caller("model/pydantic_v2/types.py", "PydanticV2DataType._wrap_discriminator_type_hint"),
            Caller("model/pydantic_v2/types.py", "_RuntimeAnnotatedDataType._annotated"),
            Caller("model/runtime_validation.py", "alias_keeps_string_pattern"),
            Caller("model/typed_dict.py", "DataModelField.type_hint"),
            Caller("model/typed_dict.py", "TypedDict._set_typed_dict_kwargs"),
            Caller("model/union.py", "_DataTypeUnionBase.__init__"),
            Caller("parser/_passes/imports.py", "_lone_surrogate_held"),
            Caller("parser/_xmlschema_literals.py", "_safe_day_time_duration_expression"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._apply_root_model_sequence_interface"),
            Caller("python_literal.py", "PythonRuntimeExpression.from_import_call"),
            Caller("python_literal.py", "_isoformat_expression"),
            Caller("python_literal.py", "_represent_container"),
            Caller("types.py", "DataType._wrap_discriminator_type_hint"),
            Caller("types.py", "_remove_none_from_union"),
            Caller("types.py", "_render_apply"),
            Caller("types.py", "_render_form"),
            Caller("types.py", "get_optional_type"),
        ),
    ),
    DecisionHome(
        decision="the line endings of a text read as Python's universal newlines read a file: CRLF and a lone CR as LF",
        homes=(Home("_python_syntax.py", "normalize_newlines"),),
        core="`_python_syntax.py:normalize_newlines`",
        callers=(
            Caller("_python_syntax.py", "comment_safe", "`{path}:comment_safe`; "),
            Caller("_generation.py", "_is_comment_only_source", "`{path}`: `_is_comment_only_source`, "),
            Caller(
                "_generation.py",
                "_prepare_directory_input",
                "`_prepare_directory_input` (the headers that mark a generated file); ",
            ),
            Caller("_source.py", "DirectoryInputFilter.iter_files", "`{path}:DirectoryInputFilter.iter_files`; "),
            Caller("parser/base.py", "Source.from_path", "`{path}:Source.from_path`; "),
            Caller(
                "_output_comparison.py",
                "_read_existing_output",
                "`{path}:_read_existing_output` and the generated files `--check` compares; ",
            ),
            Caller("_api_generation.py", "_normalized", "`{path}:_normalized` (then one final newline); "),
            Caller("_builtin_formatter.py", "_split_python_lines", "`{path}:_split_python_lines`"),
            Caller("layer:entrypoint"),
            Caller("layer:shared"),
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
            Caller(
                "_generation.py",
                "_build_file_header_parts",
                (
                    "the file header of a run without a pinned timestamp (`{path}:_build_file_header_parts`), "
                    "a target run, which pins one before it generates its models ("
                ),
            ),
            Caller(
                "_api_generation.py",
                "plan_target",
                (
                    "`{path}:plan_target`; each later target of a batch takes the first one's), and the two "
                    "runs of `--diff-against`, which pin one for both ("
                ),
            ),
            Caller("__main__.py", "_run_config", "`{path}:_run_config`)"),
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
            Caller(
                "parser/_schema_reading.py",
                "_get_model_by_decoded_path",
                (
                    "the walks that read through it: `{path}:_get_model_by_decoded_path` (the parser's: `{}` "
                    "or the missing sentinel, also for a walk through a scalar) and "
                ),
            ),
            Caller("parser/_schema_reading.py", "_split_json_pointer", "`_split_json_pointer`; "),
            Caller("_openapi_generation.py", "SourceLease.exists", "`{path}:SourceLease.exists`, the schema sites of "),
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser._located_site",
                "`{path}:ApiOpenAPIParser._located_site`, the ",
            ),
            Caller("_target_binding.py", "_Documents.borrow", "`borrow` reader of "),
            Caller("_target_binding.py", note="`{path}`, "),
            Caller("_fastapi/source_document.py", note="`{path}`, "),
            Caller("_recommend/_signals.py", "_resolve_local", "`{path}:_resolve_local`"),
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
            Caller(
                "_source.py",
                "_load_pyyaml",
                (
                    "`{path}`: `_load_pyyaml` and the parsed-source cache (the reading in its key, the count "
                    "in its value); "
                ),
            ),
            Caller("_generation.py", "_run_generation_with_metadata", "`{path}`: `_run_generation_with_metadata` and "),
            Caller("_generation.py", "_collect_model_metadata", "`_collect_model_metadata` (the run's reading), "),
            Caller(
                "_generation.py",
                "_parse_yaml_numbers_again",
                "`_parse_yaml_numbers_again` (the read-again, a first parse of the run through ",
            ),
            Caller(
                "_generation.py", "_parse_first", "`_parse_first`, whose warnings show only where it succeeds) and "
            ),
            Caller("_generation.py", "_parse_again", "`_parse_again` (the reading of each parse again); "),
            Caller("parser/base.py", "Parser.parse", "`{path}:Parser.parse` (the option for a parser used alone)"),
            Caller("_generation.py", "_yaml_numbers_reading"),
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
            Caller("parser/jsonschema.py", "JsonSchemaParser", "`{path}:JsonSchemaParser`: "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_pointer_target", "`_parse_pointer_target` (for "),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_json_pointer", "`parse_json_pointer` and "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_base_stand_in", "`_parse_base_stand_in`), "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_pointer_ref", "`_parse_pointer_ref` (for "),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._parse_reserved_targets", "`_parse_reserved_targets`) and "
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_file",
                "`_parse_file` (the reference tokens of `_split_json_pointer`, as written), ",
            ),
            Caller(
                "parser/asyncapi.py",
                "AsyncAPIParser._resolve_asyncapi_ref",
                "`{path}:AsyncAPIParser._resolve_asyncapi_ref` (the decoded tokens)",
            ),
        ),
        unrouted=(
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._definition_entry_prefixes",
                (
                    "; left out: the paths a parser builds for a container it names itself (`{path}`: "
                    "`OpenAPIParser._definition_entry_prefixes`, "
                ),
            ),
            Caller("parser/openapi.py", "OpenAPIParser._process_path_items", "`_process_path_items`; "),
            Caller(
                "parser/asyncapi.py",
                "AsyncAPIParser._iter_converted_schema_schemas",
                "`{path}`: `_iter_converted_schema_schemas`, ",
            ),
            Caller(
                "parser/asyncapi.py",
                "AsyncAPIParser._iter_asyncapi_schemas",
                "`_iter_asyncapi_schemas`) and the `#` path of ",
            ),
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser.parse_json_pointer",
                "`{path}:ApiOpenAPIParser.parse_json_pointer`",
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
            Caller("_target_binding.py", note="the readers of loaded documents: `{path}`, "),
            Caller("_fastapi/source_document.py", note="`{path}`, "),
            Caller("_fastapi/plan.py", "_member", "`{path}:_member`, "),
            Caller("_recommend/_signals.py", note="`{path}` (the schema signals), "),
            Caller("_recommend/_metrics.py", "_component_names", "`{path}:_component_names` (the trial vocabulary), "),
            Caller("parser/_value_keywords.py", "_validation_keywords", "`{path}:_validation_keywords`, "),
            Caller("parser/asyncapi.py", "_iter_mapping_items", "`{path}`: `_iter_mapping_items` and "),
            Caller(
                "parser/asyncapi.py",
                "AsyncAPIParser._iter_asyncapi_schemas",
                "`AsyncAPIParser._iter_asyncapi_schemas`, ",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._collect_discriminator_document",
                "`{path}:OpenAPIParser._collect_discriminator_document`, ",
            ),
            Caller(
                "_asyncapi_connections.py",
                note="`{path}` (the channels, servers, bindings and messages of an AsyncAPI document), ",
            ),
            Caller("model/msgspec.py", "_user_struct_options", "`{path}:_user_struct_options` and "),
            Caller(
                "model/pydantic_v2/base_model.py",
                "_config_dict_items",
                "`{path}:_config_dict_items` (template data) and ",
            ),
            Caller("remote_lock.py", "_read_entries", "`{path}:_read_entries`; "),
            Caller(
                "parser/_passes/modules.py",
                "collapse_root_models_in_scope",
                (
                    "`{path}:collapse_root_models_in_scope` keeps its own guard while routing it would move "
                    "the line a warning of its file names"
                ),
            ),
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
            Caller(
                "parser/_rw_split.py", "get_rw_model_variant_reference", "`{path}:get_rw_model_variant_reference`, "
            ),
            Caller("_target_binding.py", "_Binder._variant", "`{path}:_Binder._variant`, "),
            Caller(
                "_target_binding.py",
                "_TargetRecording._create_variant_model",
                (
                    "`_TargetRecording._create_variant_model` (the split's left-out fields by the variant's "
                    "key); readers "
                ),
            ),
            Caller("reference.py", "_source_path", "`{path}:_source_path` ("),
            Caller("_target_binding.py", "_Binder.source", "`_Binder.source`, "),
            Caller("parser/_passes/_shared.py", "_get_schema_path", "`{path}:_get_schema_path`), "),
            Caller("parser/_rw_split.py", "ref_schema_generates_variant", "`{path}:ref_schema_generates_variant`, "),
            Caller(
                "parser/_rw_split.py",
                "request_response_ref_schema_generates_variant",
                "`request_response_ref_schema_generates_variant`, ",
            ),
            Caller("_target_binding.py", "_Models.__init__", "`{path}:_Models.__init__`, "),
            Caller("_target_binding.py", "_Models.variant_direction", "`_Models.variant_direction`; the flag: "),
            Caller("parser/_rw_split.py", "_rw_facts_need_variant", "`{path}:_rw_facts_need_variant`, "),
            Caller("parser/_rw_split.py", "_rw_variant_fields", "`_rw_variant_fields` ("),
            Caller("parser/_rw_split.py", "create_request_response_models", "`create_request_response_models`), "),
            Caller(
                "_target_binding.py",
                "_Models.variant_exclusions",
                "`{path}:_Models.variant_exclusions` (the name of what the split left out), ",
            ),
            Caller("_client/fields.py", "_Fields.model", "`{path}:_Fields.model` (request), "),
            Caller("_client/plan.py", "Planner._received", "`{path}:Planner._received` (response)"),
            Caller("parser/base.py", "Parser._numbered_rw_variant_name"),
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
            Caller(
                "parser/_inherited_schemas.py", note="every caller calls the core: the raw-schema readers of `{path}`, "
            ),
            Caller("parser/_rw_split.py", note="`{path}` and "),
            Caller("parser/_all_of_values.py", note="`{path}`, the inline variants of "),
            Caller("parser/_tag_plan.py", note="`{path}`, "),
            Caller("parser/_api_reference.py", "ApiModelResolver", "`{path}:ApiModelResolver`, "),
            Caller("reference.py", "ModelResolver.resolve_ref", "`{path}:ModelResolver.resolve_ref`, "),
            Caller(
                "_target_binding.py",
                "_SchemaUses.schema_uses",
                "`{path}:_SchemaUses.schema_uses`, and the identity steps of ",
            ),
            Caller("_recommend/_metrics.py", note="`{path}` (keywords of word characters only)"),
            Caller("dynamic.py", "_models_by_source_ref"),
            Caller("parser/_api_reference.py", "canonical_path"),
            Caller("parser/_passes/_shared.py", "get_special_path"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._imports_type_reference"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._union_model_declarations"),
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
            Caller(
                "_target_binding.py",
                "_Contracts.operation",
                (
                    "`{path}:_Contracts.operation` (the responses an operation declares, by `response_key`; "
                    "two keys of one response key, such as `2XX` and `2xx`, are an error: "
                ),
            ),
            Caller("_document_reader.py", "document_statuses", "`{path}:document_statuses`), "),
            Caller("_client/naming.py", "token", "`{path}:token` (a setting value of any type), "),
            Caller(
                "_target_operations.py", "response_bodyless", "`{path}:response_bodyless` (a declared response's key), "
            ),
            Caller(
                "_client/caching.py",
                "_Caches.responses",
                "`{path}:_Caches.responses` (the response a cacheable status selects: ",
            ),
            Caller(
                "_client/plan.py",
                "success_response",
                (
                    "`{path}:success_response`; a status that carries no content, such as a 204 a `2XX` "
                    "selects, is refused: `bodyless`), "
                ),
            ),
            Caller("_client/plan.py", "Planner.response", "`{path}:Planner.response` and "),
            Caller("_fastapi/plan.py", "Planner.response", "`{path}:Planner.response`, "),
            Caller("_fastapi/plan.py", "_primary", "`_primary` (the answers of "),
            Caller("_target_operations.py", "response_bodyless", "`response_bodyless`)"),
            Caller("_client/plan.py", "_error"),
            Caller("_client/plan.py", "_success"),
            Caller("_fastapi/plan.py", "Planner.primary"),
            Caller("_fastapi/plan.py", "_registration"),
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
            Caller(
                "_runtime/protocols/streams.py",
                "_Events._decoded",
                "the sites that raise their own errors from the condition: `{path}:_Events._decoded`, ",
            ),
            Caller("_runtime/protocols/websocket.py", "_Sockets._message", "`{path}:_Sockets._message`, "),
            Caller("_runtime/protocols/webhook_events.py", "EventDecoder.decode", "`{path}:EventDecoder.decode`"),
            Caller("_runtime/client/multipart_responses.py", "_decoded"),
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
            Caller(
                "_runtime/protocols/records.py",
                "plain_copy",
                (
                    "the sites that read them: the stdlib codecs' `decode` (`model_codecs/stdlib.py.jinja2`), "
                    "`{path}:plain_copy`, "
                ),
            ),
            Caller("_runtime/protocols/webhook_events.py", "_parsed", "`{path}:_parsed`, "),
            Caller("_runtime/protocols/streams.py", "_json", "`{path}:_json`, "),
            Caller("_runtime/protocols/pagination.py", "_exact", "`{path}:_exact`, "),
            Caller("_runtime/client/operations.py", "ParameterSpec.restored", "`{path}`: `ParameterSpec.restored`, "),
            Caller("_runtime/client/operations.py", "BodyMedia.restored", "`BodyMedia.restored`; "),
            Caller("_runtime/server/responses.py", "_content", "`{path}:_content`; "),
            Caller("_runtime/protocols/pagination.py", "_integer", "`{path}`: `_integer`, "),
            Caller("_runtime/protocols/pagination.py", "_restored", "`_restored`, "),
            Caller("_runtime/protocols/resume.py", "state_count", "`{path}:state_count`, "),
            Caller("_runtime/protocols/sources.py", "_count", "`{path}:_count`, "),
            Caller("_runtime/protocols/uploads.py", "_Upload._offered", "`{path}:_Upload._offered`, "),
            Caller("_runtime/protocols/caches.py", note="`{path}`, "),
            Caller("_runtime/client/timing.py", "usable_seconds", "`{path}:usable_seconds`, "),
            Caller("_runtime/client/tools.py", "_body", "`{path}`: `_body`, "),
            Caller("_runtime/client/tools.py", "_dumped", "`_dumped`, "),
            Caller("_runtime/client/tool_server.py", "_result", "`{path}:_result` (the text of a tool's MCP result)"),
            Caller("_runtime/client/multipart_responses.py", "_part_value"),
            Caller("_runtime/client/raw.py", "_Raw._json"),
            Caller("_runtime/model_codecs/parameters.py", "_content"),
            Caller("_runtime/model_codecs/stdlib_dataclasses.py", "DataclassCodec.decode"),
            Caller("_runtime/model_codecs/stdlib_typeddicts.py", "TypedDictCodec.decode"),
            Caller("_runtime/protocols/cache.py", "_Fetch.keyed"),
            Caller("_runtime/protocols/pagination.py", "_Walk.follow"),
            Caller("_runtime/protocols/pagination.py", "_Walk.record"),
            Caller("_runtime/protocols/pagination.py", "_end_digests"),
            Caller("_runtime/protocols/pagination.py", "_ended"),
            Caller("_runtime/protocols/polling.py", "PollingPlan.__post_init__"),
            Caller("_runtime/protocols/polling.py", "_Operation._polled"),
            Caller("_runtime/protocols/routes.py", "route"),
            Caller("_runtime/protocols/streams.py", "_Events._dispatched"),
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
        callers=(
            Caller("_runtime/client/operations.py", "_pairs", "`{path}:_pairs`, "),
            Caller("_runtime/model_codecs/media.py", "decode_form", "`{path}:decode_form`; "),
            Caller("_runtime/client/multipart_responses.py", "_part_value", "`{path}`: `_part_value`, "),
            Caller(
                "_runtime/client/multipart_responses.py",
                "_part_text",
                "`_part_text` (a part's text failure as the body's), ",
            ),
            Caller("_runtime/client/multipart_responses.py", "_decoded", "`_decoded`"),
        ),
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
            Caller("_runtime/model_codecs/msgspec_structs.py", "_decoder", "`{path}:_decoder`, "),
            Caller("_runtime/model_codecs/pydantic_adapters.py", "adapter", "`{path}:adapter`, "),
            Caller("_runtime/model_codecs/pydantic_extras.py", "extras_serializer", "`{path}:extras_serializer`, "),
            Caller("_runtime/client/body_sources.py", "BodyBindings.bind", "`{path}:BodyBindings.bind`, "),
            Caller("_runtime/client/client.py", "Core._base", "`{path}:Core._base`"),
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
            Caller(
                "_runtime/model_codecs/msgspec_structs.py",
                "MsgspecCodec",
                "the codec classes that build on them: `{path}:MsgspecCodec`, ",
            ),
            Caller(
                "_runtime/model_codecs/pydantic_adapters.py",
                "AdapterCodec",
                "`{path}:AdapterCodec`, the stdlib codecs of `_runtime/model_codecs/stdlib.py.jinja2`",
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
            Caller(
                "parser/openapi.py",
                "_parameter_identity",
                "`{path}:_parameter_identity`, which the paths scope's walk (",
            ),
            Caller(
                "parser/openapi.py", "OpenAPIParser._process_path_items", "`OpenAPIParser._process_path_items`) and "
            ),
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser._parameter_declarations",
                (
                    "`{path}:ApiOpenAPIParser._parameter_declarations` identify a parameter by (its record "
                    "keeps the name first); "
                ),
            ),
            Caller("_openapi_wire_plan.py", "_claimed", "`{path}`: `_claimed`, "),
            Caller("_openapi_wire_plan.py", "parameter_collisions", "`parameter_collisions`, "),
            Caller("_openapi_wire_plan.py", "_parameters", "`_parameters`, "),
            Caller("_openapi_wire_plan.py", "_parameter", "`_parameter`; "),
            Caller("_client/security.py", "SecurityPlanner.binding", "`{path}`: `SecurityPlanner.binding` and "),
            Caller("_client/security.py", "_scheme", "`_scheme`, "),
            Caller("_client/protocol_plan.py", "_target_problem", "`{path}:_target_problem`, "),
            Caller("_client/plan.py", "Planner._idempotency_header", "`{path}:Planner._idempotency_header` and "),
            Caller("_client/plan.py", "Planner.parameters", "`Planner.parameters`, "),
            Caller("_client/pagination.py", "_target_key", "`{path}:_target_key` and the helper planners; "),
            Caller("_fastapi/plan.py", "Planner.parameter", "`{path}`: `Planner.parameter` and "),
            Caller("_fastapi/plan.py", "_scheme", "`_scheme`; "),
            Caller("_openapi_wire_plan.py", "auth_names", "`{path}:auth_names`; "),
            Caller(
                "_target_operations.py",
                "placeholder_problems",
                "`{path}:placeholder_problems`; the `parameter_names` settings: ",
            ),
            Caller("_client/config.py", "_parameter_name", "`{path}:_parameter_name`, "),
            Caller("_fastapi/config.py", "_parameter_key", "`{path}:_parameter_key`; "),
            Caller(
                "_runtime/protocols/",
                note=(
                    "`{path}`: `writes.position`, `writes.targeted`, `pagination._started`, "
                    "`uploads.UploadPlan.__post_init__`"
                ),
            ),
            Caller("_client/pagination.py", "_Pages.accepted"),
            Caller("_client/polling.py", "_Polls.required"),
            Caller("_client/streams.py", "_cursor"),
            Caller("_client/uploads.py", "_parameter"),
            Caller("_openapi_wire_plan.py", "_credentialed"),
            Caller("_runtime/client/client.py", "_given"),
            Caller("_runtime/client/positions.py", "unfilled"),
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
            "slash, by `fnmatch.fnmatch`), which entries of an operation's Responses Object are responses (its status "
            "codes and `default`; an `x-` extension that holds no object is none, and row "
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
            Home("_openapi_paths.py", "rooted_path"),
            Home("_openapi_paths.py", "effective_parameters"),
            Home("_openapi_paths.py", "inherited_security"),
            Home("_openapi_paths.py", "effective_operation"),
        ),
        core=(
            "`_openapi_paths.py`: `PATH_ITEM_METHODS`, `OPERATION_METHODS`, `QUERY_METHOD`, `ADDITIONAL_OPERATIONS`, "
            "`FIXED_HTTP_METHODS`, `PATHS_PARAMETERS`, `path_item_operations`, `holds_path_item`, "
            "`operation_responses`, `path_selected`, `rooted_path`, `effective_parameters`, `inherited_security`, "
            "`effective_operation`"
        ),
        callers=(
            Caller(
                "parser/openapi.py",
                note=(
                    "every caller reads or calls the core: `{path}` (`OPERATION_NAMES`, the public list of "
                    "`OPERATION_METHODS`, which both walks read; "
                ),
            ),
            Caller("parser/openapi.py", "OpenAPIParser._normalize_path", "`OpenAPIParser._normalize_path` and "),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._matches_path_pattern",
                "`_matches_path_pattern`, the hooks of both walks; ",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._process_path_items",
                "`OpenAPIParser._process_path_items`, which overrides by ",
            ),
            Caller("parser/openapi.py", "OpenAPIParser._declared_identity", "`_declared_identity`; the "),
            Caller(
                "parser/openapi.py",
                "Operation",
                "`Operation` model, whose `responses` it reads by `operation_responses`), ",
            ),
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser._api_operations",
                "`{path}:ApiOpenAPIParser._api_operations` (`path_item_operations`) and ",
            ),
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser._walk_api_operation",
                "`_walk_api_operation` (overrides by the identity of ",
            ),
            Caller(
                "parser/openapi.py",
                "_parameter_identity",
                (
                    "`_parameter_identity`; reads the responses by `operation_responses`), the operation "
                    "contract of the target binding ("
                ),
            ),
            Caller(
                "_target_binding.py",
                "_Contracts.operation",
                ("`{path}:_Contracts.operation`, the inherited security as a fact), the `$ref` edges of a document ("),
            ),
            Caller("parser/_schema_reading.py", note="`{path}`), the members of an OpenAPI path item ("),
            Caller("_openapi_objects.py", "OBJECT_MEMBERS", "`{path}:OBJECT_MEMBERS`) and the recommender ("),
            Caller("_recommend/_signals.py", note="`{path}`; "),
            Caller(
                "_recommend/_signals.py",
                "_path_operations",
                (
                    "`_path_operations` reads the keys of `paths` and the fields of a path item of the api "
                    "scope as its walk does, through `holds_path_item` and `path_item_operations`, and those "
                    "of the paths and webhooks scopes as theirs do, with row `legacy-object-extension-paths` "
                    "and `OPERATION_METHODS`; "
                ),
            ),
            Caller(
                "_recommend/_signals.py",
                "_count_operations",
                (
                    "`_count_operations` counts the operations of the api scope's walk, and in the other "
                    "scopes the methods of every key of `paths`, a key that is no string included, for the size note)"
                ),
            ),
            Caller("layer:parser"),
        ),
    ),
    DecisionHome(
        decision=(
            "which members of an OpenAPI object of each role (path item, operation, parameter, header, media type, "
            "encoding, request body, response, callback, the root and its components) hold other objects, in one, a "
            "list or a map, and their role; the component kind of each role a reference can name; and the schemas an "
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
            Home("_openapi_objects.py", "object_members"),
            Home("_openapi_objects.py", "held_schemas"),
        ),
        core=(
            "`_openapi_objects.py`: `OBJECT_MEMBERS`, `COMPONENT_KINDS`, `COMPONENT_ROLES`, `object_members`, "
            "`held_schemas`"
        ),
        callers=(
            Caller(
                "parser/_schema_documents.py",
                "implicit_schema_resources",
                (
                    "the schema resources of a document (`{path}:implicit_schema_resources`, the roles a "
                    "reference records where it is followed, "
                ),
            ),
            Caller("parser/_schema_refs.py", "hold_document_root", "`{path}:hold_document_root`, at "),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser.get_ref_model",
                "`{path}:OpenAPIParser.get_ref_model`, `_global_parameter` and ",
            ),
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser._reference_target",
                "`{path}:ApiOpenAPIParser._reference_target`), the components the API walk reads (",
            ),
            Caller("parser/openapi_scope.py", note="`{path}`) and the served document ("),
            Caller(
                "_fastapi/source_document.py",
                note=(
                    "`{path}`: the members it copies; what the schemas of a document declare it reads from "
                    "the parser's registry)"
                ),
            ),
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
            Caller("_client/security.py", "SecurityPlanner", "`{path}`: `SecurityPlanner` ("),
            Caller("_client/security.py", "SecurityPlanner.binding", "`binding`, a diagnostic per piece) and "),
            Caller("_client/security.py", "_scheme", "`_scheme`; "),
            Caller("_fastapi/plan.py", "Planner.security", "`{path}`: `Planner.security`, "),
            Caller("_fastapi/plan.py", "Planner.scheme", "`Planner.scheme` and "),
            Caller("_fastapi/plan.py", "_scheme", "`_scheme`; "),
            Caller("_openapi_wire_plan.py", "auth_names", "`{path}:auth_names` (the apiKey credentials of the view)"),
            Caller("_client/security.py", "_feature"),
            Caller("_openapi_wire_plan.py", "BatchTables.__init__"),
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
            Caller(
                "_target_operations.py",
                "tags",
                (
                    "the tags of an operation, which leave the others out (`{path}:tags`), the scopes of a "
                    "security requirement ("
                ),
            ),
            Caller(
                "_target_contract.py",
                "_texts",
                "`{path}:_texts`), the tag values a client codec reads from a tag field's `Literal` (",
            ),
            Caller(
                "_client/codec_plan.py",
                "_Planner.discriminator",
                "`{path}:_Planner.discriminator`), the operation a server link names (",
            ),
            Caller(
                "_fastapi/plan.py",
                "_link_operation_problem",
                "`{path}:_link_operation_problem`) and the member names of a documentation mapping (",
            ),
            Caller("_fastapi/plan.py", "json_literal", "`{path}:json_literal`)"),
            Caller("_client/sockets.py", "_tag_value"),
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
            Caller(
                "_target_contract.py",
                "_texts",
                "the scopes of a security requirement and the requirements of an operation (`{path}`: `_texts`, ",
            ),
            Caller(
                "_target_contract.py",
                "security_requirements",
                (
                    "`security_requirements`), the member names of a documentation mapping and a list of JSON "
                    "scalars as a default ("
                ),
            ),
            Caller("_fastapi/plan.py", "json_literal", "`{path}`: `json_literal`, "),
            Caller(
                "_fastapi/plan.py", "_literal", "`_literal`), the servers of a client operation and their variables ("
            ),
            Caller("_client/plan.py", "_servers", "`{path}`: `_servers`, "),
            Caller("_client/plan.py", "_variables", "`_variables`), the events of a webhook helper ("),
            Caller(
                "_client/webhooks.py",
                "webhook_uses",
                "`{path}:webhook_uses`), the kinds of a union's members together (",
            ),
            Caller(
                "_target_types.py", "_joined", "`{path}:_joined`), the arguments of a generic an input model reuses ("
            ),
            Caller(
                "input_model.py",
                "_exported_generic_expression",
                "`{path}:_exported_generic_expression`), the parts of a legacy IPv4 literal (",
            ),
            Caller(
                "http.py",
                "_parse_legacy_ipv4_address",
                "`{path}:_parse_legacy_ipv4_address`), the lineages of the heads of a C3 merge (",
            ),
            Caller("_mro.py", "linearize", "`{path}:linearize`) and the models of an acyclic order ("),
            Caller("_reference_graph.py", "ReferenceGraph.acyclic_order", "`{path}:ReferenceGraph.acyclic_order`)"),
        ),
        unrouted=(
            Caller(
                "_regex_syntax.py",
                "lookahead_patterns",
                (
                    "; left out: the literal patterns of the lookaheads (`{path}:lookahead_patterns`; the "
                    "regex leaf imports only the standard library and `_records`)"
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
            Caller(
                "_client/plan.py",
                "Planner.servers",
                "`{path}:Planner.servers` (the document's location as a server base); the sites that read them: ",
            ),
            Caller("_runtime/client/client.py", "_query", "`{path}` (`_query`, "),
            Caller("_runtime/client/client.py", "_server_url", "`_server_url`, "),
            Caller("_runtime/client/client.py", "Core._prepare", "`Core._prepare`), "),
            Caller("_runtime/client/positions.py", "credentialed", "`{path}:credentialed`, "),
            Caller("_runtime/client/auth.py", "_place", "`{path}:_place`, "),
            Caller("_runtime/client/urls.py", "_origin", "`{path}`: `_origin`, "),
            Caller("_runtime/client/urls.py", "strip_query", "`strip_query`; "),
            Caller("_runtime/protocols/client.py", "CacheRequest.identity", "`{path}:CacheRequest.identity`, "),
            Caller("_runtime/protocols/pagination.py", "_Walk.sent", "`{path}:_Walk.sent`; "),
            Caller("_runtime/server/requests.py", "RawPath", "`{path}` (`RawPath`, "),
            Caller("_runtime/server/requests.py", "_encoded", "`_encoded`, "),
            Caller("_runtime/server/requests.py", "ParameterAdapter._path", "`ParameterAdapter._path`), "),
            Caller(
                "_runtime/model_codecs/parameters.py",
                "_percent",
                "`{path}:_percent` (a parameter that allows reserved characters), `PATH_PLACEHOLDER` of ",
            ),
            Caller("_target_naming.py", note="`{path}` (the generator's routes, names and server URLs), "),
            Caller("_client/render.py", "_sent_path", "`{path}:_sent_path`"),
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
        callers=(
            Caller("_runtime/client/auth.py", "_called", "the sites that place or check them: `{path}`: `_called`, "),
            Caller("_runtime/client/auth.py", "_text", "`_text`, "),
            Caller("_runtime/client/auth.py", "_place", "`_place`; "),
            Caller("_runtime/client/oauth.py", "_secret", "`{path}`: `_secret`, "),
            Caller("_runtime/client/oauth.py", "_Provider._notify", "`_Provider._notify`, "),
            Caller("_runtime/client/oauth.py", "_Provider._request", "`_Provider._request`, "),
            Caller("_runtime/client/oauth.py", "_Provider.atoken", "`_Provider.atoken`; "),
            Caller("_runtime/model_codecs/parameters.py", "_encode_cookie", "`{path}:_encode_cookie`"),
        ),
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
            Caller("_runtime/client/auth.py", "_called", "the sites that call application code: `{path}:_called`; "),
            Caller("_runtime/client/oauth.py", "_secret", "`{path}`: `_secret`, "),
            Caller("_runtime/client/oauth.py", "_Provider._notify", "`_Provider._notify`, "),
            Caller("_runtime/client/oauth.py", "_Provider.atoken", "`_Provider.atoken`; "),
            Caller("_runtime/protocols/cache.py", "_run", "`{path}`: `_run`, "),
            Caller(
                "_runtime/protocols/cache.py",
                "_arun",
                "`_arun` (a store's `get`, `set` and `delete`, with `store_failed`)",
            ),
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
            Caller(
                "_client/render.py",
                "_helper_options",
                "`{path}:_helper_options` (keyword and class of a method's options), the readers of the label: ",
            ),
            Caller("_client/render.py", "_helper_noun", "`{path}` (`_helper_noun`, "),
            Caller("_client/render.py", "ClientRenderer.stream_label", "`ClientRenderer.stream_label`), "),
            Caller("_client/streams.py", "_Streams.helper", "`{path}:_Streams.helper`, "),
            Caller("_client/polling.py", "_Polls.required", "`{path}:_Polls.required` (body refusals)"),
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
        callers=(
            Caller("_client/protocols.py", "_Validator", "`{path}:_Validator` ("),
            Caller("_client/protocols.py", "_Validator.selector", "`selector`, "),
            Caller("_client/protocols.py", "_Validator.target", "`target`, "),
            Caller("_client/protocols.py", "_Validator.message", "`message`, "),
            Caller("_client/protocols.py", "_Validator.continuation", "`continuation`), "),
            Caller("_client/render.py", "_Helpers", "`{path}:_Helpers` ("),
            Caller("_client/render.py", "_Helpers.selector", "`selector`, "),
            Caller("_client/render.py", "_Helpers.target", "`target`, "),
            Caller("_client/render.py", "_Helpers.continuation", "`continuation`, "),
            Caller(
                "_client/render.py",
                "_Helpers.message_types",
                "`message_types`), the counted pagination a client's runtime reference describes (",
            ),
            Caller(
                "_client/render.py",
                "ClientRenderer.runtime_documentation",
                "`{path}:ClientRenderer.runtime_documentation`)",
            ),
        ),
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
            Caller(
                "_target_render.py",
                "parameter_plan",
                "`{path}:parameter_plan`, the form and part plans of a client's body media (",
            ),
            Caller("_client/render.py", "_Registry.form", "`{path}:_Registry`: "),
            Caller("_client/render.py", "_Registry.form", "`form`, "),
            Caller("_client/render.py", "_Registry.multipart_members", "`multipart_members`, "),
            Caller("_client/render.py", "_Registry.branches", "`branches`) and a server's form media ("),
            Caller("_fastapi/render.py", "_body_media", "`{path}:_body_media`); "),
            Caller("_client/render.py", "_Helpers", "`{path}:_Helpers` ("),
            Caller("_client/render.py", "_Helpers.selector", "`selector`, "),
            Caller("_client/render.py", "_Helpers.target", "`target`, "),
            Caller(
                "_client/render.py",
                "_Helpers.continuation",
                "`continuation`: selectors, request targets and the four continuation plans), ",
            ),
            Caller("_client/render.py", "_Registry.servers", "`{path}:_Registry` ("),
            Caller("_client/render.py", "_Registry.servers", "`servers`, "),
            Caller("_client/render.py", "_Registry.retry_metadata", "`retry_metadata`, "),
            Caller(
                "_client/render.py",
                "_Registry.field_arguments",
                (
                    "`field_arguments`: an operation's servers and their variables, its idempotency key "
                    "header and its field arguments), "
                ),
            ),
            Caller(
                "_client/render.py",
                "_Security.source",
                "`{path}:_Security.source` (the security schemes and each operation's security binding)",
            ),
            Caller("_client/render.py", "_Registry.multipart_members"),
            Caller("_client/render.py", "_Registry.branches"),
            Caller("_client/render.py", "_Registry.retry_metadata"),
            Caller("_client/render.py", "_Registry.field_arguments"),
        ),
        unrouted=(
            Caller(
                "_client/render.py",
                "_Registry.sent_plan",
                (
                    "; left out: a member of a body sent as parts, which writes its kind only for JSON and "
                    "its codec, media types and style by keyword (`{path}:_Registry.sent_plan`)"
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
            Caller(
                "_client/pagination.py",
                "_Pages.schema",
                (
                    "the planners that check a helper's schemas: `{path}:_Pages.schema` (item and result "
                    "schemas of pagination, polling and upload helpers), "
                ),
            ),
            Caller(
                "_client/streams.py",
                "_Streams.locations",
                "`{path}:_Streams.locations` (stream and WebSocket schemas), ",
            ),
            Caller("_client/webhooks.py", "webhook_uses", "`{path}:webhook_uses` (event schemas)"),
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
            Caller("_client/streams.py", "_events", "`{path}` (`_events`, "),
            Caller("_client/streams.py", "_Streams.terminal", "`_Streams.terminal`, "),
            Caller("_client/streams.py", "_discriminated", "`_discriminated`), "),
            Caller("_client/render.py", "_Helpers", "`{path}:_Helpers` ("),
            Caller("_client/render.py", "_Helpers.event_type", "`event_type`, "),
            Caller("_client/render.py", "_Helpers.stream_plan", "`stream_plan`), "),
            Caller("_client/webhooks.py", "_Webhooks.event", "`{path}:_Webhooks.event`"),
            Caller("_client/sockets.py", "routed_streams"),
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
            Caller(
                "_client/render.py", "_response_type", "the references of other modules: `{path}` (`_response_type`, "
            ),
            Caller("_client/render.py", "_operation_plan", "`_operation_plan`, "),
            Caller("_client/render.py", "_helper_plan", "`_helper_plan`, the helper namespaces of "),
            Caller("_client/render.py", "_Helpers.module", "`_Helpers.module`), "),
            Caller(
                "_client/codec_render.py",
                "UseAccessors.reference",
                "`{path}:UseAccessors.reference`; the resource names and types of the client plan (",
            ),
            Caller("_client/plan.py", note="`{path}`) and the helper classes of the protocol plan ("),
            Caller("_client/protocol_plan.py", note="`{path}`)"),
            Caller("_client/codec_render.py", "_Renderer.__init__"),
            Caller("_client/codec_render.py", "_Renderer.render"),
            Caller("_client/render.py", "_Helpers.cache"),
            Caller("_client/render.py", "_Helpers.cancel"),
            Caller("_client/render.py", "_Helpers.items"),
            Caller("_client/render.py", "_Helpers.plan"),
            Caller("_client/render.py", "_Helpers.plans"),
            Caller("_client/render.py", "_Helpers.polling"),
            Caller("_client/render.py", "_Helpers.socket_plan"),
            Caller("_client/render.py", "_Helpers.stream_plan"),
            Caller("_client/render.py", "_Helpers.upload"),
            Caller("_client/render.py", "_Records.source"),
            Caller("_client/render.py", "_Registry.module"),
            Caller("_client/render.py", "_Registry.operation"),
            Caller("_client/render.py", "_Resources.client"),
            Caller("_client/render.py", "_Resources.method"),
            Caller("_client/render.py", "_Resources.resource"),
            Caller("_client/render.py", "_Security.source"),
            Caller("_client/render.py", "_Types.alias"),
            Caller("_client/render.py", "_Types.header_accessor"),
            Caller("_client/render.py", "_Types.module"),
            Caller("_client/render.py", "_helper_class"),
            Caller("_client/render.py", "_resource_classes"),
            Caller("_client/render.py", "exports"),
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
        callers=(),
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
            Caller("_client/render.py", "ClientRenderer.__init__"),
            Caller("_client/render.py", "ClientRenderer.files"),
            Caller("_fastapi/render.py", "ServerRenderer.__init__"),
            Caller("_fastapi/render.py", "ServerRenderer.runtime"),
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
            Caller(
                "_runtime/protocols/pagination.py",
                "targeted_values",
                "the sites that read or restore binding values: `{path}`: `targeted_values`, ",
            ),
            Caller("_runtime/protocols/pagination.py", "_Walk.bound", "`_Walk.bound`, "),
            Caller("_runtime/protocols/pagination.py", "_Walk.dotted", "`_Walk.dotted`; "),
            Caller("_runtime/protocols/streams.py", "_bound", "`{path}`: `_bound`, "),
            Caller("_runtime/protocols/streams.py", "_restore", "`_restore`; "),
            Caller("_runtime/protocols/polling.py", "_Operation._restore", "`{path}:_Operation._restore`, "),
            Caller("_runtime/protocols/uploads.py", "_resume_start", "`{path}:_resume_start`"),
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
            Caller(
                "_runtime/protocols/pagination.py",
                "PaginationPlan.__post_init__",
                "the plans that hold them: `{path}`: `PaginationPlan.__post_init__`, ",
            ),
            Caller("_runtime/protocols/pagination.py", "_first", "`_first`, "),
            Caller("_runtime/protocols/pagination.py", "_limits", "`_limits` (a count's own position); "),
            Caller(
                "_runtime/protocols/polling.py", "CancelPlan.__post_init__", "`{path}`: `CancelPlan.__post_init__`, "
            ),
            Caller("_runtime/protocols/polling.py", "PollingPlan.__post_init__", "`PollingPlan.__post_init__`; "),
            Caller("_runtime/protocols/uploads.py", "UploadPlan.__post_init__", "`{path}:UploadPlan.__post_init__`; "),
            Caller(
                "_runtime/protocols/streams.py",
                "StreamResumePlan.__post_init__",
                "`{path}`: `StreamResumePlan.__post_init__`, ",
            ),
            Caller("_runtime/protocols/streams.py", "_unpatched", "`_unpatched`"),
            Caller("_runtime/protocols/polling.py", "_limits"),
            Caller("_runtime/protocols/uploads.py", "_limits"),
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
            Caller(
                "_runtime/protocols/pagination.py", "_Walk.build", "the sites that read them: `{path}`: `_Walk.build`, "
            ),
            Caller("_runtime/protocols/pagination.py", "_selected", "`_selected`, "),
            Caller(
                "_runtime/protocols/pagination.py",
                "_ended",
                "`_ended` (a missing or null continuation may end the traversal), ",
            ),
            Caller("_runtime/protocols/polling.py", "_Operation._created", "`{path}`: `_Operation._created`, "),
            Caller("_runtime/protocols/polling.py", "_Operation._succeeded", "`_Operation._succeeded`; "),
            Caller(
                "_runtime/protocols/streams.py",
                "_Events._advance",
                "`{path}:_Events._advance` (a missing or null cursor is kept or cleared by its plan's rows), ",
            ),
            Caller("_runtime/protocols/webhook_events.py", note="`{path}`"),
            Caller("_runtime/protocols/pagination.py", "_more"),
            Caller("_runtime/protocols/pagination.py", "_total"),
            Caller("_runtime/protocols/pagination.py", "required_values"),
            Caller("_runtime/protocols/polling.py", "_Operation._polled"),
            Caller("_runtime/protocols/routes.py", "route"),
            Caller("_runtime/protocols/uploads.py", "_Upload._offered"),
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
            Caller(
                "_runtime/protocols/polling.py",
                "_restored",
                (
                    "the helpers that restore one: `{path}:_restored` (the handle restores itself and keeps "
                    "the expiry), "
                ),
            ),
            Caller("_runtime/protocols/streams.py", "_restored", "`{path}:_restored`, "),
            Caller(
                "_runtime/protocols/uploads.py",
                "_resume_start",
                (
                    "`{path}:_resume_start`; a pager's checkpoint is its server continuation, kept as the "
                    "caller gives it ("
                ),
            ),
            Caller("_runtime/protocols/pagination.py", "_restored", "`{path}:_restored`)"),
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
            Caller(
                "_runtime/client/raw.py",
                "RawResponse.stream_to",
                "the sites that read them: `{path}`: `RawResponse.stream_to`, ",
            ),
            Caller("_runtime/client/raw.py", "RawResponse._write", "`RawResponse._write`, "),
            Caller("_runtime/client/raw.py", "AsyncRawResponse.stream_to", "`AsyncRawResponse.stream_to`, "),
            Caller("_runtime/client/raw.py", "AsyncRawResponse._download", "`AsyncRawResponse._download`, the "),
            Caller("_runtime/client/raw.py", "AsyncRawResponse._iterate", "`_iterate` of both responses, "),
            Caller("_runtime/client/raw.py", "ReceivedBody.add", "`ReceivedBody.add`, "),
            Caller("_runtime/client/raw.py", "_Raw._saved_failure", "`_Raw._saved_failure`; "),
            Caller("_runtime/client/compression.py", "_gzipped", "`{path}`: `_gzipped`, "),
            Caller("_runtime/client/compression.py", "gzipped_attempt", "`gzipped_attempt`, "),
            Caller(
                "_runtime/client/compression.py", "_AsyncGzipAttempt.aiter_bytes", "`_AsyncGzipAttempt.aiter_bytes`; "
            ),
            Caller("_runtime/client/bodies.py", "BinarySource.chunks", "`{path}:BinarySource.chunks`; "),
            Caller("_runtime/protocols/streams.py", "_Events._decode_error", "`{path}:_Events._decode_error`, "),
            Caller(
                "_runtime/protocols/websocket.py",
                "_Sockets._decode_error",
                "`{path}:_Sockets._decode_error` (through `bounded_body`), `MAX_RAW_PREFIX` of ",
            ),
            Caller("_runtime/protocols/errors.py", note="`{path}` (a re-export); "),
            Caller("_runtime/protocols/uploads.py", "_Content.read", "`{path}:_Content.read`"),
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
        callers=(
            Caller("_runtime/client/native.py", "delivery", "`{path}`: `delivery` (the send it leaves NOT_SENT), "),
            Caller(
                "_runtime/client/native.py",
                "transport_retry_reason",
                "`transport_retry_reason` (the reason of an `APIConnectionError`'s cause)",
            ),
        ),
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
            Caller(
                "_runtime/client/options.py", "phases", "the sites that read them: `{path}:phases` and `_UNLIMITED`, "
            ),
            Caller("_runtime/client/native.py", "native_client", "`{path}`: `native_client`, "),
            Caller("_runtime/client/native.py", "native_async_client", "`native_async_client`; "),
            Caller(
                "_runtime/client/logical.py", "OperationSession.__init__", "`{path}`: `OperationSession.__init__`, "
            ),
            Caller("_runtime/client/logical.py", "LogicalCallContext.__init__", "`LogicalCallContext.__init__`; "),
            Caller("_runtime/protocols/client.py", "_SessionCall.__init__", "`{path}`: `_SessionCall.__init__`, "),
            Caller("_runtime/protocols/client.py", "_SocketCall.timeout", "`_SocketCall.timeout`, "),
            Caller("_runtime/protocols/client.py", "_SessionWait.__init__", "`_SessionWait.__init__`; "),
            Caller("_runtime/protocols/streams.py", "_limits", "`{path}:_limits`, "),
            Caller("_runtime/protocols/websocket.py", "_Sockets._wait", "`{path}:_Sockets._wait`"),
            Caller("_runtime/client/options.py"),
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
        callers=(
            Caller("_runtime/protocols/websocket.py", "_limits", "the `_limits` of "),
            Caller(
                "_runtime/protocols/",
                note=(
                    "`{path}`: `pagination.py`, `polling.py`, `uploads.py`, `streams.py` (with `_unpatched`), "
                    "`websocket.py`, `cache.py`"
                ),
            ),
            Caller("_runtime/protocols/cache.py"),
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
            Caller("_runtime/client/timing.py", "seconds", "the sites that check them: `{path}`: `seconds`, "),
            Caller("_runtime/client/timing.py", "checked_seconds", "`checked_seconds`; "),
            Caller("_runtime/client/options.py", "RetryOptions.__post_init__", "`{path}:RetryOptions.__post_init__`; "),
            Caller("_runtime/client/oauth.py", "_aware", "`{path}`: `_aware`, "),
            Caller("_runtime/client/oauth.py", "_settings", "`_settings`, "),
            Caller("_runtime/client/oauth.py", "_refresh_settings", "`_refresh_settings`, "),
            Caller("_runtime/client/oauth.py", "_expiry", "`_expiry`; "),
            Caller("_runtime/client/auth.py", "SchemeCredentials.__init__", "`{path}:SchemeCredentials.__init__`; "),
            Caller("_runtime/client/timing.py", "Clock.__post_init__", "`{path}:Clock.__post_init__`; "),
            Caller("_runtime/protocols/webhook_events.py", "local_arguments", "`{path}:local_arguments`; "),
            Caller("_runtime/protocols/caches.py", "CacheEntry.__post_init__", "`{path}:CacheEntry.__post_init__`; "),
            Caller("_runtime/protocols/resume.py", "state_expiry", "`{path}:state_expiry`"),
            Caller("_client/protocols.py", "_Validator.seconds"),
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
            Caller(
                "_project_config.py",
                "_resolve_pyproject_relative_paths",
                "`{path}`: `_resolve_pyproject_relative_paths`, ",
            ),
            Caller("_project_config.py", "_resolve_relative_paths_from", "`_resolve_relative_paths_from`, "),
            Caller("_project_config.py", "load_pyproject_config", "`load_pyproject_config`; `Config.validate_path`; "),
            Caller("config.py", "GenerateConfig.expand_output_paths", "`{path}:GenerateConfig.expand_output_paths`; "),
            Caller("_generation.py", "_prepare_generation_config", "`{path}:_prepare_generation_config`; "),
            Caller(
                "watch_dependencies.py", "WatchDependencies._add_config", "`{path}`: `WatchDependencies._add_config`, "
            ),
            Caller("watch_dependencies.py", "_configured_path", "`_configured_path`; "),
            Caller(
                "__main__.py",
                "_record_raw_job_config_dependencies",
                "`{path}`: `_record_raw_job_config_dependencies`, ",
            ),
            Caller("__main__.py", "_target_usage_errors", "`_target_usage_errors`; "),
            Caller("base_config.py", "_selected_target", "`{path}:_selected_target`; the defaults: "),
            Caller("_option_table.py", note="`{path}` (the `--encoding` and `--watch-delay` help), "),
            Caller("arguments.py", note="`{path}` (`DEFAULT_ENCODING`), "),
            Caller("json_config.py", "document_base", "`{path}:document_base` and "),
            Caller(
                "json_config.py", "_read_json_or_inline", "`_read_json_or_inline` (`DEFAULT_ENCODING`, `json_file`), "
            ),
            Caller("base_config.py", "BaseGenerateConfig.encoding", "`{path}:BaseGenerateConfig.encoding`, "),
            Caller("config.py", "ParserConfig.encoding", "`{path}:ParserConfig.encoding`, "),
            Caller(
                "_parser_context.py",
                "ParserSourceContext.encoding",
                "`{path}:ParserSourceContext.encoding`, `Config.watch_delay`, ",
            ),
            Caller(
                "__main__.py", "_batch_outer_settings", "`{path}:_batch_outer_settings` (the `Config` field defaults)"
            ),
            Caller("http.py", "_FetchSettings.encoding"),
            Caller("_cli_config.py", "_get_config_class"),
        ),
        unrouted=(
            Caller(
                "http.py",
                note=(
                    "; left out: the `encoding` parameter defaults of functions, which every caller in the "
                    "package passes (`{path}`, "
                ),
            ),
            Caller("format.py", "CodeFormatter", "`{path}:CodeFormatter`, "),
            Caller("parser/protobuf.py", note="`{path}`, "),
            Caller("parser/xmlschema.py", note="`{path}`), "),
            Caller(
                "_generation.py",
                "_prepare_atomic_generation_remote_lock",
                (
                    "`{path}:_prepare_atomic_generation_remote_lock` (the model outputs the lock is checked "
                    "against) and "
                ),
            ),
            Caller(
                "_target_selection.py", note="`{path}` (the settings file and `http_local_ref_path` of a target render)"
            ),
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
        callers=(
            Caller("_project_config.py", "_resolve_profile_extends", "`{path}`: `_resolve_profile_extends`, "),
            Caller(
                "_project_config.py", "_get_pyproject_toml_config_with_path", "`_get_pyproject_toml_config_with_path`; "
            ),
            Caller("__main__.py", "_get_job_config", "`{path}`: `_get_job_config`, "),
            Caller("__main__.py", "_record_raw_profile_dependencies", "`_record_raw_profile_dependencies`, "),
            Caller("__main__.py", "_plan_jobs_unchecked", "`_plan_jobs_unchecked`, "),
            Caller("__main__.py", "_run_config", "`_run_config` (the selector and table of the recommendation); "),
            Caller("_target_cli.py", "_implied_notice", "`{path}:_implied_notice`"),
        ),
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
            Caller(
                "_cli_config.py",
                "_prepare_cli_config_args",
                (
                    "`{path}`: `_prepare_cli_config_args` (the command-line values, as merging copies only "
                    "the given fields), `Config.validate_root` (each of the two validators applies one row, "
                    "row `validator-stage-rows`: the base validator cannot apply the rows whose source "
                    "options a frozen "
                ),
            ),
            Caller("preset.py", "PresetConfig", "`PresetConfig` sets); "),
            Caller(
                "base_config.py",
                "BaseGenerateConfig.normalize_use_type_alias_type",
                "`{path}`: `BaseGenerateConfig.normalize_use_type_alias_type`, ",
            ),
            Caller(
                "base_config.py",
                "implied_model_settings",
                (
                    "`implied_model_settings` (every row over every source option of the config, beside its "
                    "own rules: an unset `field_constraints` follows `use_annotated`, and msgspec turns an "
                    "unset `use_annotated` on); "
                ),
            ),
            Caller(
                "preset.py",
                "ResolvedPresetConfig.updates",
                (
                    "`{path}:ResolvedPresetConfig.updates` (every row over the updates it makes, "
                    "`use_annotated` read as `force_field_constraints`); "
                ),
            ),
            Caller(
                "model/__init__.py",
                "get_data_model_types",
                "`{path}:get_data_model_types` (the `use_type_alias_type` row, through `implied_options`); ",
            ),
            Caller(
                "_option_stages.py",
                "_replaced_options",
                ("`{path}:_replaced_options` (every row, through `enabled_implied_options`, for the warning and for "),
            ),
            Caller(
                "_option_stages.py",
                "_implied_model_updates",
                "`_implied_model_updates` under `--read-implied-options-from-merged-values`); ",
            ),
            Caller(
                "cli_options.py",
                "_documented_options",
                "`{path}:_documented_options` (the `implies` relations of `CLI_OPTION_META`)",
            ),
            Caller("_cli_config.py", "_get_config_class"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._legacy_intersection"),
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
        callers=(
            Caller("parser/base.py", "Parser.__init__", "`{path}:Parser.__init__` (the base config of the run) and "),
            Caller(
                "parser/_passes/cross_module.py",
                "apply_generic_base_class",
                "`{path}:apply_generic_base_class` (builds the base class, or warns through ",
            ),
            Caller(
                "parser/_passes/cross_module.py",
                "_warn_config_left_without_generic_base_class",
                "`_warn_config_left_without_generic_base_class` where the output type builds none)",
            ),
        ),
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
            Caller(
                "base_config.py",
                "BaseGenerateConfig.validate_remote_lock_mode",
                "`{path}`: `BaseGenerateConfig.validate_remote_lock_mode`, ",
            ),
            Caller(
                "base_config.py",
                "BaseGenerateConfig.validate_target_selection",
                (
                    "`validate_target_selection` (each its row, through `check_option_relation`); "
                    "`Config.validate_cli_option_relations` (after the `--output-datetime-class` and "
                    "`--alias-generator` checks); "
                ),
            ),
            Caller("__main__.py", "_resolve_cli_config", "`{path}`: `_resolve_cli_config` (after `implied-model`), "),
            Caller(
                "__main__.py",
                "_apply_model_run_options",
                (
                    "`_apply_model_run_options` (after the black refusal and the deprecation of the "
                    "`--use-annotated` default); "
                ),
            ),
            Caller("_option_stages.py", "_missing_sentinel_updates", "`{path}:_missing_sentinel_updates`; "),
            Caller("_generation.py", "_prepare_parser_common_options", "`{path}:_prepare_parser_common_options`; "),
            Caller(
                "cli_options.py",
                "_with_relation_rows",
                "`{path}`: `_with_relation_rows` (the `requires` and `conflicts` of `CLI_OPTION_META`), ",
            ),
            Caller(
                "cli_options.py",
                "_documented_options",
                "`_documented_options` (the `requires` of `--generate-server` and `--generate-client`); ",
            ),
            Caller(
                "base_config.py",
                "_target_options_error",
                "`{path}:_target_options_error` (the refusal of a target's options)",
            ),
            Caller("_cli_config.py", "_get_config_class"),
        ),
        unrouted=(
            Caller(
                "__main__.py",
                "_diff_against_validation_error",
                "; left out: `{path}`: `_diff_against_validation_error`, ",
            ),
            Caller(
                "__main__.py", "_reject_batch_input_diff", "`_reject_batch_input_diff` (the `--diff-against` family), "
            ),
            Caller("__main__.py", "_generation_option_errors", "`_generation_option_errors`, "),
            Caller("__main__.py", "_target_usage_errors", "`_target_usage_errors` and the `--input-model` refusal of "),
            Caller(
                "__main__.py",
                "_run_config",
                "`_run_config`, the asyncapi refusals of `_target_options_error`, the argparse exclusive groups, ",
            ),
            Caller(
                "_option_rules.py", "_validate_output_datetime_class", "`{path}`: `_validate_output_datetime_class`, "
            ),
            Caller(
                "_option_rules.py",
                "_validate_alias_generator",
                "`_validate_alias_generator` (each with its own relation in `CLI_OPTION_META` or none)",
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
            Caller(
                "__main__.py",
                "_resolve_cli_config",
                (
                    "the entry points: `{path}:_resolve_cli_config` (a command and each batch job: the record "
                    "of the arguments and the pyproject.toml values as they are before validation, then "
                    "`preset`, `implied-model` and the relation rows of `cli-after-preset`, which only the "
                    "merged values decide, with the warnings of the stages ignored under "
                    "`--disable-warnings`, whose filter the run installs later; the config goes to "
                    "`generate()` without a preset, which runs `sentinel` after the command's own refusals, "
                    "row `cli-sentinel-in-generate`) and "
                ),
            ),
            Caller(
                "__main__.py",
                "_imply_target_settings",
                (
                    "`{path}:_imply_target_settings` (`implied-target` with the record the config carries, "
                    "where a target is selected: a run after its option checks, `--recommend-options` after "
                    "the target's option check); "
                ),
            ),
            Caller(
                "_project_config.py",
                "load_pyproject_config",
                (
                    "`{path}:load_pyproject_config` (the record of the pyproject.toml keys it keeps and its "
                    "overrides, then `implied-model` alone: every setting the stage gave counts as set on the "
                    "config it returns, which keeps its `preset` for `generate()` to resolve, row "
                    "`loader-applies-no-preset`); "
                ),
            ),
            Caller(
                "_option_stages.py",
                "_resolve_run_options",
                (
                    "`{path}:_resolve_run_options` (a config that brings no record: the fields it has set are "
                    "the given ones, with the values they have there, row `given-is-fields-set`; a config "
                    "`load_pyproject_config()` returned gives no values, as the loader marks every field its "
                    "stage gave as set, so what a preset of its table replaces is not reported) for "
                ),
            ),
            Caller(
                "_generation.py",
                "_prepare_generate_facade_config",
                (
                    "`{path}:_prepare_generate_facade_config` (`generate()`, a trial of the recommender and "
                    "the metadata run of dynamic generation: the facade's two warnings, then `preset`, "
                    "`sentinel`, `implied-model`, then the metadata path and the output encoding), "
                ),
            ),
            Caller(
                "_api_generation.py",
                "prepare_target",
                (
                    "`{path}:prepare_target` (a target through `generate()` and through the command line: the "
                    "model output, then every stage, with the Pydantic target of a sentinel and then the "
                    "facade's two warnings after `implied-target`, then the metadata path and the output "
                    "encoding, then the target's checks, which read the resolved settings) and "
                ),
            ),
            Caller(
                "dynamic.py",
                "_without_default_formatting",
                (
                    "`{path}:_without_default_formatting` (`preset` alone, for the formatters a preset "
                    "selects, so no later refusal comes before the facade's warnings); "
                ),
            ),
            Caller("_recommend/__init__.py", "_plan", "`{path}:_plan` ("),
            Caller(
                "_option_stages.py",
                "_resolve_preset",
                (
                    "`_resolve_preset` once for each preset it compares; the plan keeps the config updates it "
                    "makes for the trial)"
                ),
            ),
            Caller("__main__.py", "_run_cli_option_stages"),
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
            Caller(
                "_option_stages.py",
                "_run_option_stages",
                "`{path}`: `_run_option_stages` and the stages of `_OPTION_STAGES`, ",
            ),
            Caller(
                "_option_stages.py",
                "_replaced_options",
                "`_replaced_options` (the value an option was turned off with), ",
            ),
            Caller(
                "_option_stages.py",
                "_warn_of_replaced_options",
                "`_warn_of_replaced_options` (the stage or the source that gave the option that turns it on), ",
            ),
            Caller(
                "_option_stages.py",
                "_resolve_run_options",
                (
                    "`_resolve_run_options` (the record of a config); `Config._run_options` (the record a "
                    "command-line config carries); "
                ),
            ),
            Caller(
                "__main__.py",
                "_main",
                (
                    "`{path}`: `_main` (the record of a command, and the merged values a watch is staged and "
                    "configured with), "
                ),
            ),
            Caller(
                "__main__.py",
                "_rerun_copy",
                (
                    "`_rerun_copy` (the merged values, which a watch is configured with again where a batch "
                    "job or the transaction of a lock runs the resolved config once more), "
                ),
            ),
            Caller("__main__.py", "_get_job_config", "`_get_job_config`, "),
            Caller("__main__.py", "_run_watched_jobs", "`_run_watched_jobs`, "),
            Caller(
                "__main__.py",
                "_apply_model_run_options",
                (
                    "`_apply_model_run_options` (the deprecation of the `--use-annotated` default where the "
                    "option is not given), "
                ),
            ),
            Caller("__main__.py", "_collect_naming_hint", "`_collect_naming_hint`, "),
            Caller("__main__.py", "_target_usage_errors", "`_target_usage_errors`, "),
            Caller("__main__.py", "_run_recommend_options", "`_run_recommend_options`; "),
            Caller(
                "_target_cli.py",
                "_implied",
                ("`{path}`: `_implied` (the settings the target set, which its notice and both JSON payloads name), "),
            ),
            Caller("_target_cli.py", "_implied_notice", "`_implied_notice` (a target an argument selected), "),
            Caller(
                "_target_cli.py",
                "_base",
                "`_base` (the JSON file an option was given as, and whether an argument gave it); ",
            ),
            Caller(
                "_api_generation.py",
                "implied_conflict",
                "`{path}:implied_conflict` (the sentinel the target implied); ",
            ),
            Caller(
                "_option_rules.py",
                "OPTION_RELATIONS",
                (
                    "`{path}:OPTION_RELATIONS` (the `--use-specialized-enum` refusal by the value given, not "
                    "by whether one was given, row `specialized-enum-by-value`); "
                ),
            ),
            Caller("_project_config.py", "load_pyproject_config", "`{path}:load_pyproject_config`"),
            Caller("_cli_config.py", "_get_config_class"),
        ),
        unrouted=(
            Caller(
                "_generation.py",
                "_parse_generation_run",
                (
                    "; left out: `{path}:_parse_generation_run` (the Pydantic floor warning names "
                    "`--use-missing-sentinel` as the source of a 2.12 target from the values, also where an "
                    "option gave the target, row `floor-target-from-by-value`), `Config.merge_args` and "
                ),
            ),
            Caller("__main__.py", "_plan_jobs_unchecked", "`{path}`: `_plan_jobs_unchecked` and "),
            Caller("__main__.py", "_batch_outer_settings", "`_batch_outer_settings`, "),
            Caller("_cli_messages.py", "_recommend_options_conflict", "`{path}:_recommend_options_conflict` and "),
            Caller("_config_export.py", "_cli_config_values", "`{path}:_cli_config_values`, with "),
            Caller(
                "prompt.py",
                "_current_options",
                "`{path}:_current_options` (the arguments of a command, read from the namespace)",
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
            Caller("enums.py", "_get_output_model_family", "`{path}:_get_output_model_family`; "),
            Caller(
                "_option_rules.py", "OPTION_RELATIONS", "`{path}:OPTION_RELATIONS` (the `--use-missing-sentinel` row); "
            ),
            Caller("__main__.py", "_apply_model_run_options", "`{path}:_apply_model_run_options`; "),
            Caller("base_config.py", "implied_target_settings", "`{path}:implied_target_settings`; "),
            Caller("model/__init__.py", "get_data_model_types", "`{path}:get_data_model_types`; "),
            Caller("preset.py", note="`{path}` (the Pydantic option group of `standard-20260619`); "),
            Caller("_target_render.py", "PYDANTIC_BACKENDS", "`{path}:PYDANTIC_BACKENDS` (their values, read by "),
            Caller("_target_render.py", "pydantic_target_problem", "`{path}:pydantic_target_problem` and "),
            Caller(
                "_client/target.py",
                "_backend_dependencies",
                "`{path}:_backend_dependencies`); the dataclass arguments: ",
            ),
            Caller("model/base.py", "_safe_dataclass_arguments", "`{path}:_safe_dataclass_arguments`, "),
            Caller("_option_table.py", "_dataclass_arguments", "`{path}:_dataclass_arguments`, "),
            Caller("_target_binding.py", "_DATACLASS_PARAMETERS", "`{path}:_DATACLASS_PARAMETERS`"),
            Caller("_generation.py", "_prepare_generation_input"),
            Caller("_target_binding.py"),
            Caller("model/base.py"),
        ),
        unrouted=(
            Caller(
                "_openapi_codec_plan.py",
                "PydanticBackend",
                "; left out: `{path}:PydanticBackend`, a `Literal` type of the same values that ",
            ),
            Caller("_fastapi/target.py", "_BACKENDS", "`{path}:_BACKENDS` (the server's backends) maps them to"),
        ),
    ),
    DecisionHome(
        decision=(
            "the choices of a command-line option that takes the values of an enum: the values of its members, in "
            "their order"
        ),
        homes=(Home("_option_table.py", "_values"),),
        core="`_option_table.py:_values`",
        callers=(
            Caller(
                "_option_table.py",
                note=(
                    "the options of `{path}` that take an enum's values (`--extra-fields` listed those of "
                    "`ExtraFields` by hand); not routed: the options whose choices are no enum's "
                    "(`--output-format`, `--install-skill`, `--skill-scope`, `--preset`, "
                    "`--output-format-json-schema`, `--list-deprecations` and `--list-experimental`)"
                ),
            ),
        ),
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
            Caller(
                "_config_export.py",
                "EXCLUDED_CONFIG_OPTIONS",
                (
                    "`{path}:EXCLUDED_CONFIG_OPTIONS` (the options `--generate-pyproject-config` leaves out: "
                    "these and the config fields of a run mode), "
                ),
            ),
            Caller(
                "prompt.py",
                "PROMPT_EXCLUDED_OPTIONS",
                (
                    "`{path}:PROMPT_EXCLUDED_OPTIONS` (these except the five that shape the run: `--profile`, "
                    "`--job`, `--all-jobs`, `--ignore-pyproject`, `--fail-on-multi-module-stdout`), each "
                    "listed them by hand; checked: "
                    "`tests/cli_doc/test_cli_options_sync.py:test_option_table_matches_the_config_models` "
                    "(every row against the CLI `Config` and `GenerateConfig` fields, with the fields no option sets)"
                ),
            ),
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
            Caller(
                "_option_table.py",
                "deprecated",
                (
                    "`{path}:deprecated` (the help of `--allow-extra-fields`, `--parent-scoped-naming`, "
                    "`--set-default-enum-member` and `--validation`), "
                ),
            ),
            Caller("cli_options.py", "_documented_options", "`{path}:_documented_options` (the documentation rows)"),
            Caller("_option_table.py"),
            Caller("cli_options.py"),
        ),
        unrouted=(
            Caller(
                "_cli_config.py",
                note=(
                    "; not routed: the warnings an option emits when it is used, by registry id (`{path}`, "
                    "`warn_deprecated`)"
                ),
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
            Caller("arguments.py", note="`{path}` (the shared `namespace` when the module loads); "),
            Caller("__main__.py", "_main", "`{path}`: the fast path of the prompt helper outputs and `_main`; "),
            Caller("_agent_skill_cli.py", "run_agent_skill_installer", "`{path}:run_agent_skill_installer`"),
            Caller("__main__.py"),
        ),
    ),
    DecisionHome(
        decision="which command-line arguments set a config field to a value",
        homes=(Home("_option_names.py", "option_arguments"),),
        core="`_option_names.py:option_arguments`",
        callers=(
            Caller(
                "_config_export.py",
                "generate_cli_command",
                "`cli_options._negative_option`, the writers' spellings: `{path}:generate_cli_command`, ",
            ),
            Caller("_option_names.py", "values_arguments", "`{path}:values_arguments`, "),
            Caller("cli_options.py", "_option_arguments", "`{path}:_option_arguments`"),
            Caller("preset.py", "_config_item_to_cli_option"),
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
            Caller("_recommend/__init__.py", "_plan", "the readers of a preset's values: `{path}:_plan`, "),
            Caller("_recommend/_rules.py", "_rule_values", "`{path}:_rule_values`, "),
            Caller(
                "preset.py",
                "_copyable_config_data",
                "`{path}:_copyable_config_data`; `scripts/recommender_calibrate.py`",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the command-line arguments that set several config fields to values: each field's arguments "
            "(`option_arguments`) in the given order, a value that no option can express left out"
        ),
        homes=(Home("_option_names.py", "values_arguments"),),
        core="`_option_names.py:values_arguments`",
        callers=(
            Caller(
                "__main__.py",
                "_cli_arguments",
                (
                    "`{path}:_cli_arguments` (the command of a recommendation: sorted by field name, each "
                    "argument as `str`), "
                ),
            ),
            Caller(
                "cli_options.py",
                "_values_arguments",
                "`{path}:_values_arguments` (the recommender's options and trial candidates: ",
            ),
            Caller("_recommend/__init__.py", "_option", "`{path}:_option`, "),
            Caller("_recommend/_report.py", "_candidate_payload", "`{path}:_candidate_payload`), "),
            Caller(
                "_target_cli.py",
                "_implied_notice",
                (
                    "`{path}:_implied_notice` (the command that sets the settings a target implied); not this "
                    "decision: one value's arguments ("
                ),
            ),
            Caller(
                "_config_export.py",
                "generate_cli_command",
                (
                    "`{path}:generate_cli_command`, which writes a list as one argument, and whether an "
                    "option expresses a value, "
                ),
            ),
            Caller("_recommend/__init__.py", "_plan", "`{path}:_plan`)"),
        ),
    ),
    DecisionHome(
        decision=(
            "the value a configuration holds for a field as pyproject.toml spells it, the spelling that rule values "
            "and configured values are compared in"
        ),
        homes=(Home("_option_names.py", "configured_value"),),
        core="`_option_names.py:configured_value`",
        callers=(
            Caller("_recommend/__init__.py", "_plan", "`{path}`: `_plan` (the baseline a preset leaves), "),
            Caller("_recommend/__init__.py", "_disagreements", "`_disagreements`; "),
            Caller("_recommend/_rules.py", "_rule_values", "`{path}:_rule_values` (an optional rule's values)"),
        ),
    ),
    DecisionHome(
        decision=(
            "the config values that recommended options set together: each option's values in order, a later option's "
            "value of a field replacing an earlier one's"
        ),
        homes=(Home("_recommend/__init__.py", "_merged_values"),),
        core="`_recommend/__init__.py:_merged_values`",
        callers=(
            Caller("_recommend/__init__.py", "_applied", "`{path}`: `_applied` (a candidate's generation config), "),
            Caller(
                "_recommend/__init__.py", "_trial_candidates", "`_trial_candidates` (the options a candidate adds), "
            ),
            Caller(
                "_recommend/__init__.py",
                "_set_command",
                "`_set_command` (the command and pyproject.toml keys of the recommendation)",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "which classes of two generations of a trial are the same class: a key that one class holds on each side, "
            "the identity path of its model or the set of its field names (a class with fewer than two fields has "
            "none); a renamed pair is renumbered when the names differ in digits only"
        ),
        homes=(Home("_recommend/_metrics.py", "_match"),),
        core="`_recommend/_metrics.py:_match`",
        callers=(
            Caller(
                "_recommend/_metrics.py",
                "location_changes",
                "`{path}`: `location_changes` (by identity path, with the keys only one side holds), ",
            ),
            Caller("_recommend/_metrics.py", "name_stability", "`name_stability` (by field names)"),
        ),
    ),
    DecisionHome(
        decision=(
            "how the recommender names a trial candidate next to another configuration: that configuration's label "
            "(`current`, `preset`, `recommended` or the selected candidate), then `+` or `-` and the decision of the "
            "option the candidate adds or removes"
        ),
        homes=(Home("_recommend/__init__.py", "_label"),),
        core="`_recommend/__init__.py:_label`",
        callers=(
            Caller(
                "_recommend/__init__.py",
                "_candidates",
                "`{path}`: `_candidates` (the recommendation with or without one option), ",
            ),
            Caller(
                "_recommend/__init__.py",
                "_remeasure",
                "`_remeasure` (the selected candidate with or without one option)",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "how the recommender fills a text with the signals of a schema: the counts and facts by name, an empty "
            "fact written as `none`"
        ),
        homes=(Home("_recommend/_rules.py", "format_text"),),
        core="`_recommend/_rules.py:format_text`",
        callers=(
            Caller(
                "_recommend/_report.py",
                "_signal_lines",
                (
                    "`{path}`: the rule texts of an option (reason, caveats) and the rows of the schema "
                    "summary (`_signal_lines`); "
                ),
            ),
            Caller("_recommend/_report.py", "_option_payload", "`{path}:_option_payload` (JSON)"),
            Caller("_recommend/_report.py", "_option_lines"),
        ),
    ),
    DecisionHome(
        decision=(
            "how a text report of the command line wraps a paragraph: lines of at most 100 columns, never broken at a "
            "hyphen, the first line and the others each after its indent"
        ),
        homes=(Home("_message_text.py", "wrapped_lines"),),
        core="`_message_text.py:wrapped_lines`",
        callers=(
            Caller(
                "_recommend/_report.py",
                note="`{path}` (the rule texts, trial effects and footnotes, the changes of a migration, the notes), ",
            ),
            Caller(
                "_registry_render.py",
                "_render_registry_table",
                "`{path}:_render_registry_table` (the notes of `--list-experimental`), ",
            ),
            Caller(
                "_config_export.py", "_written_text", "`{path}:_written_text` (the notes of `--write-pyproject-config`)"
            ),
        ),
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
        callers=(
            Caller(
                "_json_output.py",
                "schema_document",
                (
                    "none: the callers pass their row; `scripts/build_model_metadata_schema.py` builds the "
                    "static model metadata schema through `schema_document`"
                ),
            ),
            Caller("layer:shared"),
        ),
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
        callers=(
            Caller(
                "_structured_output.py",
                "generation_output_json",
                "none: the payload constructions unpack it (`{path}`: `generation_output_json`, ",
            ),
            Caller("_structured_output.py", "command_output_json", "`command_output_json`, "),
            Caller("_structured_output.py", "check_output_json", "`check_output_json`; "),
            Caller("prompt.py", "_generate_prompt_json", "`{path}:_generate_prompt_json`; "),
            Caller("_recommend/_report.py", "recommendation_payload", "`{path}:recommendation_payload`), and "),
            Caller(
                "__main__.py",
                "_write_batch_json_spool",
                (
                    "`{path}:_write_batch_json_spool` writes the head of the batch document from it through "
                    "`write_streamed_json`"
                ),
            ),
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
        callers=(
            Caller(
                "parser/base.py", "Parser._build_model_metadata", "none: `{path}:Parser._build_model_metadata` and "
            ),
            Caller("model_metadata.py", "dump_model_metadata", "`{path}:dump_model_metadata` call it"),
        ),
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
            Caller("deprecations.py", note="`{path}` and "),
            Caller(
                "experimental.py", note="`{path}` keep their data, sort order, cells and details and give their page; "
            ),
            Caller("__main__.py", "_print_registry", "`{path}:_print_registry` (the `--list-*` output); "),
            Caller(
                "preset.py",
                "render_presets_json",
                "`{path}:render_presets_json` writes its own entries through `_render_registry_json`",
            ),
        ),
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
        callers=(
            Caller(
                "__main__.py",
                "_skill_options_given",
                "`{path}` (the argv and parsed fast paths, `_skill_options_given`, ",
            ),
            Caller("__main__.py", "_command_output", "`_command_output`), "),
            Caller("_option_table.py", note="`{path}` (the option's choices and metavar), "),
            Caller("prompt.py", "PROMPT_GUIDANCE_SECTIONS", "`{path}:PROMPT_GUIDANCE_SECTIONS` (the list of names)"),
            Caller("__main__.py", "_json_schema_path"),
            Caller("__main__.py", "_print_json_schema"),
        ),
    ),
    DecisionHome(
        decision=(
            "targets: whether a type admits None and how None is stripped (the target half of the null row above; a "
            "target never inspects members for `NoneType`)"
        ),
        homes=(Home("model/_decisions/nullability.py", "written_annotation_null"),),
        core="`model/_decisions/nullability.py` (`written_annotation_null` for an annotation the document writes)",
        callers=(
            Caller("_target_types.py", "admits_none", "`{path}` (`admits_none`, "),
            Caller("_target_types.py", "present", "`present`, "),
            Caller("_target_types.py", "without_none", "`without_none`, "),
            Caller("_target_types.py", "TypeTables.takes_null", "`TypeTables.takes_null` over the frozen views; "),
            Caller(
                "_target_types.py", "sole_present", "`sole_present`, the one member of a union besides None, which "
            ),
            Caller("_target_types.py", "TypeTables.unwrapped", "`{path}:TypeTables.unwrapped`, "),
            Caller("_client/model_facts.py", "ModelFacts.unwrapped", "`{path}` (`ModelFacts.unwrapped`, "),
            Caller("_client/model_facts.py", "ModelFacts.model", "`ModelFacts.model`, "),
            Caller("_client/model_facts.py", "ModelFacts.present", "`ModelFacts.present`) and "),
            Caller("_fastapi/plan.py", "Planner.member", "`{path}` (`Planner.member`, "),
            Caller("_fastapi/plan.py", "_constrained", "`_constrained`) unwrap a type by, and "),
            Caller(
                "_target_binding.py", "_SchemaUses.held", "`{path}` (`_SchemaUses.held`, the model a type holds, and "
            ),
            Caller("_target_binding.py", "_UseFacts.holder", "`_UseFacts.holder`) read the model a type holds by), "),
            Caller(
                "_target_binding.py",
                "_Binder.schema_null",
                "`{path}:_Binder.schema_null` (the null a merged schema's use keeps), ",
            ),
            Caller("types.py", "DataType.admits_none", "`{path}:DataType.admits_none`, "),
            Caller("types.py", "reference_names_nullable", "`{path}:reference_names_nullable`, "),
            Caller(
                "model/base.py",
                "DataModelFieldBase._field_null_source",
                "`{path}:DataModelFieldBase._field_null_source`",
            ),
        ),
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
            Caller("_json_schema.py", "literal_value_kind", "`{path}:literal_value_kind` (the kind row above), "),
            Caller(
                "_target_binding.py",
                "_UseFacts",
                "`{path}:_UseFacts` (the text of parameters, headers and forms, by the type each use binds), ",
            ),
            Caller(
                "_openapi_wire_plan.py",
                "LexicalKinds",
                "`{path}:LexicalKinds` (the batch reader of form members and parts, through ",
            ),
            Caller("_target_types.py", "TypeTables.member_kind", "`{path}:TypeTables.member_kind`), "),
            Caller(
                "_client/model_facts.py",
                "ModelFacts.field_types",
                ("`{path}:ModelFacts.field_types` and the pagination and socket readers of the `schema` vocabulary, "),
            ),
            Caller("_client/codec_plan.py", "_Planner.union", "`{path}:_Planner.union` (the `codec` vocabulary)"),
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
            Caller(
                "parser/_field_copies.py",
                "_copy_resolved_inherited_field",
                "`{path}:_copy_resolved_inherited_field` (both placeholder kinds); ",
            ),
            Caller(
                "parser/base.py",
                "Parser._apply_final_class_field_aliases",
                "`{path}:Parser._apply_final_class_field_aliases`; ",
            ),
            Caller(
                "parser/_passes/_shared.py",
                "override_required_field",
                "`{path}:override_required_field` (its plain copy); ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "build_missing_required_field",
                "`{path}:build_missing_required_field` (also its copy of an inherited field); ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser", "`{path}:JsonSchemaParser`: "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.get_object_field",
                "`get_object_field` (the field's schema facts), ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_object_fields", "`parse_object_fields`, "),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_array_fields", "`parse_array_fields`, "),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_array", "`parse_array`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_root_type_with_context",
                "`_parse_root_type_with_context`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_multiple_types_with_properties",
                "`_parse_multiple_types_with_properties`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser.parse_enum", "`parse_enum`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._build_all_of_ref_root_model",
                "`_build_all_of_ref_root_model`; ",
            ),
            Caller("parser/graphql.py", "GraphQLParser", "`{path}:GraphQLParser`: "),
            Caller("parser/graphql.py", "GraphQLParser.parse_field", "`parse_field`, "),
            Caller("parser/graphql.py", "GraphQLParser._typename_field", "`_typename_field`, "),
            Caller("parser/graphql.py", "GraphQLParser.parse_enum_as_enum_class", "`parse_enum_as_enum_class`, "),
            Caller("parser/graphql.py", "GraphQLParser._parse_enum_as_root", "`_parse_enum_as_root`, "),
            Caller("parser/graphql.py", "GraphQLParser.parse_union", "`parse_union`, "),
            Caller(
                "parser/graphql.py", "GraphQLParser._resolve_typename_collisions", "`_resolve_typename_collisions`; "
            ),
            Caller(
                "parser/_passes/modules.py", "apply_discriminator_type", "`{path}:apply_discriminator_type` (through "
            ),
            Caller(
                "parser/_passes/modules.py",
                "DiscriminatorHost",
                "`DiscriminatorHost`); `uses_default_with_required` readers: ",
            ),
            Caller(
                "parser/base.py",
                "Parser._effective_default_state",
                ("`Parser._effective_default_state` (the fields the JSON Schema, OpenAPI and GraphQL parsers build), "),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_object_common_part",
                "`JsonSchemaParser._parse_object_common_part`, ",
            ),
            Caller(
                "parser/_rw_split.py",
                "collect_inherited_fields_for_request_response",
                "`{path}`: `collect_inherited_fields_for_request_response`, ",
            ),
            Caller("parser/_rw_split.py", "get_raw_inherited_fields", "`get_raw_inherited_fields`, "),
            Caller(
                "parser/_passes/_shared.py", "apply_inherited_field_default", "`{path}:apply_inherited_field_default`, "
            ),
            Caller(
                "parser/_passes/plans.py",
                "flatten_base_layouts",
                "`{path}:flatten_base_layouts`; the placeholder copy of ",
            ),
            Caller(
                "parser/_passes/_shared.py",
                "override_required_field",
                "`override_required_field` without a class keeps its default whether or not the copy is required",
            ),
            Caller("model/__init__.py", "get_data_model_types"),
        ),
        unrouted=(
            Caller(
                "model/pydantic_v2/base_model.py",
                "BaseModel.create_typed_extra_field",
                (
                    "; not routed: the copy `OpenAPIParser.parse_object_fields` rebuilds from a field's "
                    "`__dict__`, and the typed extra field of `{path}:BaseModel.create_typed_extra_field`"
                ),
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
            Caller(
                "model/base.py",
                "_effective_field_owners",
                (
                    "`{path}`: `_effective_field_owners` (a model's fields, the class variables as rows "
                    "`declared` or `no-place`, the fields of bases as rows `collected` or `nearest` of "
                    "`DataModel._BASE_FIELDS`), "
                ),
            ),
            Caller("model/base.py", "python_base_classes", "`python_base_classes`, "),
            Caller("model/base.py", "DataModel.iter_all_fields", "`DataModel.iter_all_fields`, "),
            Caller(
                "model/base.py",
                "sort_data_models_for_mro",
                "`sort_data_models_for_mro` (its `c3_merge` names the core's); ",
            ),
            Caller("parser/_passes/_shared.py", "takes_positional_place", "`{path}:takes_positional_place`; "),
            Caller("parser/_passes/settle.py", "sort_base_classes_for_mro", "`{path}:sort_base_classes_for_mro`; "),
            Caller(
                "parser/_passes/cross_module.py",
                "flatten_conflicting_final_layouts",
                "`{path}:flatten_conflicting_final_layouts` (the models with fewer ancestors first); ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "linearize_inherited_schema_refs",
                "`{path}`: `linearize_inherited_schema_refs` and ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "sort_inherited_base_classes_for_mro",
                "`sort_inherited_base_classes_for_mro` (raw schemas, `first-head`); rule `python`: ",
            ),
            Caller(
                "parser/_inheritance_check.py",
                "check_model_inheritance",
                "`{path}:check_model_inheritance` (behind `Parser._check_model_inheritance`), ",
            ),
            Caller("_target_binding.py", "_Models.field_bindings", "`{path}:_Models.field_bindings`"),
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
        callers=(
            Caller(
                "parser/_inherited_schemas.py",
                "get_inherited_property_map",
                "`{path}`: `get_inherited_property_map` and ",
            ),
            Caller("parser/_inherited_schemas.py", "model_declarations", "`model_declarations` (row `c3`), "),
            Caller(
                "parser/_inherited_schemas.py",
                "get_inherited_property_order",
                "`get_inherited_property_order` (row `ancestor-first`), ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "get_inherited_field_schema",
                (
                    "`get_inherited_field_schema` (row `c3` under "
                    "`--read-inherited-property-schemas-in-mro-order`, else row `legacy-dfs-inline-first`: "
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._inherited_declaration_row",
                "`{path}:JsonSchemaParser._inherited_declaration_row`); ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_inherited_field_type",
                (
                    "`JsonSchemaParser._get_inherited_field_type` (row `legacy-direct-then-grandparents`: the "
                    "generated fields of the parents' parents)"
                ),
            ),
        ),
        unrouted=(
            Caller(
                "parser/_rw_split.py",
                "join_rw_model_property_flags",
                (
                    "; not routed, open: `{path}:join_rw_model_property_flags` (the read/write flags of a "
                    "schema, from its members as written) and "
                ),
            ),
            Caller(
                "parser/_schema_validators.py",
                "get_input_names_by_property",
                (
                    "`{path}:get_input_names_by_property` (the names a base without a model declares, from "
                    "its own `properties` alone); not this rule: "
                ),
            ),
            Caller(
                "parser/_rw_split.py",
                "collect_inherited_fields_for_request_response",
                (
                    "`{path}:collect_inherited_fields_for_request_response`, which reads the C3 order and "
                    "takes for each name the first schema whose own fields hold it, also one that only "
                    "requires the property or whose fields are enum members, where the property map names the "
                    "schema that declares it"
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
            Caller(
                "_target_binding.py",
                "_applied_configuration",
                ("`{path}:_applied_configuration`, recorded once as `FinalModelSymbol.extra` and `.by_name`; read by "),
            ),
            Caller("_openapi_codec_plan.py", "extras_symbols", "`{path}` (`extras_symbols`), "),
            Caller("_fastapi/plan.py", note="`{path}` (form members by field name) and "),
            Caller(
                "_target_binding.py",
                "_held",
                (
                    "`{path}:_held` (what a class takes of the other properties its schema gives, read as "
                    "`TextShape.additional`, `EncodingFacts.declared` and `PartFacts.extra`; a reader that "
                    "keeps the parts itself reads the schema's `PartFacts.loose`)"
                ),
            ),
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
        callers=(
            Caller("_target_module.py", "TargetModule", "`{path}:TargetModule`, "),
            Caller("_target_module.py", "TypeComposer", "`{path}:TypeComposer` (text of support compositions)"),
        ),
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
            Caller("_target_binding.py", "_BUILTINS", "`{path}:_BUILTINS` (the `BuiltinType` of each), "),
            Caller("_target_module.py", "_BUILTINS", "`{path}:_BUILTINS` (the names "),
            Caller("_target_module.py", "TargetModule", "`TargetModule` reserves)"),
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
            Caller("_client/plan.py", "Planner.resolved", "`{path}:Planner.resolved`, "),
            Caller(
                "_fastapi/plan.py",
                "Planner.selected",
                (
                    "`{path}:Planner.selected` (each target keeps only its own forms and its own rules where "
                    "they differ), "
                ),
            ),
            Caller(
                "_client/tools.py",
                "plan_tools",
                "`{path}:plan_tools` (a tool's description, the docstring of its method)",
            ),
            Caller("_client/codec_plan.py", "plan_client_codecs"),
            Caller("_client/plan.py", "Planner.media"),
            Caller("_client/plan.py", "Planner.raise_problems"),
            Caller("_client/plan.py", "_coded"),
            Caller("_client/render.py", "_Resources.docstring"),
            Caller("_client/security.py", "SecurityPlanner.credentials"),
            Caller("_fastapi/plan.py", "Planner.bound"),
            Caller("_fastapi/plan.py", "Planner.json_null"),
            Caller("_fastapi/plan.py", "Planner.media"),
            Caller("_fastapi/plan.py", "Planner.plan"),
            Caller("_fastapi/plan.py", "Planner.raise_problems"),
            Caller("_fastapi/plan.py", "Planner.use"),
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
            Caller("_client/codec_plan.py", "CodecRuntime.modules", "`{path}:CodecRuntime.modules`, "),
            Caller("_client/codec_render.py", note="`{path}` (the model bindings' import and codec arguments), "),
            Caller("_client/runtime.py", "Capabilities.modules", "`{path}:Capabilities.modules`, "),
            Caller("_fastapi/render.py", "ServerRenderer.runtime", "`{path}` (`ServerRenderer.runtime`, "),
            Caller("_fastapi/render.py", "_declared", "`_declared`), "),
            Caller("_client/render.py", "_Tools.result", "`{path}:_Tools.result` (the codec of a tool's result)"),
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
            Caller("_openapi_wire_plan.py", "_WirePlanner", "`{path}` (`_WirePlanner`, "),
            Caller("_openapi_wire_plan.py", "_parameter", "`_parameter`), "),
            Caller("_client/plan.py", "Planner", "`{path}:Planner`, "),
            Caller("_client/security.py", "_scheme", "`{path}:_scheme`, "),
            Caller("_fastapi/plan.py", "Planner", "`{path}:Planner` and "),
            Caller("_fastapi/plan.py", "_unresolved", "`_unresolved`; the symbol and member tables through "),
            Caller("_target_types.py", "TypeTables", "`{path}:TypeTables` ("),
            Caller(
                "_target_types.py",
                "TypeTables.of",
                "`of`, built once per target with its uses by identity and scheme catalogues by ",
            ),
            Caller("_openapi_wire_plan.py", "BatchTables", "`{path}:BatchTables`, which the wire planner, "),
            Caller("_client/model_facts.py", "ModelFacts", "`{path}:ModelFacts` (which also keeps the target's "),
            Caller("_target_binding.py", "_SchemaUses.schema_uses", "`schema_uses`), the planners and "),
            Caller("_client/security.py", "SecurityPlanner", "`{path}:SecurityPlanner` read, and once in "),
            Caller("_target_binding.py", "_Models", "`{path}:_Models` over the tables the binder fills; "),
            Caller(
                "_target_types.py",
                "TypeTables.wrapped",
                (
                    "`TypeTables.wrapped`, the one step through an alias or root model, given the symbols "
                    "seen and the `through` row ("
                ),
            ),
            Caller("_target_types.py", "is_wrapper", "`is_wrapper`, "),
            Caller("_target_types.py", "is_alias", "`is_alias`), for every recursive reader of "),
            Caller("_target_types.py", note="`{path}`, "),
            Caller("_client/model_facts.py", note="`{path}`, "),
            Caller("_client/codec_plan.py", note="`{path}`, "),
            Caller("_client/pagination.py", note="`{path}` and "),
            Caller("_fastapi/plan.py", note="`{path}`)"),
            Caller("_client/security.py", "_feature"),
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
        callers=(
            Caller("_target_binding.py", "_SchemaUses.use", "`{path}:_SchemaUses.use` (every use it binds), "),
            Caller("_target_binding.py", "_SchemaUses.own_use", "`_SchemaUses.own_use` (the lookups of "),
            Caller("_target_binding.py", "_SchemaUses.extras", "`_SchemaUses.extras` and "),
            Caller("_target_binding.py", "_SchemaUses.helper_uses", "`_SchemaUses.helper_uses`)"),
        ),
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
            Caller(
                "_openapi_wire_plan.py",
                "_headers",
                "`{path}:_headers` (the headers of the responses, then the requested encoding headers); ",
            ),
            Caller("_client/plan.py", "Planner.part_media", "`{path}`: `Planner.part_media`, "),
            Caller("_client/plan.py", "Planner._headers", "`Planner._headers`, "),
            Caller("_client/plan.py", "Planner.media_list", "`Planner.media_list`, "),
            Caller("_client/plan.py", "_encoded", "`_encoded`, "),
            Caller("_client/plan.py", "encoding_header_uses", "`encoding_header_uses`, "),
            Caller("_client/plan.py", "style_uses", "`style_uses`, "),
            Caller("_client/plan.py", "form_uses", "`form_uses`; "),
            Caller("_fastapi/plan.py", "invalid_links", "`{path}`: `invalid_links`, `MediaSpec.encodings`, "),
            Caller("_fastapi/plan.py", "Planner.body", "`Planner.body`, "),
            Caller("_fastapi/plan.py", "Planner.response", "`Planner.response`"),
            Caller("_client/target.py", "_kept"),
            Caller("_openapi_wire_plan.py", "_unnamed"),
            Caller("_openapi_wire_plan.py", "media_encodings"),
        ),
        unrouted=(
            Caller(
                "_openapi_wire_plan.py",
                "operation_uses",
                (
                    "; left out: the children a use walk descends into, every kind but encodings "
                    "(`{path}:operation_uses`), the content of a content parameter, its first child ("
                ),
            ),
            Caller(
                "_openapi_wire_plan.py",
                "_content_parameter",
                (
                    "`{path}:_content_parameter`), and the encodings of a media that need a header only parts "
                    "carry, which read every child of the media ("
                ),
            ),
            Caller("_client/plan.py", "Planner.media", "`{path}:Planner.media`)"),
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
        callers=(
            Caller(
                "_openapi_wire_plan.py", "_parameter", "`{path}`: `_parameter` (the location of the parameter) and "
            ),
            Caller(
                "_openapi_wire_plan.py",
                "_encoding",
                "`_encoding` (a member of a form is a query parameter, whose cookie style the plan refuses)",
            ),
        ),
        unrouted=(
            Caller(
                "_fastapi/plan.py",
                "_planned",
                "; left out: whether an encoding's written facts differ from the defaults (`{path}:_planned`, ",
            ),
            Caller(
                "_client/plan.py",
                "_encoded",
                "`{path}:_encoded`: the first encoding of a multipart response no builtin reader applies)",
            ),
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
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._walk_schema_objects",
                "the walkers of `{path}` (`_walk_schema_objects`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._version_checked_subschemas",
                "`_version_checked_subschemas`), ",
            ),
            Caller("parser/_schema_refs.py", "walk_ref_cycle", "`{path}:walk_ref_cycle` and "),
            Caller(
                "parser/_schema_documents.py",
                "iter_schema_resource_children",
                "`{path}` (`iter_schema_resource_children`, and ",
            ),
            Caller(
                "parser/_schema_documents.py",
                "_searched",
                "`_searched` of row `legacy-external-anchor-search`, through `subschema_entries`), ",
            ),
            Caller(
                "parser/_schema_graph.py",
                "walk_schema_resources",
                "`{path}:walk_schema_resources` (the schemas it passes over, through `subschema_entries`), ",
            ),
            Caller(
                "parser/_schema_reading.py",
                "_DOCUMENT_KEYWORDS",
                (
                    "`{path}:_DOCUMENT_KEYWORDS` (the other keywords of a document object by what their "
                    "values hold, read through the views `_NON_SCHEMA_KEYWORDS` of the read of a whole document, "
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._named_entry_maps",
                (
                    "`{path}:JsonSchemaParser._named_entry_maps` of its named entry maps and "
                    "`_REF_EDGE_KEYWORDS` of `$ref` edges) and their keyword tables; through `json_nodes`: "
                ),
            ),
            Caller("parser/xmlschema.py", "_schema_dicts", "`{path}:_schema_dicts`, "),
            Caller("_input_model_transport.py", note="`{path}`, "),
            Caller("input_model_result.py", note="`{path}`, "),
            Caller("_client/protocols.py", "_literal_problem", "`{path}:_literal_problem`, "),
            Caller("_recommend/_metrics.py", "_collect_words", "`{path}:_collect_words`; "),
            Caller("parser/_schema_object.py", "_locate_dump", "`{path}:_locate_dump`, "),
            Caller("parser/_intersection.py", note="`{path}`, "),
            Caller(
                "_fastapi/source_document.py", "SourceDocument.schema_member", "`{path}:SourceDocument.schema_member`, "
            ),
            Caller("input_model.py", note="`{path}`, "),
            Caller("_recommend/_signals.py", note="`{path}`, "),
            Caller("_recommend/_metrics.py", note="`{path}`, "),
            Caller("_generation.py", "is_schema", "`{path}:is_schema`"),
            Caller("layer:parser"),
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
            Caller(
                "parser/base.py",
                "Parser._run_with_suppressed_warnings",
                ("`{path}:Parser._run_with_suppressed_warnings` (the hook the settle passes call for a retry parse), "),
            ),
            Caller(
                "_generation.py", "_parse_again", "`{path}:_parse_again` (the category its caller names, or none), "
            ),
            Caller("_recommend/_trial.py", "_run_candidate", "`{path}:_run_candidate`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._typed_model_children",
                "`{path}:JsonSchemaParser._typed_model_children` (the extra items type of a key model), ",
            ),
            Caller(
                "parser/_inherited_schemas.py",
                "model_schema_at",
                (
                    "`{path}:model_schema_at` (the merge an inherited `$ref` with siblings is read as, whose "
                    "parse reports its warnings)"
                ),
            ),
            Caller("layer:entrypoint"),
            Caller("layer:parser"),
            Caller("layer:shared"),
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
        callers=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._warn_unsatisfiable",
                "`{path}`: `JsonSchemaParser._warn_unsatisfiable`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._warn_untaken_patterns", "`_warn_untaken_patterns`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._warn_closed_pattern_properties",
                "`_warn_closed_pattern_properties`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._warn_inexact_object_map", "`_warn_inexact_object_map`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._enum_positions_outside_const",
                "`_enum_positions_outside_const`",
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "which frames a warning's `stacklevel` and the caller of `Parser.parse()` skip: the wrappers that "
            "`--debug` puts around the functions it traces"
        ),
        homes=(Home("_warning_control.py", "is_tracer_frame"),),
        core="`_warning_control.py:is_tracer_frame`",
        callers=(
            Caller("parser/_pipeline.py", "parse_caller", "`{path}:parse_caller`, "),
            Caller("parser/_passes/_warnings.py", "warn_as_module", "`{path}:warn_as_module`"),
        ),
    ),
    DecisionHome(
        decision=(
            "which module the filters of a warning match, for code that moved out of a public module: the module "
            "it came from, and the package for a frame in the generation core"
        ),
        homes=(Home("_warning_control.py", "warn_at_frame"),),
        core="`_warning_control.py:warn_at_frame`",
        callers=(
            Caller("_warning_control.py", "warn_as_public", "`{path}:warn_as_public`, "),
            Caller("parser/_pipeline.py", "warn_at_parse_caller", "`{path}:warn_at_parse_caller`, "),
            Caller("parser/_passes/_warnings.py", "warn_as_module", "`{path}:warn_as_module`"),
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
            Caller(
                "_client/pagination.py",
                note=(
                    "the client helper checks (`{path}`, `polling.py`, `streams.py`, `protocols.py`, "
                    "`codec_plan.py`), the target option checks ("
                ),
            ),
            Caller("base_config.py", note="`{path}`, "),
            Caller("__main__.py", note="`{path}`, "),
            Caller("_api_generation.py", note="`{path}`, "),
            Caller("_target_render.py", note="`{path}`), the client README ("),
            Caller("_client/render.py", note="`{path}`), the prompt ("),
            Caller("prompt.py", note="`{path}`), the Pydantic floor and Decimal default warnings ("),
            Caller("_requirements.py", "pydantic_floor_message", "`{path}:pydantic_floor_message`, "),
            Caller(
                "parser/_passes/imports.py",
                "warn_about_decimal_defaults",
                "`{path}:warn_about_decimal_defaults`), and ",
            ),
            Caller("parser/jsonschema.py", note="`{path}` (the shifted enum entries, the inexact object maps)"),
            Caller("_client/protocols.py"),
            Caller("_client/codec_plan.py"),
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
            Caller("__main__.py", note="the target option checks (`{path}`, "),
            Caller("_client/protocol_plan.py", note="`{path}`), the recommender ("),
            Caller("_recommend/__init__.py", note="`{path}`, "),
            Caller("_recommend/_report.py", note="`{path}`), the dropped constraint warnings ("),
            Caller("model/base.py", note="`{path}`, "),
            Caller("model/pydantic_v2/base_model.py", note="`{path}`), "),
            Caller(
                "parser/_passes/imports.py", "warn_about_decimal_defaults", "`{path}:warn_about_decimal_defaults`, "
            ),
            Caller(
                "parser/_passes/settle.py",
                "warn_about_unmatched_model_name_keys",
                "`{path}:warn_about_unmatched_model_name_keys`, ",
            ),
            Caller("parser/jsonschema.py", note="`{path}` (the shifted enum entries)"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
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
            Caller(
                "_debug.py",
                "enable_debug_message",
                "the missing-extra errors and warnings (`{path}:enable_debug_message`, ",
            ),
            Caller("http.py", "_get_http_stack", "`{path}:_get_http_stack`, "),
            Caller("watch.py", "_get_watchfiles", "`{path}:_get_watchfiles`, "),
            Caller("format.py", "CodeFormatter._find_ruff_path", "`{path}:CodeFormatter._find_ruff_path`, "),
            Caller(
                "parser/openapi.py", "OpenAPIParser.parse_raw", "`{path}:OpenAPIParser.parse_raw` (`--validation`), "
            ),
            Caller("parser/protobuf.py", note="`{path}`, "),
            Caller("parser/graphql.py", note="`{path}`), the help of `--url`, `--formatters` and `--debug` ("),
            Caller("_option_table.py", note="`{path}`), the `extra.httpx2` entry of "),
            Caller("experimental.py", note="`{path}`"),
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
            Caller(
                "deprecations.py", "cli_migration_warning_scope", "the scopes `{path}:cli_migration_warning_scope`, "
            ),
            Caller("_naming_hint.py", "naming_hint_scope", "`{path}:naming_hint_scope`, "),
            Caller(
                "reference.py",
                "unmatched_model_name_keys_unreported",
                "`{path}:unmatched_model_name_keys_unreported`, ",
            ),
            Caller("parser/base.py", "dropped_constraints_recorded", "`{path}:dropped_constraints_recorded`, "),
            Caller("parser/_passes/_state.py", "pydantic_floors_recorded", "`{path}:pydantic_floors_recorded`, "),
            Caller("_parse_memo.py", "rendering_memo", "`{path}:rendering_memo` and "),
            Caller("watch_dependencies.py", "WatchDependencies.generation", "`{path}:WatchDependencies.generation`; "),
            Caller(
                "parser/base.py",
                "Parser.parse",
                (
                    "`{path}`: `Parser.parse` (the schema graph, the render plans, the memo and the caller "
                    "frame of a parse) and "
                ),
            ),
            Caller(
                "parser/base.py",
                "Parser._finalize_modules",
                "`Parser._finalize_modules` (those of them no parse has set); ",
            ),
            Caller("model/base.py", note="`{path}` (the constructor-ordering flags)"),
            Caller("layer:input-model"),
            Caller("layer:parser-passes"),
            Caller("layer:shared"),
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
            Caller("model/base.py", note="none: the field plans of `{path}`, "),
            Caller("model/dataclass.py", note="`{path}`, "),
            Caller("model/msgspec.py", note="`{path}`, "),
            Caller("model/pydantic_base.py", note="`{path}`, "),
            Caller("model/pydantic_v2/base_model.py", note="`{path}` and "),
            Caller("model/pydantic_v2/dataclass.py", note="`{path}` import them"),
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
            Caller("parser/_passes/settle.py", "_named_model_path", "`{path}:_named_model_path`, "),
            Caller(
                "parser/base.py",
                "Parser._model_metadata",
                "`{path}:Parser._model_metadata`, the lone surrogate refusals (",
            ),
            Caller(
                "model/msgspec.py",
                "Struct._validate_renamed_field_names",
                "`{path}:Struct._validate_renamed_field_names`, ",
            ),
            Caller(
                "parser/_passes/imports.py",
                "reject_lone_surrogates_pydantic_reads",
                "`{path}:reject_lone_surrogates_pydantic_reads`), the warnings of the union rows of an allOf (",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._warn_dropped_union",
                "`{path}:JsonSchemaParser._warn_dropped_union`)",
            ),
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
        callers=(
            Caller(
                "parser/_schema_documents.py",
                "parse_converted_sources",
                (
                    "the parsers' `parse_raw`: JSON Schema, Avro and XML Schema "
                    "(`{path}:parse_converted_sources`), OpenAPI and its `api` scope, Protocol Buffers, AsyncAPI"
                ),
            ),
        ),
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
            Caller(
                "_source.py",
                "_load_parser_source_data_from_path_bytes",
                "`{path}`: `_load_parser_source_data_from_path_bytes`, ",
            ),
            Caller("_source.py", "_load_cached_parser_source_data", "`_load_cached_parser_source_data`, "),
            Caller("_source.py", "_store_parser_source_data", "`_store_parser_source_data`; "),
            Caller(
                "parser/xmlschema.py", "_load_xml_schema_data_from_path", "`{path}:_load_xml_schema_data_from_path`; "
            ),
            Caller("http.py", "_HTTPFetchSession", "`{path}:_HTTPFetchSession`: "),
            Caller("http.py", "_HTTPFetchSession.get_ips_from_host", "`get_ips_from_host`, "),
            Caller("http.py", "_HTTPFetchSession.get_response", "`get_response` (which closes the clients it drops); "),
            Caller(
                "model/base.py",
                "_refresh_custom_template_paths",
                (
                    "`{path}:_refresh_custom_template_paths` (which forgets the dependencies of the "
                    "directories it drops)"
                ),
            ),
            Caller("_source.py"),
            Caller("model/base.py", "_MissingCustomTemplateState.reset"),
            Caller("parser/xmlschema.py"),
        ),
        unrouted=(
            Caller(
                "_runtime/protocols/cache_stores.py",
                "_Entries",
                ("; left out: `{path}:_Entries`, which generated packages copy and which never imports the generator"),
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
            Caller("_reference_graph.py", "ReferenceGraph.reached", "`{path}`: `ReferenceGraph.reached`, "),
            Caller("_reference_graph.py", "ReferenceGraph.preorder", "`ReferenceGraph.preorder`, "),
            Caller("_reference_graph.py", "walk_graph", "`walk_graph`; "),
            Caller("_recommend/_signals.py", "_reachable", "`{path}`: `_reachable`, "),
            Caller("_recommend/_signals.py", "_walk_components", "`_walk_components`; "),
            Caller(
                "parser/_passes/plans.py",
                "flatten_conflicting_base_layouts",
                "`{path}:flatten_conflicting_base_layouts`; ",
            ),
            Caller(
                "parser/graphql.py",
                "GraphQLParser._resolve_typename_collisions",
                "`{path}:GraphQLParser._resolve_typename_collisions`; ",
            ),
            Caller("_client/target.py", "_HelperDigests.contract", "`{path}:_HelperDigests.contract`; "),
            Caller("input_model.py", "_native_generic_field_paths", "`{path}:_native_generic_field_paths`; "),
            Caller(
                "model/pydantic_v2/base_model.py",
                "has_lookaround_pattern",
                (
                    "`{path}:has_lookaround_pattern` (the models whose patterns a Pydantic dataclass reads, "
                    "row `legacy-dataclass-follows-every-reference`); "
                ),
            ),
            Caller(
                "parser/_passes/_import_edges.py",
                "init_loads",
                "`{path}:init_loads` (the modules a package's `__init__.py` loads)",
            ),
            Caller("layer:output-model"),
            Caller("layer:parser"),
            Caller("layer:parser-passes"),
            Caller("layer:shared"),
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
            Caller(
                "model/pydantic_v2/base_model.py",
                "models_reaching_string_pattern_aliases",
                (
                    "`{path}:models_reaching_string_pattern_aliases` (the models that reach a type alias "
                    "keeping a string pattern); "
                ),
            ),
            Caller(
                "_openapi_codec_plan.py",
                "extras_symbols",
                (
                    "`{path}:extras_symbols` (the models whose values reach a Pydantic dataclass that allows "
                    "extra members); "
                ),
            ),
            Caller(
                "parser/base.py",
                "Parser.__get_resolve_reference_action_parts",
                (
                    "`{path}:Parser.__get_resolve_reference_action_parts` (the models a rebuild call names: "
                    "those with a forward reference and the models below them)"
                ),
            ),
            Caller("layer:output-model"),
            Caller("layer:parser-passes"),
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
            Caller(
                "parser/_schema_refs.py",
                "read_ref_value",
                "`{path}:read_ref_value` (the value a reference key names, the row below); ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._ref_document_context",
                "`{path}:JsonSchemaParser._ref_document_context`; ",
            ),
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser._reference_target",
                "`{path}:ApiOpenAPIParser._reference_target`",
            ),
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
            Caller("parser/_schema_refs.py", "key_node", "`{path}`: `key_node` and "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_ref_raw_schema",
                "`{path}:JsonSchemaParser._get_ref_raw_schema` (as a schema), ",
            ),
            Caller("parser/_schema_refs.py", "ref_schema_exists", "`ref_schema_exists`, "),
            Caller(
                "parser/_schema_refs.py",
                "ref_cycle_document",
                "`ref_cycle_document` (row `legacy-cycle-through-scalar`); ",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser.get_ref_model",
                "`{path}:OpenAPIParser.get_ref_model` (row `legacy-split-pointer-tokens`); ",
            ),
            Caller(
                "parser/asyncapi.py",
                "AsyncAPIParser._resolve_asyncapi_ref",
                (
                    "`{path}:AsyncAPIParser._resolve_asyncapi_ref` (row `legacy-drop-empty-tokens`, in the "
                    "document of its context, through `ref_fragment_tokens`: it parses at the tokens too); "
                    "the readers of a given tree: "
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_all_of_single_ref",
                (
                    "`{path}:JsonSchemaParser._parse_all_of_single_ref` (row "
                    "`legacy-all-of-ref-in-parsed-document`, without "
                    "`--read-single-allof-refs-in-their-documents`; with it, "
                ),
            ),
            Caller("parser/_schema_refs.py", "read_ref_value", "`read_ref_value`), "),
            Caller("parser/_schema_refs.py", "dynamic_ref_edges", "`{path}`: `dynamic_ref_edges`, "),
            Caller(
                "parser/_schema_refs.py",
                "parse_dynamic_specialization",
                "`parse_dynamic_specialization` (the prepared tree), ",
            ),
            Caller(
                "parser/_schema_documents.py",
                "lenient_pointer_exists",
                "`{path}`: `lenient_pointer_exists` (the lenient tree), ",
            ),
            Caller("parser/_schema_documents.py", "reserved_targets", "`reserved_targets` (the prepared tree)"),
        ),
        unrouted=(
            Caller(
                "parser/_schema_documents.py",
                "ref_pointer_parts",
                (
                    "; left out: the readers of the parts of a key's pointer, split by the parser's reading "
                    "(`{path}:ref_pointer_parts`, the lookup and the reference parts of `_split_json_pointer`): "
                ),
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser", "`{path}:JsonSchemaParser`: "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_pointer_ref", "`_parse_pointer_ref`, "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_base_stand_in", "`_parse_base_stand_in` and "),
            Caller("parser/jsonschema.py", "JsonSchemaParser.resolve_ref", "`resolve_ref` (for "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_file", "`_parse_file`), which parse at them, and "),
            Caller(
                "parser/_schema_refs.py",
                "recursive_ref_target",
                "`{path}:recursive_ref_target` (tokens only); the `api` scope (",
            ),
            Caller("parser/openapi_scope.py", note="`{path}`, canonical tokens)"),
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
            Caller(
                "parser/_schema_refs.py",
                "schema_document_context",
                "`{path}:schema_document_context` (`ModelResolver.document_context`; ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._ref_document_context",
                "`{path}:JsonSchemaParser._ref_document_context`, ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._ref_file_context", "`_ref_file_context`, "),
            Caller("parser/jsonschema.py", "JsonSchemaParser.resolve_ref", "`resolve_ref`, "),
            Caller("parser/jsonschema.py", "JsonSchemaParser._home_context", "`_home_context`), "),
            Caller("parser/_schema_documents.py", "source_context", "`{path}:source_context` (the input sources), "),
            Caller(
                "parser/asyncapi.py",
                "AsyncAPIParser._resolve_asyncapi_ref",
                "`{path}:AsyncAPIParser._resolve_asyncapi_ref`, ",
            ),
            Caller(
                "parser/openapi.py", "OpenAPIParser._process_path_items", "`{path}:OpenAPIParser._process_path_items`; "
            ),
            Caller("parser/_schema_documents.py", "base_path_context", "`base_path_context`: "),
            Caller("parser/_schema_refs.py", "parse_ref_sites", "`{path}:parse_ref_sites`, "),
            Caller("parser/asyncapi.py", "AsyncAPIParser._asyncapi_context", "`AsyncAPIParser._asyncapi_context`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_object_common_part",
                "`JsonSchemaParser._parse_object_common_part`, ",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._get_discriminator_union_type",
                "`OpenAPIParser._get_discriminator_union_type`, ",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._load_references_of_parameter_models",
                (
                    "`OpenAPIParser._load_references_of_parameter_models`; not this rule: the public "
                    "`ModelResolver.current_base_path_context`, which resolves its argument on every call"
                ),
            ),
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
            Caller("parser/avro.py", "_AvroSchemaConverter._ref", "`{path}:_AvroSchemaConverter._ref`, "),
            Caller(
                "parser/protobuf.py",
                "_ProtobufDescriptorConverter._reference_schema",
                "`{path}:_ProtobufDescriptorConverter._reference_schema`, ",
            ),
            Caller("parser/xmlschema.py", "_XMLSchemaConverter", "`{path}:_XMLSchemaConverter` ("),
            Caller("parser/xmlschema.py", "_XMLSchemaConverter._ref", "`_ref`, "),
            Caller(
                "parser/xmlschema.py",
                "_XMLSchemaConverter._inherited_content_restriction",
                "`_inherited_content_restriction`), ",
            ),
            Caller(
                "parser/asyncapi.py",
                "_move_json_schema_definitions_to_components",
                "`{path}:_move_json_schema_definitions_to_components`; ",
            ),
            Caller("_json_schema.py", "_local_definition_ref_name", "`{path}`: `_local_definition_ref_name`, "),
            Caller("_json_schema.py", "_rewrite_local_definition_ref", "`_rewrite_local_definition_ref`; "),
            Caller(
                "input_model.py",
                "_transform_single_model_to_inheritance",
                "`{path}`: `_transform_single_model_to_inheritance`, ",
            ),
            Caller("input_model.py", "_InputModelDefinitions.normalize", "`_InputModelDefinitions.normalize`, "),
            Caller("input_model.py", "_load_model_schema", "`_load_model_schema`; "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._resolve_type_import_from_defs",
                "`{path}:JsonSchemaParser._resolve_type_import_from_defs`",
            ),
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
            Caller("parser/_schema_reading.py", "_numeric_type_domain", "`{path}:_numeric_type_domain`; "),
            Caller(
                "parser/_inherited_schemas.py", "is_inherited_type_narrowing", "`{path}:is_inherited_type_narrowing`; "
            ),
            Caller(
                "parser/_schema_validators.py",
                "_get_conditional_property_values",
                "`{path}:_get_conditional_property_values` (which also reads an integral float as an integer); ",
            ),
            Caller("parser/_intersection.py", "intersect_types", "`{path}`: `intersect_types`, "),
            Caller("parser/_intersection.py", "common_types", "`common_types`; "),
            Caller("_client/pagination.py", "_fits", "`{path}:_fits`"),
            Caller("layer:parser"),
            Caller("layer:parser-core"),
        ),
        unrouted=(
            Caller(
                "_runtime/model_codecs/media.py",
                note="; left out: `{path}`, which generated packages copy and which never imports the generator",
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
            Caller(
                "parser/_schema_object.py",
                "JsonSchemaObject.has_multiple_types",
                "`{path}:JsonSchemaObject.has_multiple_types`; ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._get_data_type", "`{path}`: `_get_data_type`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._build_constrained_type_union",
                "`_build_constrained_type_union`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_array_union_non_array_types",
                "`_get_array_union_non_array_types`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._should_skip_root_field_constraints_for_multiple_types",
                "`_should_skip_root_field_constraints_for_multiple_types`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._iter_non_object_union_types",
                "`_iter_non_object_union_types`; ",
            ),
            Caller("parser/_all_of_values.py", "_non_null_types", "`{path}`: `_non_null_types`, "),
            Caller(
                "parser/_all_of_values.py",
                "handle_allof_root_model_with_constraints",
                "`handle_allof_root_model_with_constraints`, ",
            ),
            Caller("parser/_all_of_values.py", "all_of_site_schema", "`all_of_site_schema`; "),
            Caller(
                "parser/_inherited_schemas.py",
                "merge_inherited_type_shape_dict",
                "`{path}:merge_inherited_type_shape_dict`; ",
            ),
            Caller("parser/_intersection.py", "_Reconciler._type", "`{path}:_Reconciler._type`; "),
            Caller(
                "parser/_value_keywords.py",
                "extract_const_enum_from_combined",
                "`{path}`: `extract_const_enum_from_combined`, ",
            ),
            Caller("parser/_value_keywords.py", "has_effective_constraints", "`has_effective_constraints`"),
            Caller("parser/_inherited_schemas.py", "copy_carries_override"),
            Caller("parser/_value_keywords.py", "_carried_constraints"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._with_open_enum_type"),
        ),
        unrouted=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._has_shared_numeric_union_constraints",
                (
                    "; left out: the tests of every listed type against a set that holds `null` (`{path}`: "
                    "`_has_shared_numeric_union_constraints`, "
                ),
            ),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._get_type_array_data_type", "`_get_type_array_data_type`; "
            ),
            Caller(
                "parser/_schema_reading.py",
                "_object_map_other_types",
                "`{path}:_object_map_other_types`) and the set of a parent's types (",
            ),
            Caller("parser/_inherited_schemas.py", note="`{path}`), which read no order; "),
            Caller("_client/pagination.py", note="`{path}`, which keeps `null` where the value writes it"),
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
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._iter_non_object_union_types",
                "`{path}`: `_iter_non_object_union_types` (the members beside an object model or map), ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._add_array_union_non_array_types",
                "`_add_array_union_non_array_types` (the members beside an array), ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._build_constrained_type_union",
                (
                    "`_build_constrained_type_union` (the members of a type list that take annotated aliases, "
                    "but an object with `propertyNames` or `patternProperties`)"
                ),
            ),
        ),
        unrouted=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_constrained_data_type",
                (
                    "; left out: the members beside an object map that keep their constraints "
                    "(`_get_constrained_data_type`, as "
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.get_data_type",
                "`get_data_type` maps the members of a type list)",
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
            Caller("parser/_passes/decide.py", "decide", "`{path}:decide` (the facts of the decision phase); "),
            Caller(
                "parser/_passes/modules.py", "name_inner_models_in_rules", "`{path}`: `name_inner_models_in_rules`, "
            ),
            Caller("parser/_passes/modules.py", "write_rule_aliases_as_classes", "`write_rule_aliases_as_classes`; "),
            Caller("parser/_passes/render_prep.py", "collect_live_models", "`{path}`: `collect_live_models`, "),
            Caller("parser/_passes/render_prep.py", "prepare_type_alias_fields", "`prepare_type_alias_fields`, "),
            Caller(
                "parser/_passes/render_prep.py",
                "decide_nested_model_default_factories",
                "`decide_nested_model_default_factories`; ",
            ),
            Caller("parser/_passes/imports.py", "remove_unused_models", "`{path}:remove_unused_models`"),
            Caller("parser/_passes/modules.py", "write_plain_aliases_for_recursive_models"),
            Caller("parser/_passes/render_prep.py", "settle_module_unused_models"),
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
            Caller("_runtime/client/operations.py", "_text", "`{path}:_text` (a text response), "),
            Caller("_runtime/client/raw.py", "_Raw._text", "`{path}:_Raw._text` (a raw response's text), "),
            Caller(
                "_runtime/client/multipart_responses.py",
                "_typed_text",
                "`{path}:_typed_text` (a form-data part read as text)",
            ),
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
            Caller(
                "_generation.py",
                "_prepare_generation_input",
                "`{path}:_prepare_generation_input` (a `--url` input, through the remote text cache), ",
            ),
            Caller(
                "_recommend/__init__.py",
                "_read_input",
                "`{path}:_read_input` (the `--url` input of `--recommend-options`), ",
            ),
            Caller(
                "parser/base.py",
                "Parser._get_text_from_url",
                (
                    "`{path}:Parser._get_text_from_url` (a remote reference, through the parser's session and "
                    "the remote text cache)"
                ),
            ),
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
            Caller(
                "dynamic.py",
                "_execute_multi_module",
                (
                    "the modules a dynamic multi-module run registered (`{path}:_execute_multi_module`), an "
                    "input model module loaded from a path ("
                ),
            ),
            Caller(
                "input_model.py",
                "_restore_path_module",
                "`{path}:_restore_path_module`) and the importer cache entry of the working directory (",
            ),
            Caller("input_model.py", "_cwd_import_scope", "`{path}:_cwd_import_scope`)"),
        ),
        unrouted=(
            Caller(
                "dynamic.py",
                "_execute_single_module",
                (
                    "; left out: a single dynamic module, registered only under a name no module holds, which "
                    "its run removes (`{path}:_execute_single_module`), and the parent package attribute a "
                    "failed formatter refresh puts back with `setattr` ("
                ),
            ),
            Caller("format.py", "_restore_watch_package", "`{path}:_restore_watch_package`)"),
        ),
    ),
    DecisionHome(
        decision=(
            "whether an annotation of an input model names a class itself: no generic alias or other special form "
            "(`get_origin` gives none) and a `type`"
        ),
        homes=(Home("input_model.py", "_plain_class"),),
        core="`input_model.py:_plain_class`",
        callers=(
            Caller("input_model.py", note="the walks of `{path}` over annotations: "),
            Caller("input_model.py", "_reached_classes", "`_reached_classes`, "),
            Caller("input_model.py", "_imported_python_type_expr", "`_imported_python_type_expr`, "),
            Caller("input_model.py", "_pydantic_generic_metadata", "`_pydantic_generic_metadata`, "),
            Caller("input_model.py", "_native_generic_field_paths", "`_native_generic_field_paths` and "),
            Caller(
                "input_model.py",
                "_exported_runtime_symbol",
                (
                    "`_exported_runtime_symbol`; not routed: the checks that take any class (`isinstance(tp, "
                    "type)` alone, for an enum, a model or a TypedDict)"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "whether an object is a Pydantic model class: a `type` that subclasses `BaseModel`, `BaseModel` itself "
            "included"
        ),
        homes=(Home("input_model.py", "_model_class"),),
        core="`input_model.py:_model_class`",
        callers=(),
        unrouted=(
            Caller(
                "dynamic.py",
                note=(
                    "the models a walk of the classes an annotation reaches follows (`_reached_classes`), the "
                    "type family of a model (`_get_type_family`), the model bases of a model "
                    "(`_get_base_model_parents`, which leaves `BaseModel` itself out) and the input models a "
                    "run loads (`load_model_schema`, `_load_single_model_schema`); not routed: the models of "
                    "a generated module (`{path}`), which are classes already"
                ),
            ),
        ),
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
        callers=(
            Caller(
                "input_model.py",
                "_filter_defs_by_strategy",
                (
                    "the definitions a reference strategy reuses (`_filter_defs_by_strategy`) and those the "
                    "merged roots name ("
                ),
            ),
            Caller(
                "input_model.py",
                "_InputModelDefinitions.normalize",
                "`_InputModelDefinitions.normalize`), the classes a walk meets (",
            ),
            Caller(
                "input_model.py",
                "_reached_classes",
                "`_reached_classes`, which reads the family once for each and yields it: ",
            ),
            Caller(
                "input_model.py",
                "_collect_nested_models",
                (
                    "`_collect_nested_models` records every family but the last, and the walk follows the "
                    "classes with typed fields under `--reuse-every-reached-input-model-type`), and the "
                    "dataclass or TypedDict a single `--input-model` loads ("
                ),
            ),
            Caller(
                "input_model.py",
                "_load_single_model_schema",
                (
                    "`_load_single_model_schema`, which refuses a msgspec Struct, for which Pydantic has no "
                    "schema, and reads the classes with typed fields, so that an enum with a dataclass mixin "
                    "loads as its dataclass does)"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the JSON Schema a root class of an input model is written to, and the generator that writes it: a "
            "Pydantic model, a dataclass or a TypedDict, with the Python types JSON Schema cannot express added"
        ),
        homes=(Home("input_model.py", "_model_schema_with_python_types"),),
        core="`input_model.py:_model_schema_with_python_types`",
        callers=(
            Caller("input_model.py", "_load_model_schema", "the roots a load writes (`_load_model_schema`, "),
            Caller(
                "input_model.py",
                "_load_single_model_schema",
                (
                    "`_load_single_model_schema`, which takes the one root of a single `--input-model` "
                    "whatever its kind) and the parents of a model whose inheritance a load rewrites ("
                ),
            ),
            Caller(
                "input_model.py",
                "_transform_single_model_to_inheritance",
                (
                    "`_transform_single_model_to_inheritance`); a Pydantic model takes the generator of the "
                    "input model, as does a dataclass or TypedDict on the reuse path (which keeps the forms "
                    "it was released with), and any other dataclass or TypedDict takes Pydantic's standard "
                    "generator, and the generator of a Pydantic model only where the standard one cannot "
                    "write it (a `Callable` field or an arbitrary class), and under "
                    "`--keep-typed-input-model-root-python-types` every dataclass or TypedDict root takes the "
                    "generator of the input model on either path; it also names the definitions Pydantic "
                    "merged while it wrote the schema"
                ),
            ),
        ),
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
        callers=(
            Caller(
                "input_model.py",
                "_reached_classes",
                "the walks that follow the fields of a class (`_reached_classes`, ",
            ),
            Caller("input_model.py", "_collect_nested_models", "`_collect_nested_models`, "),
            Caller(
                "input_model.py",
                "_native_generic_field_paths",
                (
                    "`_native_generic_field_paths`) and the properties of a definition paired with the fields "
                    "of its class ("
                ),
            ),
            Caller(
                "input_model.py",
                "_model_properties",
                (
                    "`_model_properties`, which pairs the Pydantic fields by wire name and reads a class "
                    "without them by its type hints, keyed by field name; read by the unserializable properties, "
                ),
            ),
            Caller(
                "input_model.py",
                "_add_python_type_for_unserializable",
                "`_add_python_type_for_unserializable`, and by the Python types of the properties, ",
            ),
            Caller(
                "input_model.py",
                "_add_python_type_to_model_properties",
                (
                    "`_add_python_type_to_model_properties`); not routed: the fields of the models whose "
                    "inheritance a load rewrites (`_partition_inherited_fields`, "
                    "`_transform_single_model_to_inheritance`), which are Pydantic models already"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "how an annotation of an input model is descended: the annotation, then each argument below it "
            "(`get_args`) in written order, with the argument indexes that lead to it; the metadata of an `Annotated` "
            "is an argument like any other"
        ),
        homes=(Home("input_model.py", "_annotation_nodes"),),
        core="`input_model.py:_annotation_nodes`",
        callers=(
            Caller(
                "_graph.py",
                "reach",
                (
                    "the classes an annotation names and those the fields of the models among them reach, "
                    "each model followed where the walk first meets it (`_reached_classes`: the nested types "
                    "of a model by name, of which a later class of a name replaces an earlier one, "
                    "`_collect_nested_models`), the classes a Python type imports "
                    "(`_imported_python_type_expr`), the arguments a reused generic expression respells, the "
                    "first written of two that are spelled alike (`_reused_python_type_expression`), and the "
                    "native field paths (`_native_generic_field_paths`, which follows the classes through "
                    "`{path}:reach` and reads a field from its last argument to its first, row "
                    "`legacy-native-path-last-argument-first`); not this rule: the walks through the "
                    "arguments of a Pydantic specialization (`_has_annotated_generic_argument`, "
                    "`_exported_generic_expression`) and the type expressions built over an annotation "
                    "(`_preserved_python_type_expr`)"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the local path a file URI names (RFC 8089): the path of the URI, percent-decoded, a host other than "
            "`localhost` making it a UNC share, its query and fragment left out"
        ),
        homes=(Home("_paths.py", "file_uri_path"),),
        core="`_paths.py:file_uri_path`",
        callers=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_ref_body_from_url",
                (
                    "the identity of a document a file URI names (`document_identity`) and the file a message "
                    "names for a reference (`named_document`); the file the parser reads for a `file:` "
                    "reference (`{path}:JsonSchemaParser._get_ref_body_from_url`) and the path of a schema "
                    "resource's file URI ("
                ),
            ),
            Caller(
                "parser/_schema_documents.py", "resolve_schema_resource_ref", "`{path}:resolve_schema_resource_ref`)"
            ),
            Caller("_target_documents.py", "document_identity"),
            Caller("_target_documents.py", "named_document"),
            Caller("parser/_schema_documents.py", "loads_document"),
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
            Caller("_shared_types.py", "Exit", "the members of `{path}:Exit`, and the ints a target run returns ("),
            Caller("_target_cli.py", "run_target", "`{path}`: `run_target`, "),
            Caller("_target_cli.py", "_run", "`_run`), an Agent Skill installation returns ("),
            Caller(
                "_agent_skill_cli.py",
                "install_agent_skill_command",
                (
                    "`{path}:install_agent_skill_command`, also on its fast path) and a JSON Schema printed "
                    "on a fast path returns ("
                ),
            ),
            Caller("__main__.py", "_print_json_schema", "`{path}:_print_json_schema`)"),
        ),
        unrouted=(
            Caller(
                "__main__.py",
                note=(
                    "; not routed: the `sys.exit(0)` of the module-level fast paths of `{path}` (`--version`, "
                    "`--help`, the prompt), which run before its import block"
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
        callers=(
            Caller(
                "parser/_passes/_shared.py",
                "apply_inherited_field_default",
                (
                    "the default an inherited field takes in the derived class scope "
                    "(`{path}:apply_inherited_field_default`), the field whose default an override of an "
                    "inherited field takes ("
                ),
            ),
            Caller("parser/_passes/_shared.py", "inherited_default_source", "`inherited_default_source`)"),
        ),
        unrouted=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.get_object_field",
                "; not routed: the writes of the record (`{path}:JsonSchemaParser.get_object_field`, ",
            ),
            Caller(
                "parser/_field_copies.py", "_copy_resolved_inherited_field", "`{path}:_copy_resolved_inherited_field`)"
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "whether the schema at a key splits under `--read-only-write-only-model-type request-response`, as the "
            "parser caches it: one answer for both variants, `Request` and `Response`, which split together"
        ),
        homes=(Home("parser/_rw_split.py", "_cache_request_response_split"),),
        core="`parser/_rw_split.py:_cache_request_response_split`",
        callers=(),
        unrouted=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._register_root_model_as",
                (
                    "the keys a reachability walk reaches with and without a variant "
                    "(`request_response_ref_schema_generates_variant`) and a model that splits "
                    "(`create_request_response_models`); not routed: a root model's split "
                    "(`{path}:JsonSchemaParser._register_root_model_as`), which records each variant after "
                    "preparing it"
                ),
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
            Caller(
                "parser/_intersection.py",
                note=(
                    "the parser's reads of a schema's `type` (`{path}`, `_all_of_values.py`, "
                    "`_inherited_schemas.py`, `_schema_validators.py`, `_value_keywords.py`, "
                    "`jsonschema.py`), whose values the schema object has validated as strings; the types a "
                    "schema declares to the recommender ("
                ),
            ),
            Caller("_recommend/_signals.py", "_types", "`{path}:_types`)"),
            Caller("parser/_all_of_values.py"),
            Caller("parser/_inherited_schemas.py"),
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
        callers=(
            Caller(
                "parser/base.py",
                "Parser.__init__",
                (
                    "whether every configured generation class of a parser is a built-in "
                    "(`{path}:Parser.__init__`, `_configured_generation_types_are_builtin`) and whether a "
                    "template is rendered with its compiled renderer ("
                ),
            ),
            Caller("model/base.py", "_builtin_renderer", "`{path}:_builtin_renderer`)"),
        ),
        unrouted=(
            Caller(
                "model/_render_plan.py",
                "_package_class",
                (
                    "; not this rule: whether a class is one of the package's at all "
                    "(`{path}:_package_class`), a built-in Pydantic v2 model ("
                ),
            ),
            Caller(
                "model/pydantic_v2/version.py", note="`{path}`) and the backend modules the inheritance check names ("
            ),
            Caller("parser/_inheritance_check.py", note="`{path}`)"),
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
        callers=(
            Caller(
                "model/pydantic_v2/base_model.py",
                "BaseModel._render_core_schema_runtime_validation_helpers",
                (
                    "`DataModel._render_template` (the template of a model, whose custom template directory "
                    "is its own) and `{path}:BaseModel._render_core_schema_runtime_validation_helpers` (the "
                    "shared helpers of a module, whose custom template directory is the first one among its "
                    "models); left out: the Jinja template a custom directory selects (`DataModel.template`)"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "the type a Python type expression spells: the expression bound for the target "
            "(`parser/_type_overrides.py:bind_python_type`: its names and the imports they take), written as the bound "
            "expression rendered, with the bound type as its `python_type`"
        ),
        homes=(Home("parser/_type_overrides.py", "python_type_data_type"),),
        core="`parser/_type_overrides.py:python_type_data_type`",
        callers=(
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._get_python_type_override",
                (
                    "`x-python-type` that the schema type does not take "
                    "(`{path}:JsonSchemaParser._get_python_type_override`, a union of any spelling under "
                    "`--use-x-python-type-as-written`; "
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._settle_python_type_roots",
                (
                    "`JsonSchemaParser._settle_python_type_roots` builds it as the root of a definition that "
                    "holds nothing else, inline allOf members too, and a class that holds only such a "
                    "definition as a root of it, in the form "
                ),
            ),
            Caller(
                "parser/_all_of_values.py",
                "reference_root",
                (
                    "`{path}:reference_root` gives an allOf of a `$ref` to a value), an `x-python-import` "
                    "that names a runtime symbol ("
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser.get_ref_data_type",
                (
                    "`JsonSchemaParser.get_ref_data_type`) and a `--type-overrides` annotation (brackets, a "
                    "union, or a bare builtin or registry name), which every parser applies ("
                ),
            ),
            Caller(
                "parser/_type_overrides.py",
                "override_annotation",
                "`{path}:override_annotation`, optional where the field it replaces is)",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._python_import_type_maker"),
        ),
        unrouted=(
            Caller(
                "parser/_passes/_import_aliases.py",
                "_alias_data_type_structured_imports",
                (
                    "; not this rule: the import aliases a bound type takes later "
                    "(`{path}:_alias_data_type_structured_imports` rewrites the type through the store)"
                ),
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
            Caller(
                "parser/base.py",
                "Parser._build_code_formatter",
                (
                    "the formatter of a parse (`{path}:Parser._build_code_formatter`, which a parser subclass "
                    "may override), the deferred Ruff run over a written package ("
                ),
            ),
            Caller(
                "_generation.py",
                "_format_deferred_output",
                "`{path}:_format_deferred_output`) and the formatter of a client or server package (",
            ),
            Caller(
                "_api_generation.py",
                "_Planner.finish",
                (
                    "`{path}:_Planner.finish`, a `TargetCodeFormatter`); each constructs the formatter itself "
                    "and adds the settings path, the third-party packages and deferred formatting, and the "
                    "formatter of a parse and of a client or server package also the formatter directory"
                ),
            ),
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
            Caller(
                "config.py",
                "validate_schema_validator_base_class_name",
                (
                    "for the newest target, the command line "
                    "(`Config.validate_schema_validator_base_class_name`, which raises `Error`) and "
                    "`generate()` and the parser config (`{path}:validate_schema_validator_base_class_name`, "
                    "which raises `ValueError`); for the run's target, `Parser.__init__`, which raises `Error`"
                ),
            ),
            Caller("_cli_config.py", "_get_config_class"),
            Caller("parser/base.py", "Parser.__init__"),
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
            Caller(
                "__main__.py",
                note=(
                    "the `--url` value the command line accepts (`Config.validate_url`) and the `--watch` "
                    "input it refuses (`{path}`), the references the resolver fetches ("
                ),
            ),
            Caller("reference.py", "ModelResolver", "`{path}:ModelResolver`) and the parsers' remote references ("),
            Caller(
                "parser/_schema_documents.py",
                note="`{path}`, `_schema_object.py`, `_schema_refs.py`, `jsonschema.py`, `openapi.py`, `asyncapi.py`)",
            ),
            Caller("parser/_schema_object.py"),
            Caller("parser/_schema_refs.py"),
            Caller("parser/jsonschema.py"),
            Caller("parser/asyncapi.py"),
            Caller("_cli_config.py", "_get_config_class"),
            Caller("parser/_union_tags.py", "_names_local_file"),
            Caller("parser/_union_tags.py", "located_mapping_paths"),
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
            Caller(
                "parser/_rw_split.py",
                "merge_inherited_field_overrides",
                (
                    "the deferred overrides of a class that defers the inherited default "
                    "(`{path}:merge_inherited_field_overrides`), the overrides of an object's inherited "
                    "fields its parse resolves ("
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._parse_object_common_part",
                (
                    "`{path}:JsonSchemaParser._parse_object_common_part`, with default value overrides) and "
                    "the inherited placeholders a pass replaces ("
                ),
            ),
            Caller(
                "parser/_passes/_shared.py",
                "override_required_field",
                (
                    "`{path}:override_required_field`); not this rule: an override whose own field defers the "
                    "inherited default, which takes the inherited field's"
                ),
            ),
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
            Caller(
                "parser/_schema_documents.py",
                "record_document_dialect",
                (
                    "each loaded document's version, recorded in L0 (`{path}:record_document_dialect`); the "
                    "readings of the parser ("
                ),
            ),
            Caller(
                "parser/jsonschema.py", "JsonSchemaParser._read_dialect", "`{path}:JsonSchemaParser._read_dialect`: "
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser.schema_features", "`schema_features`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._ref_sibling_keywords_enabled",
                "`_ref_sibling_keywords_enabled`, ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._ref_siblings_are_parts",
                "`_ref_siblings_are_parts`, read through ",
            ),
            Caller("parser/jsonschema.py", "JsonSchemaParser._features_at", "`_features_at`, "),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._ref_siblings_apply_to",
                (
                    "`_ref_siblings_apply_to` and `_document_schema_paths`, which under "
                    "`--read-schema-version-per-document` read the version of the document a schema object is in ("
                ),
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._dialect_at",
                (
                    "`_dialect_at`), and keep row `legacy-first-read-dialect` without it); under "
                    "`--ignore-ref-siblings-by-schema-version`, a `$ref` in a version that ignores the "
                    "keywords beside it read as its target alone where its document object is validated ("
                ),
            ),
            Caller(
                "parser/_schema_object.py",
                "JsonSchemaObject.read_ref_alone_where_its_siblings_are_ignored",
                "`{path}:JsonSchemaObject.read_ref_alone_where_its_siblings_are_ignored`, through ",
            ),
            Caller(
                "parser/jsonschema.py",
                "JsonSchemaParser._ignores_ref_siblings_at",
                (
                    "`JsonSchemaParser._ignores_ref_siblings_at` in the validation context), except in a "
                    "schema converted from Avro, XML Schema or Protocol Buffers "
                    "(`SchemaGraphBuilder.is_converted`, recorded in L0 where the converted document or "
                    "payload enters the graph); the one the recommender reads ("
                ),
            ),
            Caller(
                "_recommend/_signals.py",
                "_dialect",
                (
                    "`{path}:_dialect`); the version the AsyncAPI client reads channels by and the OpenAPI "
                    "client's root version ("
                ),
            ),
            Caller("_target_binding.py", "_recorded_version", "`{path}:_recorded_version`)"),
            Caller("parser/_schema_documents.py", "prepare_schema_resources"),
            Caller("parser/_schema_documents.py", "schema_resource_identifier"),
            Caller("parser/protobuf.py", "_ProtobufDescriptorConverter._effective_version"),
            Caller("parser/xmlschema.py", "_XMLSchemaConverter._detect_effective_xmlschema_version"),
        ),
    ),
    DecisionHome(
        decision="which fields of an AsyncAPI 2 channel hold an operation, in order: `publish`, then `subscribe`",
        homes=(Home("_document_reader.py", "CHANNEL_OPERATIONS"),),
        core="`_document_reader.py:CHANNEL_OPERATIONS`",
        callers=(
            Caller(
                "parser/asyncapi.py",
                "AsyncAPIParser._iter_channel_schemas",
                (
                    "the channel walk of generation (`{path}:AsyncAPIParser._iter_channel_schemas`, through "
                    "the public `OPERATION_NAMES`) and the recommender's message schemas and operation count ("
                ),
            ),
            Caller("_recommend/_signals.py", "_message_schemas", "`{path}`: `_message_schemas`, "),
            Caller(
                "_recommend/_signals.py",
                "_count_operations",
                "`_count_operations`), and the AsyncAPI client's reading of a channel's messages (",
            ),
            Caller(
                "_asyncapi_connections.py",
                "_Reader.v2_messages",
                (
                    "`{path}:_Reader.v2_messages`); not this rule: the AsyncAPI 3 `operations` map, which the "
                    "recommender counts by its keys"
                ),
            ),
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
            Caller(
                "parser/_passes/settle.py",
                "parse_raw",
                "the parse of generation (`{path}:parse_raw`) and the signals of the recommender (",
            ),
            Caller("_recommend/__init__.py", "_measure", "`{path}:_measure`)"),
        ),
    ),
    DecisionHome(
        decision=(
            "which schema a media type object holds, and whether it is its `itemSchema`: the `schema`, else the "
            "`itemSchema` of OpenAPI 3.2; a key set to null holds nothing, so `schema: null` reads the `itemSchema` as "
            "an absent `schema` does"
        ),
        homes=(Home("parser/openapi.py", "OpenAPIParser._pick_media_schema"),),
        core="`parser/openapi.py:OpenAPIParser._pick_media_schema`",
        callers=(
            Caller(
                "parser/openapi_scope.py",
                note=(
                    "the validated media reader (`OpenAPIParser._get_media_schema`: the request bodies and "
                    "responses of an operation, a content parameter) and the raw media reader "
                    "(`OpenAPIParser._get_raw_media_schema`: the request-bodies scope and the API walk of `{path}`)"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "whether an AsyncAPI value is a Multi Format Schema Object, the wrapper of a schema in its `schema`: a "
            "mapping with a `schemaFormat`, or one whose keys other than `x-` extensions and keys that are no string "
            "are `schema` alone; an OpenAPI or JSON Schema document has no such wrapper, so a `schema` key there is an "
            "unknown keyword"
        ),
        homes=(Home("_document_reader.py", "is_multi_format_schema_object"),),
        core="`_document_reader.py:is_multi_format_schema_object`",
        callers=(
            Caller(
                "_document_reader.py", "held_schema", "the schema and format a wrapper holds (`{path}:held_schema`)"
            ),
        ),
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
            Caller(
                "parser/asyncapi.py",
                "AsyncAPIParser._iter_schema_format_schemas",
                (
                    "the schemas generation reads (`{path}:AsyncAPIParser._iter_schema_format_schemas`, which "
                    "refuses a wrapper without a `schema` or with a `schemaFormat` that is no string, "
                ),
            ),
            Caller(
                "parser/asyncapi.py",
                "_check_multi_format_schema_object",
                "`_check_multi_format_schema_object`), the schemas a document declares as schema resources (",
            ),
            Caller(
                "parser/_schema_documents.py",
                "implicit_schema_resources",
                (
                    "`{path}:implicit_schema_resources`: the schema a component wrapper holds), the schemas "
                    "the recommender measures ("
                ),
            ),
            Caller(
                "_recommend/_signals.py",
                "_unwrap",
                (
                    "`{path}:_unwrap`: the component schemas of an AsyncAPI document, and the payloads and "
                    "headers of its messages), and the `schemaFormat` of the payload a client codes ("
                ),
            ),
            Caller(
                "_asyncapi_connections.py",
                "_Reader.message",
                "`{path}:_Reader.message`; where its schema is, the walk records)",
            ),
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
            Caller(
                "_asyncapi_connections.py",
                "_layers",
                (
                    "the connection reader's layers of an operation or a message (`{path}:_layers`, read for "
                    "the HTTP bindings by "
                ),
            ),
            Caller("_asyncapi_connections.py", "_bound", "`_bound` and for the merged fields by "),
            Caller(
                "_asyncapi_connections.py",
                "_traited",
                "`_traited`) and the merged message headers of `--merge-message-trait-headers` (",
            ),
            Caller(
                "parser/asyncapi.py", "AsyncAPIParser._message_headers", "`{path}:AsyncAPIParser._message_headers`)"
            ),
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
            Caller(
                "parser/asyncapi.py",
                "schema_format_kind",
                (
                    "the kind of a `schemaFormat` (`{path}:schema_format_kind`) and the essence of a client "
                    "message's `contentType` ("
                ),
            ),
            Caller("_asyncapi_connections.py", "_media", "`{path}:_media`, "),
            Caller("_asyncapi_connections.py", "_streams", "`_streams`)"),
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
            Caller(
                "parser/asyncapi.py",
                "AsyncAPIParser._iter_schema_format_schemas",
                (
                    "the format generation reads an embedded schema in, which refuses a format of no kind "
                    "(`{path}:AsyncAPIParser._iter_schema_format_schemas`), the Avro schemas the recommender "
                    "converts ("
                ),
            ),
            Caller(
                "_recommend/_signals.py",
                "_unwrap",
                (
                    "`{path}:_unwrap`), and for a client the format of a message's payload, whose kind is "
                    "coded only where generation reads its schema in place ("
                ),
            ),
            Caller("_asyncapi_connections.py", "_CODED_FORMATS", "`{path}:_CODED_FORMATS`)"),
            Caller("_asyncapi_connections.py", "_Reader.message"),
        ),
    ),
    DecisionHome(
        decision=(
            "the array schema OpenAPI 3.2 `itemSchema` stands for: an array whose items are the item schema, for the "
            "media type object a document is read from as a validated object and as a raw one"
        ),
        homes=(Home("parser/openapi.py", "_item_schema_array"),),
        core="`parser/openapi.py:_item_schema_array`",
        callers=(
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._array_schema_from_media_item_schema",
                "the validated media reader (`{path}:OpenAPIParser._array_schema_from_media_item_schema`, for ",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._get_media_schema",
                "`_get_media_schema`) and the raw media reader (",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._get_raw_media_schema",
                (
                    "`OpenAPIParser._get_raw_media_schema`, which the request-bodies scope and the API walk "
                    "of the `api` scope read)"
                ),
            ),
        ),
        unrouted=(
            Caller("parser/openapi_scope.py", note="; not routed: `_acquire_item_schema` of `{path}` and "),
            Caller(
                "_target_binding.py", note="`{path}`, which project the stream array over a generated item declaration"
            ),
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
        callers=(
            Caller(
                "parser/openapi.py",
                "OpenAPIParser.parse_request_body",
                "the request bodies (`OpenAPIParser.parse_request_body`) and the responses (",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser.parse_responses",
                (
                    "`OpenAPIParser.parse_responses`) of an operation; not routed: the content of a parameter "
                    "(`OpenAPIParser.parse_all_parameters`), which takes the schema as the field's own and "
                    "parses it as an item"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "how the walk reads a declared schema: as the value it declares (`value`) or as the array of the items of "
            "a stream (`item_stream_array`, the `itemSchema` of a media type)"
        ),
        homes=(Home("_site_facts.py", "Projection"),),
        core="`_site_facts.py:Projection`",
        callers=(
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser._schema_frame",
                "`{path}`: `ApiDeclarationFrame.projection`, `ApiOpenAPIParser._schema_frame`; ",
            ),
            Caller("_target_contract.py", "TypeUseId.projection", "`{path}:TypeUseId.projection`; "),
            Caller("_target_binding.py", note="`{path}` (the acquisitions and schema uses by location)"),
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
            Caller(
                "parser/openapi_scope.py",
                "ApiOpenAPIParser._schema_frame",
                (
                    "`{path}`: `ApiDeclarationFrame.role`, `ApiOpenAPIParser._schema_frame` and the walk "
                    "methods that give a role (`SchemaRole`, the name the module keeps for it); "
                ),
            ),
            Caller("_target_contract.py", "TypeUseId.role", "`{path}:TypeUseId.role`; "),
            Caller(
                "_target_binding.py",
                "TargetApiOpenAPIParser._schema_record",
                (
                    "`{path}` (the record of an acquired schema, `TargetApiOpenAPIParser._schema_record`, and "
                    "the role of each use by location)"
                ),
            ),
        ),
        unrouted=(
            Caller(
                "_json_schema.py", "SchemaRole", "; not this rule: `{path}:SchemaRole`, what a subschema keyword does"
            ),
        ),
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
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._normalize_discriminator",
                "the discriminator mappings the parser reads (`{path}:OpenAPIParser._normalize_discriminator`, ",
            ),
            Caller(
                "parser/openapi.py",
                "OpenAPIParser._discriminator_mapping_ref",
                "`_discriminator_mapping_ref`; AsyncAPI inherits them) and the document a FastAPI server serves (",
            ),
            Caller(
                "_fastapi/source_document.py",
                "SourceDocument.discriminator_target",
                (
                    "`{path}:SourceDocument.discriminator_target`, which keeps the name of the component a "
                    "schema name takes there)"
                ),
            ),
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
            Caller("_target_cli.py", "_base", "the target settings of the command line (`{path}:_base`, read by "),
            Caller(
                "_target_selection.py",
                "target_of",
                "`{path}:target_of`) and the bases `generate()` takes from a loaded project configuration (",
            ),
            Caller("_project_config.py", "load_pyproject_config", "`{path}:load_pyproject_config`, kept for "),
            Caller(
                "_target_selection.py",
                "generate_selected_target",
                (
                    "`{path}:generate_selected_target`); not this rule: a config given to `generate()` "
                    "without a project file, whose documents resolve against the caller's working directory"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision=(
            "what both JSON reports of a target record of it: its package, the runtime dependencies of the generated "
            "project and the settings the run implied"
        ),
        homes=(Home("_target_cli.py", "_payload_fields"),),
        core="`_target_cli.py:_payload_fields`",
        callers=(
            Caller(
                "_target_cli.py",
                "_target_payload",
                (
                    "the report of `--check` and `--diff-against` (`_target_payload`, a `TargetPayload`) and "
                    "the generation report ("
                ),
            ),
            Caller(
                "_target_cli.py",
                "_target_json",
                (
                    "`_target_json`, a `GeneratedTargetPayload`, which adds the README, the entrypoint, the "
                    "implementations and the usage)"
                ),
            ),
        ),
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
            Caller(
                "_project_config.py",
                "load_pyproject_config",
                (
                    "the project keys and the set fields of a loaded project configuration "
                    "(`{path}:load_pyproject_config`) and the config a command-line run generates with ("
                ),
            ),
            Caller(
                "__main__.py",
                "_generation_config",
                (
                    "`{path}:_generation_config`, where the run's own `default_value_overrides` replaces the "
                    "one the option gives), and the `generate()` field the playground names for an option "
                    "(`scripts/build_playground_assets.py`: `config_dest`)"
                ),
            ),
        ),
    ),
    DecisionHome(
        decision="whether a `--url` input allows the remote references it names: an unset `--allow-remote-refs` is on",
        homes=(Home("__main__.py", "_imply_remote_refs"),),
        core="`__main__.py:_imply_remote_refs`",
        callers=(
            Caller(
                "__main__.py",
                "_run_config",
                ("the command-line run (`{path}:_run_config`) and the trial configurations of `--recommend-options` ("),
            ),
            Caller("__main__.py", "_recommend_generation_config", "`{path}:_recommend_generation_config`)"),
        ),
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
            Caller("_recommend/__init__.py", note="the recommender (`{path}`, "),
            Caller("_recommend/_rules.py", note="`{path}`, "),
            Caller("_recommend/_trial.py", note="`{path}`) and the payloads of its JSON report ("),
            Caller("_structured_output.py", "RecommendInputPayload", "`{path}`: `RecommendInputPayload`, "),
            Caller("_structured_output.py", "RecommendOptionsPayload", "`RecommendOptionsPayload`, "),
            Caller("_structured_output.py", "RecommendCandidatePayload", "`RecommendCandidatePayload`, "),
            Caller("_structured_output.py", "RecommendOptionPayload", "`RecommendOptionPayload`, "),
            Caller(
                "_structured_output.py",
                "RecommendDisagreementPayload",
                "`RecommendDisagreementPayload`); the leaf stays outside ",
            ),
            Caller(
                "_recommend/",
                note=(
                    "`{path}`, as importing the report would run the recommender's modules (13% of printing "
                    "the JSON Schema of the structured output)"
                ),
            ),
        ),
        unrouted=(
            Caller(
                "_option_table.py",
                "_recommend_mode",
                (
                    "; left out: the modes the argument parser accepts (`{path}:_recommend_mode`, which keeps "
                    "its own copy)"
                ),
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
