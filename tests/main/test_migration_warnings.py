"""Real generation coverage for formatter and runtime dependency migration notices."""

from __future__ import annotations

import contextlib
import importlib
import importlib.metadata
import inspect
import os
import shlex
import shutil
import subprocess
import sys
import warnings
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import pytest

from datamodel_code_generator import chdir, generate
from datamodel_code_generator.__main__ import generate_cli_command
from datamodel_code_generator.config import GenerateConfig
from datamodel_code_generator.deprecations import cli_migration_warning_scope
from datamodel_code_generator.reference import get_last_word_singular_name, get_singular_name
from datamodel_code_generator.util import load_toml
from tests.conftest import assert_output
from tests.main.conftest import DATA_PATH, run_main_with_args

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

NOTICE_FACTS = ("black-before-24.3", "isort-before-6")


@pytest.mark.parametrize(
    "selection",
    ["implicit", "black", "isort", "both", "builtin", "ruff", "old-preset", "new-preset", "empty", "custom"],
)
@pytest.mark.parametrize("entry", ["cli", "pyproject", "api", "profile", "job"])
def test_migration_notices_real_generation(selection: str, entry: str, tmp_path: Path) -> None:
    """Resolve actual settings and preserve generated dataclass output in each installed dependency environment."""
    shutil.copyfile(DATA_PATH / "jsonschema" / "migration_notice.json", tmp_path / "schema.json")
    source = DATA_PATH / "config" / "migration_warnings" / f"{selection}.toml"
    table = {
        "cli": "tool.datamodel-codegen",
        "pyproject": "tool.datamodel-codegen",
        "profile": "tool.datamodel-codegen.profiles.selected",
        "job": "tool.datamodel-codegen.jobs.selected",
        "api": "tool.datamodel-codegen",
    }[entry]
    if entry != "cli" or selection == "empty":
        (tmp_path / "pyproject.toml").write_text(f"[{table}]\n{source.read_text(encoding='utf-8')}", encoding="utf-8")
    with chdir(tmp_path), warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", FutureWarning)
        if entry == "api":
            values = {key.replace("-", "_"): value for key, value in load_toml(source).items()}
            values.pop("input")
            if "custom_formatters" in values:
                values["custom_formatters"] = [values["custom_formatters"]]
            generate(Path("schema.json"), config=GenerateConfig.model_validate(values))
        else:
            args = (
                shlex.split(
                    generate_cli_command({
                        key.replace("-", "_"): value for key, value in load_toml(source).items() if value != []
                    })
                )[1:]
                if entry == "cli"
                else {"pyproject": [], "profile": ["--profile", "selected"], "job": ["--job", "selected"]}[entry]
            )
            run_main_with_args(args, use_builtin_default_formatter=False)
    notices = (
        ("Default formatters", "default"),
        ("Black/isort", "optional"),
        ("Support for Black", "black"),
        ("Support for isort", "isort"),
    )
    for prefix, name in notices:
        assert_output(
            "\n".join(str(item.message) for item in recorded if str(item.message).startswith(prefix)),
            name=name,
            varies_with=NOTICE_FACTS,
        )
    assert_output((tmp_path / "output.py").read_text(encoding="utf-8"), name="model", suffix=".py")


@pytest.mark.parametrize("selection", ["implicit", "both", "new-preset"])
def test_migration_notices_batch_deduplicated(selection: str, tmp_path: Path) -> None:
    """One CLI invocation reports each migration once even with warnings configured as always."""
    shutil.copyfile(DATA_PATH / "jsonschema" / "migration_notice.json", tmp_path / "schema.json")
    source = (DATA_PATH / "config" / "migration_warnings" / f"{selection}.toml").read_text(encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        f"[tool.datamodel-codegen.jobs.first]\n{source}\n"
        f"[tool.datamodel-codegen.jobs.second]\n{source.replace('output.py', 'second.py')}",
        encoding="utf-8",
    )
    with chdir(tmp_path), warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", FutureWarning)
        run_main_with_args(["--all-jobs"], use_builtin_default_formatter=False)
    messages = [str(item.message) for item in recorded if item.category is FutureWarning]
    assert_output("\n".join(messages), name="warnings", varies_with=NOTICE_FACTS)
    assert_output((tmp_path / "output.py").read_text(encoding="utf-8"), name="model", suffix=".py")
    assert_output((tmp_path / "second.py").read_text(encoding="utf-8"), name="model", suffix=".py")


