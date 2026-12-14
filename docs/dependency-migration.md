# Dependency migration notices

Black and isort remain the default formatters and required dependencies. Their dependency ranges, compatibility
code and minimum-version tests remain in place; only the Pydantic floor was raised (see
[Runtime Pydantic versus generated-code Pydantic](#runtime-pydantic-versus-generated-code-pydantic)). Generation still continues when formatters are
omitted. This page is the migration guide for the planned change of the default formatter to `builtin`, which also
makes Jinja2, Genson and argcomplete optional.

## Timeline

- 0.95.0 announces that `jinja2`, `genson` and `argcomplete` become optional together with Black and isort, so you
  migrate once. The release that changes the default formatter makes all five optional; it comes no earlier than
  three months after 0.95.0 and is announced in the release notes of the release before it.

- Black and isort stay the default in 0.92.0, which starts a transition period of at least three months.
- The default changes no earlier than three months after 0.92.0 is released. The release notes announce the
  release that changes it beforehand.
- Until then, when nothing selects a formatter (`--formatters`, `[tool.datamodel-codegen]` `formatters`, a preset or
  the Python API), dcg keeps writing Black/isort output and emits the default formatter notice.
- Pydantic 2.8 and 2.9 are no longer supported: failures that only they show are not fixed. The first release on or
  after 2027-02-12, the one with the other dependency changes, raises the requirement to `pydantic>=2.10.3` (see
  [Runtime Pydantic versus generated-code Pydantic](#runtime-pydantic-versus-generated-code-pydantic)).
- `inflect` leaves the dependencies in the same release, the first on or after 2027-02-12, and item model names come
  from the rules datamodel-code-generator ships from then on. Until then, an install whose inflect names an item model
  otherwise keeps that name and emits the item name notice (see
  [Item model names without inflect](#item-model-names-without-inflect)).

## What builtin matches today

For the code the standard templates generate, `--formatters builtin` writes what Black writes in its stable style
(the current Black release), with isort's default import ordering. The builtin formatter reads these settings:

| Setting | Source |
| --- | --- |
| Line length | `builtin_format_line_length` (API), `[tool.datamodel-codegen]` `builtin-format-line-length`, `[tool.ruff]` `line-length`, `[tool.black]` `line-length`, `[tool.isort]` `line_length`, then `88`. The first valid value wins; an invalid API value raises an error instead of falling back. |
| String quotes | Double quotes with `--use-double-quotes` or `[tool.black]` `skip-string-normalization = false`; otherwise quotes stay as generated. |
| First-party modules | `[tool.isort]` `known_first_party`, added to the built-in defaults. |
| Long strings | `--wrap-string-literal` wraps long keyword string arguments. |

It does not read any other Black or isort setting. Output differs from Black/isort when you rely on one of these:

- isort options other than `known_first_party` and `line_length`, such as `profile` and `force_single_line`.
- Black's `target-version`, `preview` and `skip-magic-trailing-comma`. Builtin always follows the stable style
  and always honors magic trailing commas.
- A line length that differs between Ruff and Black. Builtin takes `[tool.ruff]` `line-length` before
  `[tool.black]` `line-length`; set `builtin-format-line-length` to Black's value to match Black.
- The layout of older Black releases. The dependency range still allows them, and their output can differ from
  the current stable style.

Custom templates: builtin formats any valid Python, but leaves a construct it does not cover unchanged. For example,
it does not lay out statements inside function bodies, or statements with comments, multi-line strings or
backslash continuations. See [Formatter behavior](formatter-behavior.md) for the full scope.

## How to migrate

- **Keep Black and isort.** Select them explicitly and declare the extras (`datamodel-code-generator[black,isort]`).
  This also silences the default formatter notice. It keeps the formatter choice, not every byte: the output follows
  the Black and isort versions you install, so pin them (for example in your lock file) when you need identical output.

    ```bash
    datamodel-codegen --input schema.json --output models.py --formatters black isort
    ```

    ```toml
    [tool.datamodel-codegen]
    formatters = ["black", "isort"]
    ```

    The Python API takes `formatters=[Formatter.BLACK, Formatter.ISORT]`.

- **Switch now.** First compare, before regenerating anything: run
  `datamodel-codegen --input schema.json --output models.py --check --formatters builtin` against the output you
  committed from Black/isort. `--check` exits non-zero when the output would differ and does not write files (see
  [CI/CD](ci-cd.md)). Then regenerate with `--formatters builtin`.
- **Use Ruff.** Pass `--formatters ruff-check ruff-format` and install `datamodel-code-generator[ruff]`.

## Choose formatting independently of the default

- Use `--formatters ruff-check ruff-format` when your project uses Ruff and generated code should follow its lint
  and formatting settings. Install `datamodel-code-generator[ruff]` when needed.
- Use `--formatters builtin` when you use no external formatter or prioritize generation speed and avoiding
  external formatter execution.
- Keep `--formatters black isort` to preserve your existing Black/isort policy and generated formatting.

The future builtin default is intended to reduce mandatory installation dependencies and version constraints.
It does not change the recommendation to use Ruff in projects standardized on Ruff. Packages and Ruff configuration
never trigger automatic formatter selection.

Configure the formatter once in `pyproject.toml` to avoid repeating CLI options:

```toml
[tool.datamodel-codegen]
formatters = ["ruff-check", "ruff-format"]
```

The new `standard-py310-20260909` through `standard-py314-20260909` and corresponding `practical` presets include
builtin. Presets also change other generation settings, so explicitly selecting only a formatter is the smallest
migration when you want to preserve those settings. Override a new preset with
`--formatters ruff-check ruff-format` or `--formatters black isort` as appropriate. Earlier dated presets do not
supply a formatter and continue to use the implicit Black/isort default and its warning unless overridden.
An explicit empty formatter list in pyproject or the Python API disables standard formatting.

Explicit formatter selection does not pin formatter versions, configuration or every byte of generated output.
Custom templates can continue using Black/isort or Ruff; builtin does not exhaustively validate custom-template
output. See [Formatter behavior](formatter-behavior.md) for scope and configuration details.

## Separate notices

| Notice | When it is emitted |
| --- | --- |
| Default formatter change | Effective formatters are unspecified, including older presets and custom formatters added to the implicit pipeline. |
| Black/isort optional installation | Black or isort is explicitly selected, including through resolved configuration or a formatter-supplying preset. Not also emitted for an implicit pipeline. |
| Jinja2 optional installation | A custom template directory is set (`--custom-template-dir`, `custom-template-dir`, `custom_template_dir`), however it is set. |
| Genson optional installation | The input type is JSON, YAML, CSV or a dict, whose schema Genson infers. Schema inputs (JSON Schema, OpenAPI, GraphQL and the others) do not warn. Nor does any input once an installed package requires `datamodel-code-generator[genson]` or `[all]` with no environment marker; a requirement with a marker, even `extra == "..."`, does not count. Installing the extra by hand (`pip install`, `uvx --from`, a requirements file) or declaring it in a project that is not installed as a package does not silence the notice. |
| argcomplete optional installation | Registered without a runtime warning: a shell discards the error output of completion, and a warning promoted to an error would break it. This page, the registry and the release notes carry it. |
| Old Black/isort support | A selected formatter is below its proposed future minimum, whether the pipeline was implicit or explicit. Merely having it installed does not warn. |
| Item names from inflect | A generation that gives neither form of `--keep-singular-words-in-item-names` names an item model otherwise than the built-in rules will, which happens only with inflect 7.6.0 or later, or before 5.6.2, installed. The notice lists each such name with the item name it has now and the one it gets then. |

Each notice is registered separately as a `FutureWarning`, except the argcomplete one, which is `scheduled`. The default formatter notice retains its
original 0.52.0 history, and the formatter and dependency-floor notices are recorded for the planned 0.78.0 release.
The registry contains the [exact short messages](deprecations.md). Migration warnings are deduplicated within one CLI invocation, including
batch and watch regeneration. Non-generation operations such as help, version and listings do not emit them or
load dependency modules just to check versions. The Python API respects standard warning filters, including
`always`, `ignore` and `error`; the CLI continues to support `--disable-warnings`. Warnings do not enter stdout or
generated code. A notice names the code that called the Python API, not a line inside DCG, so a filter can target the
calling module, for example `warnings.filterwarnings("ignore", category=FutureWarning, module="mypackage.models")`.

## Prepare for optional Black/isort installation

The new `[black]` and `[isort]` extras currently repeat the mandatory dependency ranges and Emscripten markers;
`[all]` includes them. They prepare a stable installation spelling for the later optionalization. You do not need
to reinstall these currently mandatory dependencies merely because of this release.

For continued Black/isort use after the future default and installation changes, select both the dependencies and
formatter pipeline:

```bash
uvx --from 'datamodel-code-generator[black,isort]' \
  datamodel-codegen --input schema.json --output models.py \
  --formatters black isort
```

For a Python API or shared environment, declare `datamodel-code-generator[black,isort]` in your environment's
dependencies and pass `formatters=[Formatter.BLACK, Formatter.ISORT]`. Declare only the extras you actually use.
`uvx` can isolate the CLI's dependencies from application dependencies. Shared environments and API use remain
supported migration scenarios; application constraints alone do not imply a fixed long transition period.

## Prepare for optional Jinja2, Genson and argcomplete installation

Default generation imports none of the three: Jinja2 is needed only for custom templates, Genson only to infer a
schema from JSON, YAML, CSV or dict data, and argcomplete only for shell completion. The new `[jinja2]`, `[genson]`
and `[argcomplete]` extras currently repeat the mandatory dependency ranges; `[all]` includes them. Declare the ones
you use, as for Black and isort:

```bash
uvx --from 'datamodel-code-generator[jinja2,genson,argcomplete]' datamodel-codegen --help
```

| You use | Declare |
| --- | --- |
| `--custom-template-dir` | `datamodel-code-generator[jinja2]` |
| `--input-file-type json`, `yaml` or `csv`, or `generate()` with a dict | `datamodel-code-generator[genson]` |
| Shell completion (`register-python-argcomplete`) | `datamodel-code-generator[argcomplete]` |

`pyyaml`, `pydantic` and `typing-extensions` stay mandatory dependencies; `inflect` stays one until the first release
on or after 2027-02-12. When the extras become optional, a feature whose extra is missing reports an installation error
naming the extra.

## Item model names without inflect

The item model of an array is named by singularizing its name (`users` gives `User`). datamodel-code-generator finds
the singular with its own port of the rules of inflect 7.5.0 (MIT licensed; the licence text ships as
`LICENSES/inflect.txt`), so an install with inflect 5.6.2 to 7.5 writes the same names as before and never imports
inflect. In the first release on or after 2027-02-12, `inflect` and the `typeguard` and `more-itertools` it pulls in
leave the dependencies; code of yours that imports one of them must then declare it in its own requirements.

Until then, an install whose inflect gives other names keeps them, and a generation that writes one of them warns with
a `FutureWarning` (`behavior.inflect-singular-names`) that lists each name, the item name it has now and the one it
gets from then on:

| Installed inflect | Item names that change from then on |
| --- | --- |
| 7.6.0 and later | A word ending in `ss` and one ending in an uncountable word inflect 7.6.0 added (equipment, luggage, baggage, jewelry, machinery, cutlery, livestock): `HomeAddressItem` becomes `HomeAddres`, `ClassItem` becomes `Clas`, `Equipment` becomes `EquipmentItem`. |
| 5.6.2 to 7.5 | None. |
| 5.2 to 5.6.1 | `Status` becomes `StatusItem`. |
| 4.1 to 5.0 | `Status` becomes `StatusItem`, `InformationItem` becomes `Information`, `SensitiveInformationItem` becomes `SensitiveInformation`. |

`--keep-singular-words-in-item-names` (the dated presets from 20261208 set it) keeps the names inflect 7.6.0 gives a
word with no plural form: `AddressItem`, `Equipment`. `--no-keep-singular-words-in-item-names` writes the names of the
built-in rules now. Either form reads no installed inflect and emits no notice. `--model-name-map` sets any other
class name explicitly.

## Proposed future dependency floors

These are follow-up targets, not changes to this release's requirements:

| Dependency | Current requirement | Proposed later requirement |
| --- | --- | --- |
| isort | `>=4.3.21,<9` on Python <3.12; `>=5.1,<9` on Python >=3.12 | `>=6,<9` (keep 6, 7 and 8) |
| Black, Python <3.15 | `>=19.10b0` | `>=24.3.0` |
| Black, Python >=3.15 | `>=26.5` | Unchanged |

No other dependency floor changes are proposed here. The generator continues using its existing numeric runtime
compatibility boundaries; no version selection is inferred from string ordering. The notice comparisons use
numeric release components and distinguish prereleases at the final-release boundary without relying on an
undeclared packaging dependency.

No removal version, date, or transition period has been specified. This release only announces the proposed
changes; there is no date-based removal or automatic requirement change.

Public lock searches included many old DCG versions and false-positive mentions in other packages' extras. Counts
from those searches are not user counts or impact estimates. Recent public usage includes explicit Black/isort,
builtin and Ruff. This is a migration policy informed by public examples and maintenance cost, not evidence that
almost nobody will be affected.

## Runtime Pydantic versus generated-code Pydantic

Since 0.106.0 DCG itself needs Pydantic 2.8.2 or later on Python below 3.14 (2.12 or later on Python 3.14 and 2.14
or later on Python 3.15, as before). pip and uv keep an environment with an older Pydantic on 0.105.x, the last
release that runs there. The `FutureWarning` that announced this floor in 0.78.0 is no longer emitted.

Pydantic 2.8 and 2.9 are no longer supported: they still install, but failures that only they show are not fixed. The
first release on or after 2027-02-12, together with the other dependency changes on this page, raises the requirement
to `pydantic>=2.10.3`.

This floor applies to **DCG's runtime**, not the environment that consumes generated code.
`--target-pydantic-version` values such as 2, 2.11, 2.12 and 2.14 remain. Code generated for `2` is tested on
Pydantic 2.8.2 and later; the forms it writes need 2.1 or later.

Emitted code never depends on the installed Pydantic: every generated-code boundary is keyed on
`--target-pydantic-version`, and the requirement table in `_requirements.py` holds the minimum of each boundary that
the parsers and the model backends check, with what an unset target means for it; the `2.14` target that server and
client targets imply when none is set is still written in `base_config.py`. Leaving the option unset gives the newest
supported feature forms, while config key naming keeps its existing rule (`populate_by_name` unless the target is
`2.11` or later); `2` writes the forms of Pydantic 2.1. Since 0.106.0 that includes `StringConstraints` for
constrained strings with `--use-annotated`, which validates the same values as `Field(...)` on Pydantic 2.1 and
later. `pydantic_v2.dataclass` output for `2` still aliases the names Pydantic 2.0 binds in a class body.
The constructs written for every target without an older form also have a row there, and the generation warns when
they need a newer Pydantic than the target (see
[Targeting a Pydantic version](output-model-types.md#targeting-a-pydantic-version)).

| Area | Classification and current effect | Follow-up test responsibility |
| --- | --- | --- |
| DCG configuration/internal Pydantic models | Internal runtime compatibility: validating generator configuration and constructing internal model/field objects relies on the installed Pydantic. | Run the DCG-runtime configuration and generation tests on the floor, Pydantic 2.8.2. |
| Dataclass alias, 2.4 boundary | Generated-code compatibility: targets before 2.4 (`2`) use the `DataModelFieldBackport` alias fallback, which emits `Field` assignments with validation and serialization aliases for non-identifier aliases. | Generate alias cases on the new DCG runtime and execute them separately on supported consumer versions before removing fallback behavior. |
| `deprecated` / `json_schema_extra`, 2.7 boundary | Generated-code compatibility: targets before 2.7 (`2`) emit `deprecated` in `json_schema_extra`; unset, `2.11`, `2.12` and `2.14` emit `Field(deprecated=...)`. | Check emitted metadata and execute/schema-inspect generated models in consumer environments. |
| `regex_engine`, 2.9 boundary (2.5 to 2.8 check `python-re` patterns only at the start of the value) | Generated-code compatibility: the emitter adds `python-re` for pattern syntax no pydantic-core release supports, such as lookaround and backreferences, detected statically (see [Regular Expression Patterns](jsonschema.md#regular-expression-patterns)) for every target, and for `bytes` patterns only with an explicit `2.14` target, the first release that compiles them. Old generated models may still reject those expressions at runtime. | Retain regex pattern generation and consumer-runtime validation/known exclusions, independent of the DCG runtime floor. |
| Compiled alias patterns, 2.8 boundary | Generated-code compatibility: targets before 2.8 (`2`) keep string patterns that need Python's regex engine in type aliases and set `regex_engine="python-re"` on every generated model that reaches the alias, directly or through other models; a bare alias or a hand-written model then needs caller-side config. Unset, `2.11`, `2.12` and `2.14` emit compiled `re.compile(...)` patterns in the alias. XSD combined patterns stay compiled for every target, and the generation warns that they need 2.8 when the target is older. | Generate both forms on every DCG runtime and execute them on supported consumer versions. |
| RootModel, dictionary keys, forward references, 2.8 boundary | Generated-code compatibility: targets before 2.8 (`2`) sort models used as dictionary keys before their users; unset, `2.11`, `2.12` and `2.14` keep schema order. | Retain recursive RootModel and dictionary-key import/execution cases across generator and consumer environments. |
| Dataclass reference aliases, 2.10 boundary | Generated-code compatibility: targets before 2.10 (`2`) emit `Alias: TypeAlias = Model` for `pydantic_v2.dataclass` aliases of models; unset, `2.11`, `2.12` and `2.14` emit `TypeAliasType`. | Generate both forms on every DCG runtime and execute them on supported consumer versions. |
| Dataclass required `Field(...)` order, 2.13 boundary | Generated-code compatibility: `pydantic_v2.dataclass` keeps required fields written as `= Field(...)` in schema order for unset, `2`, `2.11` and `2.12`, where they can follow a field with a default; only an explicit `2.14` target writes them before the fields with defaults of the same class, the order `inspect.signature` needs on Pydantic 2.13 and later; Python 3.10 reads that signature while creating a subclass, which then fails at import. The order is not changed for an unset target because positional construction follows it, and the generator warns about each class that keeps such an order. | Generate both orders on every DCG runtime; construct the models positionally and read their signature on supported consumer versions. |
| Discriminator / Union | Both: internal schema/model construction and emitted union/discriminator annotations must agree; existing force-optional and payload cases exercise runtime-sensitive behavior. | Keep generation assertions and instantiate generated union cases on separately pinned consumer versions. |
| `additionalProperties` | Both: schema interpretation plus emitted typed extras, recursive references and runtime validators affect consumer behavior. | Preserve schema/alias/recursive extra-property tests and verify generated validation, rather than treating all failures as DCG-runtime-only. |
| Payload and generated-code execution | Both are exercised together in pinned environments: generated code is imported and validated using the same environment's Pydantic, from 2.8.2 on. | Keep the payload exclusions of consumer releases from 2.8.2 on, each naming the first release that validates the case. |

Dedicated environments: `pydantic282` (2.8.2), `pydantic212` (2.12.5), `pydantic213` (2.13.4) and `pydantic214`
(2.14). Payload environments: `py311-payload-runtime-min` (Pydantic 2.8.2 and msgspec 0.18),
`py314-payload-runtime-min` (Pydantic 2.12 and msgspec 0.22), and their latest counterparts. Pydantic releases before
2.8.2 are not tested, neither as DCG's runtime nor as the consumer of generated code.

## Running on Python 3.10

datamodel-code-generator runs on Python 3.11 or newer since 0.93.0; running it on Python 3.10 was deprecated in
0.84.0, and Python 3.10 reached end of life in October 2026. pip and uv keep a Python 3.10 environment on the last
release that runs there, 0.92.x. This concerns only the interpreter running DCG: the default target is still
Python 3.10, and the code generated for Python 3.10, with or without `--target-python-version 3.10`, is unchanged.

Projects that still run on Python 3.10 can keep generating code for it by running DCG on a newer Python, for example
`uvx datamodel-code-generator --target-python-version 3.10 ...` (uv fetches a supported Python),
`uvx --from datamodel-code-generator datamodel-codegen ...` (the `datamodel-code-generator` command is new in 0.93.0;
this form works with every release), or pipx on a newer Python
(`pipx run --python 3.12 --spec datamodel-code-generator datamodel-codegen ...`). The generated code for Python 3.10 is
unchanged.

## Follow-up changes remain separate

1. Change the implicit default to builtin, retaining explicit Ruff and Black/isort choices.
2. Remove Black/isort, Jinja2, Genson and argcomplete from mandatory dependencies, retaining the extras and explicit
   dependency errors.
3. Raise the runtime dependency floors and reassess compatibility code and producer/consumer tests.

None of these three changes is performed yet. The first one follows the [timeline](#timeline) above.