@pytest.mark.parametrize("action", ["ignore", "error"])
def test_migration_api_warning_filters(action: str, tmp_path: Path) -> None:
    """The Python API preserves user warning suppression and warning-as-error behavior."""
    config = GenerateConfig(
        input_file_type="jsonschema",
        output_model_type="dataclasses.dataclass",
        formatters=["black", "isort"],
        output=tmp_path / "output.py",
        disable_timestamp=True,
    )
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter(action, FutureWarning)
        if action == "error":
            with pytest.raises(FutureWarning):
                generate(DATA_PATH / "jsonschema" / "migration_notice.json", config=config)
        else:
            generate(DATA_PATH / "jsonschema" / "migration_notice.json", config=config)
    assert_output("\n".join(str(item.message) for item in recorded))
    assert_output(str((tmp_path / "output.py").exists()), name="file")


def test_migration_error_filter_is_not_consumed_by_cli_scope(tmp_path: Path) -> None:
    """A warning promoted to an error remains an error on subsequent generation attempts."""
    with cli_migration_warning_scope(), warnings.catch_warnings():
        warnings.simplefilter("error", FutureWarning)
        for _ in range(2):
            with pytest.raises(FutureWarning):
                generate(
                    DATA_PATH / "jsonschema" / "migration_notice.json",
                    config=GenerateConfig(
                        input_file_type="jsonschema",
                        formatters=["black", "isort"],
                        output=tmp_path / "output.py",
                        disable_timestamp=True,
                    ),
                )
    assert_output(str((tmp_path / "output.py").exists()))


def _optional_dependency_notices(recorded: list[warnings.WarningMessage]) -> str:
    return "\n".join(
        str(item.message) for item in recorded if str(item.message).startswith(("Jinja2", "Genson", "argcomplete"))
    )


@pytest.mark.parametrize("kind", ["schema", "json", "csv", "custom-template"])
@pytest.mark.parametrize("entry", ["api", "cli"])
def test_optional_dependency_notices_real_generation(kind: str, entry: str, tmp_path: Path) -> None:
    """Jinja2 and Genson notices show only when custom templates or data inputs need them."""
    schema, input_file_type = {
        "schema": (DATA_PATH / "jsonschema" / "migration_notice.json", "jsonschema"),
        "json": (DATA_PATH / "json" / "pet.json", "json"),
        "csv": (DATA_PATH / "csv" / "simple.csv", "csv"),
        "custom-template": (DATA_PATH / "jsonschema" / "migration_notice.json", "jsonschema"),
    }[kind]
    template_dir = DATA_PATH / "templates" if kind == "custom-template" else None
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", FutureWarning)
        if entry == "api":
            generate(
                schema,
                config=GenerateConfig(
                    input_file_type=input_file_type,
                    formatters=["builtin"],
                    custom_template_dir=template_dir,
                    output=tmp_path / "output.py",
                    disable_timestamp=True,
                ),
            )
        else:
            run_main_with_args(
                [
                    *("--input", str(schema), "--input-file-type", input_file_type),
                    *("--output", str(tmp_path / "output.py"), "--disable-timestamp", "--formatters", "builtin"),
                    *(("--custom-template-dir", str(template_dir)) if template_dir else ()),
                ],
                use_builtin_default_formatter=False,
            )
    assert_output(_optional_dependency_notices(recorded), name="notices")


def test_optional_dependency_notices_deduplicated_in_one_cli_invocation(tmp_path: Path) -> None:
    """One CLI invocation reports each optional dependency once even when several jobs need it."""
    shutil.copyfile(DATA_PATH / "json" / "pet.json", tmp_path / "pet.json")
    job = (
        f'input = "pet.json"\ninput-file-type = "json"\nformatters = ["builtin"]\ndisable-timestamp = true\n'
        f'custom-template-dir = "{(DATA_PATH / "templates").as_posix()}"\n'
    )
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.datamodel-codegen.jobs.first]\n{job}output = "first.py"\n'
        f'[tool.datamodel-codegen.jobs.second]\n{job}output = "second.py"\n',
        encoding="utf-8",
    )
    with chdir(tmp_path), warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", FutureWarning)
        run_main_with_args(["--all-jobs"], use_builtin_default_formatter=False)
    assert_output(_optional_dependency_notices(recorded), name="notices")


@pytest.mark.parametrize(
    "requirement",
    [
        pytest.param("datamodel-code-generator[genson]>=0.95", id="genson-extra"),
        pytest.param("Datamodel__Code.Generator[Ruff, ALL]", id="all-extra-normalized"),
        pytest.param("datamodel-code-generator[genson-dev]", id="other-extra"),
        pytest.param('datamodel-code-generator[genson]; sys_platform == "never"', id="marker"),
        pytest.param('datamodel-code-generator[genson]; extra == "codegen"', id="own-extra"),
        pytest.param("datamodel-code-generator", id="no-extra"),
    ],
)
def test_genson_notice_for_installed_requirements(
    requirement: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An installed package that requires the genson extra unconditionally has done what the Genson notice asks.

    An interrupted installation without METADATA and one whose METADATA is not UTF-8 are skipped.
    """
    (tmp_path / "dependent-1.0.dist-info").mkdir()
    (tmp_path / "dependent-1.0.dist-info" / "METADATA").write_text(
        f"Name: dependent\nVersion: 1.0\nRequires-Dist: {requirement}\n", encoding="utf-8"
    )
    (tmp_path / "unfinished-1.0.dist-info").mkdir()
    (tmp_path / "latin-1.0.dist-info").mkdir()
    (tmp_path / "latin-1.0.dist-info" / "METADATA").write_bytes(b"Name: latin\nVersion: 1\nSummary: caf\xe9\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", FutureWarning)
        generate({"a": 1}, config=GenerateConfig(input_file_type="dict", formatters=["builtin"]))
    assert_output(_optional_dependency_notices(recorded), name="notices")


def test_migration_notices_name_the_code_that_called_generate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A notice that ``generate()`` emits names the module that called it, here while that module is imported.

    Neither the frames of the package nor the import machinery's own frames between the module and the test are named,
    so a ``module=`` filter for the calling module matches the notices.
    """
    (tmp_path / "notice_caller.py").write_text(
        "from datamodel_code_generator import InputFileType, generate\n\n"
        "generate({'a': 1}, input_file_type=InputFileType.Dict)\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(tmp_path)

    def notices(*module_filters: str) -> list[warnings.WarningMessage]:
        sys.modules.pop("notice_caller", None)
        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always", FutureWarning)
            for module in module_filters:
                warnings.filterwarnings("ignore", category=FutureWarning, module=module)
            try:
                importlib.import_module("notice_caller")
            finally:
                sys.modules.pop("notice_caller", None)
        return [item for item in recorded if str(item.message).startswith(("Genson", "Default formatters"))]

    left = notices("notice_caller")
    assert_output(
        "".join(
            f"{Path(item.filename).relative_to(tmp_path)}:{item.lineno}: {str(item.message).split('. ')[0]}\n"
            for item in notices()
        )
        + f"left by a module filter for the caller: {len(left)}\n"
    )


def test_cli_notices_name_the_package(tmp_path: Path) -> None:
    """A notice of a CLI invocation names the package, not the code that called ``main()``.

    The console script and the ``__main__.py`` of ``python -m`` both run as ``__main__``, and Python's default filters
    show a ``DeprecationWarning`` raised from ``__main__``, so the CLI shows the notices it showed before they named the
    caller, through either entry point.
    """
    (schema := tmp_path / "schema.json").write_text('{"type": "object", "properties": {"a": {"type": "string"}}}')
    args = ["--input", str(schema), "--input-file-type", "jsonschema", "--output-model-type", "pydantic_v2.BaseModel"]
    with chdir(tmp_path), warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_with_args([*args, "--output", str(tmp_path / "models.py")])
    package = Path(inspect.getfile(generate)).parent
    notice = next(item for item in recorded if "--use-annotated is recommended" in str(item.message))
    env = {
        **{key: value for key, value in os.environ.items() if key != "PYTHONWARNINGS"},
        "PYTHONPATH": str(package.parent),
    }
    entry_points = {
        "console script": ["-c", "import sys; from datamodel_code_generator.__main__ import main; sys.exit(main())"],
        "python -m": ["-m", "datamodel_code_generator"],
    }
    stderr = {
        name: subprocess.run(
            [sys.executable, *entry, *args, "--formatters", "builtin"],
            capture_output=True,
            check=True,
            cwd=tmp_path,
            env=env,
            text=True,
            timeout=120,
        ).stderr
        for name, entry in entry_points.items()
    }
    assert_output(
        f"notice of the CLI run names: {Path(notice.filename).resolve().relative_to(package.resolve()).as_posix()}\n"
        + "".join(
            f"DeprecationWarning lines, {name}: {text.count('DeprecationWarning')}\n" for name, text in stderr.items()
        )
    )


SINGULAR_WORDS_INPUT = DATA_PATH / "openapi" / "keep_singular_words_in_item_names.yaml"
"""Item names of words with no plural form (``address``, ``equipment``, the enum ``access``) and an equal one."""
EQUAL_WORDS_INPUT = DATA_PATH / "openapi" / "singularize_last_word_of_item_names.yaml"
"""Item names inflect 7.6.0 and the built-in rules singularize alike."""
BLOCKED_INFLECT = 'raise ImportError("this inflect is never imported")\n'
"""The module of a stub inflect that proves dcg reads its version only: importing it fails the generation."""
INFLECT_BEFORE_5_6_2 = '''class engine:
    """The singular_noun of an inflect before 5.6.2 for the words of the test input: ``Access`` is its own singular."""

    def singular_noun(self, text):
        if text == "Access":
            return text
        return text[:-1] if text.endswith("s") else False
'''
"""The module of a stub inflect before 5.6.2, which dcg imports to keep its names."""


class _DistributionQueries:
    """A finder of no module and no distribution that records the names importlib.metadata looks for."""

    def __init__(self) -> None:
        self.names: list[str | None] = []

    def find_spec(self, *_args: object) -> None:
        """Find no module."""

    def find_distributions(self, context: importlib.metadata.DistributionFinder.Context) -> Iterator[object]:
        """Record the name looked for and find no distribution."""
        self.names.append(context.name)
        return iter(())


@pytest.fixture
def inflect_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str, str], None]:
    """Install a stub inflect distribution of a version before every other on ``sys.path``, with inflect unimported.

    The test sees the inflect module of the process as unimported; monkeypatch restores it, or its absence, afterwards.
    """
    monkeypatch.setitem(sys.modules, "inflect", None)
    monkeypatch.delitem(sys.modules, "inflect")

    def install(version: str, module: str = BLOCKED_INFLECT) -> None:
        site = tmp_path / "site"
        (dist_info := site / f"inflect-{version}.dist-info").mkdir(parents=True)
        dist_info.joinpath("METADATA").write_text(
            f"Metadata-Version: 2.1\nName: inflect\nVersion: {version}\n", encoding="utf-8"
        )
        (site / "inflect").mkdir()
        site.joinpath("inflect", "__init__.py").write_text(module, encoding="utf-8")
        monkeypatch.syspath_prepend(str(site))

    return install


def _generate_item_names(input_path: Path, **options: object) -> tuple[str, list[str]]:
    """Generate ``input_path`` with ``options`` and return the models and the item name notices it warned."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", FutureWarning)
        models = generate(
            input_path,
            config=GenerateConfig.model_validate({
                "input_file_type": "openapi",
                "output_model_type": "pydantic_v2.BaseModel",
                "formatters": ["builtin"],
                "disable_timestamp": True,
                **options,
            }),
        )
    return str(models), [str(item.message) for item in recorded if str(item.message).startswith("Item model names")]


@pytest.mark.parametrize(
    ("version", "module", "input_path"),
    [
        pytest.param(None, BLOCKED_INFLECT, SINGULAR_WORDS_INPUT, id="installed-7.5"),
        pytest.param("5.6.2", BLOCKED_INFLECT, SINGULAR_WORDS_INPUT, id="5.6.2"),
        pytest.param("7.6.0", BLOCKED_INFLECT, EQUAL_WORDS_INPUT, id="7.6-equal-words"),
        pytest.param("7.6.0", BLOCKED_INFLECT, SINGULAR_WORDS_INPUT, id="7.6"),
        pytest.param("7.10.0", BLOCKED_INFLECT, SINGULAR_WORDS_INPUT, id="7.10"),
        pytest.param("5.0.3", INFLECT_BEFORE_5_6_2, SINGULAR_WORDS_INPUT, id="5.0"),
    ],
)
def test_item_names_of_the_installed_inflect(
    version: str | None, module: str, input_path: Path, inflect_install: Callable[[str, str], None]
) -> None:
    """Name item models as the installed inflect does until it leaves the dependencies, and warn where that differs.

    inflect 7.5 (the one the tests install) and 5.6.2 get the built-in names, unwarned, and inflect is not imported.
    7.6 and later keep a word with no plural form (``AddressItem``, ``Equipment``) and warn once of each name the
    built-in rules name otherwise, never importing inflect; a run of words both name alike does not warn. An inflect
    before 5.6.2 is imported and keeps its names (``Access``), warning only of those that differ from the built-in
    rules.
    """
    if version is not None:
        inflect_install(version, module)
    models, notices = _generate_item_names(input_path)
    assert_output(models, name="models", suffix=".py")
    assert_output("\n".join(notices), name="notices")
    assert_output(str("inflect" in sys.modules), name="imported")


@pytest.fixture
def fresh_singular_names() -> Iterator[None]:
    """Clear the singular helpers' caches, which keep a name's singular by the inflect installed at its first call."""
    get_singular_name.cache_clear()
    get_last_word_singular_name.cache_clear()
    yield
    get_singular_name.cache_clear()
    get_last_word_singular_name.cache_clear()


def _no_singular(_text: str) -> Literal[False]:
    """Give no word a singular: the rules of a caller that passes its own."""
    return False


@pytest.mark.allow_direct_assert("the public helpers return names that no generation of an input writes as they are")
@pytest.mark.usefixtures("fresh_singular_names")
@pytest.mark.parametrize(
    ("version", "module", "expected"),
    [
        pytest.param(
            None,
            BLOCKED_INFLECT,
            ("Pet", "Addres", "EquipmentItem", "Acces", "HomeAddres", "PetsItem"),
            id="installed-7.5",
        ),
        pytest.param(
            "7.6.0",
            BLOCKED_INFLECT,
            ("Pet", "AddressItem", "Equipment", "AccessItem", "HomeAddressItem", "PetsItem"),
            id="7.6",
        ),
        pytest.param(
            "5.0.3",
            INFLECT_BEFORE_5_6_2,
            ("Pet", "Addres", "EquipmentItem", "Access", "HomeAddres", "PetsItem"),
            id="5.0",
        ),
    ],
)
def test_singular_name_helpers_of_the_installed_inflect(
    version: str | None,
    module: str,
    expected: tuple[str, ...],
    inflect_install: Callable[[str, str], None],
) -> None:
    """Without ``rules``, the public singular helpers give the singulars the installed inflect names item models by.

    So a direct caller keeps 0.109.0's names on every install until inflect leaves the dependencies: inflect 7.5 gets
    the built-in rules, 7.6 keeps a word with no plural form (``AddressItem``, ``Equipment``), an inflect before 5.6.2
    its own answers (``Access``). A caller's own ``rules`` decide whatever is installed.
    """
    if version is not None:
        inflect_install(version, module)
    names = (
        get_singular_name("Pets"),
        get_singular_name("Address"),
        get_singular_name("Equipment"),
        get_singular_name("Access"),
        get_last_word_singular_name("HomeAddress"),
        get_singular_name("Pets", rules=_no_singular),
    )
    assert names == expected


@pytest.mark.parametrize(
    "options",
    [
        pytest.param({"keep_singular_words_in_item_names": True}, id="option"),
        pytest.param({"keep_singular_words_in_item_names": False}, id="no-option"),
        pytest.param({"preset": "standard-py312-20261208"}, id="preset"),
        pytest.param({}, id="unset"),
    ],
)
def test_item_names_by_the_option_read_no_inflect(
    options: dict[str, object], inflect_install: Callable[[str, str], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Either form of the option names item models by the built-in rules and reads no installed inflect.

    With inflect 7.6 installed, the option (also through the 20261208 presets) and its ``--no-`` form name the items
    by the rules they choose, warn nothing, and look up no inflect distribution, which a generation without either
    form looks up.
    """
    inflect_install("7.6.0", BLOCKED_INFLECT)
    queries = _DistributionQueries()
    monkeypatch.setattr(sys, "meta_path", [queries, *sys.meta_path])
    models, notices = _generate_item_names(SINGULAR_WORDS_INPUT, **options)
    assert_output(models, name="models", suffix=".py")
    assert_output(f"notices: {len(notices)}\ninflect looked up: {'inflect' in queries.names}", name="reads")


@pytest.mark.parametrize("scope", ["api", "cli"])
def test_item_name_notice_in_every_generation(scope: str, inflect_install: Callable[[str, str], None]) -> None:
    """Warn of the item names in each of two generations of one process, and once in one CLI invocation."""
    inflect_install("7.6.0", BLOCKED_INFLECT)
    with cli_migration_warning_scope() if scope == "cli" else contextlib.nullcontext():
        notices = [notice for _ in range(2) for notice in _generate_item_names(SINGULAR_WORDS_INPUT)[1]]
    assert_output(f"notices: {len(notices)}")


def test_item_name_notice_names_the_words_of_each_job_in_a_cli_batch(
    inflect_install: Callable[[str, str], None], tmp_path: Path
) -> None:
    """Two jobs of one CLI invocation that change different words each warn, naming their own words."""
    inflect_install("7.6.0", BLOCKED_INFLECT)
    other_words = tmp_path / "progress.yaml"
    other_words.write_text(
        "openapi: 3.0.3\ninfo: {title: other words, version: '1'}\npaths: {}\n"
        "components:\n  schemas:\n    Task:\n      type: object\n      properties:\n"
        "        progress:\n          type: array\n"
        "          items: {type: object, properties: {percent: {type: integer}}}\n",
        encoding="utf-8",
    )
    with cli_migration_warning_scope():
        notices = [
            notice
            for input_path in (SINGULAR_WORDS_INPUT, other_words, other_words)
            for notice in _generate_item_names(input_path)[1]
        ]
    assert_output("\n".join(notice.rpartition("Item names that change: ")[2] for notice in notices))


ITEMS_A_MAP_NAMES = """\
openapi: 3.1.0
info: {title: item names a map gives, version: '1'}
paths: {}
components:
  schemas:
    Venue:
      type: object
      properties:
        equipment:
          type: array
          items: {type: object, properties: {serial: {type: integer}}}
        address:
          type: array
          items: {type: object, properties: {city: {type: string}}}
        progress:
          type: [object, 'null']
          additionalProperties:
            type: array
            items: {type: object, properties: {percent: {type: integer}}}
    Truck:
      type: object
      properties:
        equipment:
          type: array
          items: {type: object, properties: {weight: {type: number}}}
"""
"""Item models of words with no plural form: ``equipment`` in two models, ``address``, and ``progress`` in a map."""


def _item_key(model: str, field: str, *, map_values: bool = False) -> str:
    """Return the ``--model-name-map`` path key of the item model of the array ``field``, or of its map's arrays."""
    special = "#-datamodel-code-generator-#-{}-#-special-#".format
    values = f"{special('object')}{special('additionalProperties')}" if map_values else ""
    return f"#/components/schemas/{model}/{field}{values}{special('array')}/0{special('object')}"


@pytest.mark.parametrize(
    "model_name_map",
    [
        pytest.param({_item_key("Venue", "equipment"): "Gear"}, id="path-of-one"),
        pytest.param({_item_key("Venue", "equipment"): "Gear", _item_key("Truck", "equipment"): "Load"}, id="paths"),
        pytest.param({"address": "Place"}, id="original-name"),
        pytest.param({"AddressItem": "Place"}, id="generated-name"),
        pytest.param({_item_key("Venue", "progress", map_values=True): "Step"}, id="map-value-path"),
        pytest.param({"ProgressItem": "Step"}, id="map-value-final-name"),
    ],
)
def test_item_name_notice_leaves_out_items_a_map_names_by_schema(
    model_name_map: dict[str, str], inflect_install: Callable[[str, str], None], tmp_path: Path
) -> None:
    """Leave out of the item name notice a model that ``--model-name-map`` names by its path or original name.

    Such a key gives the model one name under either singular rule; a key of the generated name matches under one
    only, so that name stays listed, and so does a name another model still asks for (``Equipment`` of ``Truck``).
    The item model of a typed map value gives its name way until the parse ends: a path key names it as it is
    created, a key of its final name only at the end, so that name stays listed.
    """
    inflect_install("7.6.0", BLOCKED_INFLECT)
    (input_path := tmp_path / "items.yaml").write_text(ITEMS_A_MAP_NAMES, encoding="utf-8")
    models, notices = _generate_item_names(
        input_path, model_name_map=model_name_map, use_typed_nullable_map_values=True
    )
    classes = " ".join(
        line.removeprefix("class ").partition("(")[0] for line in models.splitlines() if line.startswith("class ")
    )
    assert_output("\n".join([classes, *(notice.rpartition("Item names that change: ")[2] for notice in notices)]))
