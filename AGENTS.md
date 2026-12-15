# Instructions for coding agents

See `docs/development-contributing.md` for the development setup and the test helpers. Run the commands below, and
the ones failures print, inside the development environment (`.tox/dev` from `tox run -e dev`, or prefix them with
`uv run` in a uv environment).

## Tests

- Add e2e tests with the existing helpers (`run_main_and_assert`, `assert_output`, ...) and give them no expected
  path: pytest names, shares and splits stored files itself (`tests/test_assert_helper_usage.py`, ratchet
  `named-stored-output@tests`).
- `name=` says what an output is in its test (`stdout`, `model`), never the case; an output that depends on the
  environment names the deciding fact with `varies_with=` (an entry of `tests/capabilities.py`):
  `python scripts/check_source_rules.py --rule output-name --rule environment-picked-output`.
- Two outputs under one `name=` in one test must be equal: that is how a test compares two runs or trees. `against=`
  compares with a tracked document or another copy of the package runtime and stores nothing.
- Run `pytest '<test>'` and commit every file it writes (`tests/data/expected/**`, `tests/**/*.refs`); never edit
  them by hand. A failure prints the command that updates them (`--inline-snapshot=fix`, or
  `python scripts/fix_expected.py ...` after `dcg-expected-fix:` on CI).

## Before committing

- Run `python -m scripts.verify` (see "Verifying a change before a commit" in `docs/development-contributing.md`). It
  fails on a test, a differing cell or a flaky cell; a change meant to change output lists the differences you then
  declare.

## Adding an option

- Follow "Adding a New CLI Option" in `docs/development-contributing.md`;
  `test_every_option_is_registered_with_the_recommender` says how to register the option with the recommender.

## Changing the parser

[Model processing passes](docs/architecture.md#model-processing-passes) lists the passes in order, when each fact
becomes final and where a decision belongs.

- Run `python -m scripts.where <option, symbol, pass, fact, legacy row or path:line>` before reading the page: it
  prints where a decision lives, its pass and facts, its uses and its tests.
- List the facts a decision reads and put it after the pass where the last of them becomes final, or move the pass
  that sets the fact earlier. Never predict what a later pass will do. Decide scope on the schema object (a marker set
  where the document is rewritten), not from the parse path.
- Read a decision where the code that made it records it. Never rebuild it later from the shape of the built models
  (`base_classes`, `data_types`, `reference.source`), from a schema path or by loading the schema again; if nothing
  records it yet, record it where it is made.
- Before a fix adds more than 80 lines or three functions to `src`, its design names the existing home it could
  generalize and the upstream fact it could record instead, and says why neither does the job. Folding the new code
  into one long function counts the same.
- Never change a node that other models share in place: replace it in each holder through the generation store's
  mutation APIs. heki (pre-commit hook `heki`, `scripts/heki.toml`) reports graph writes and store calls outside the
  store; its baseline `scripts/heki_baseline.toml` only shrinks. A new attribute of the graph gets a row in
  `scripts/fact_tables.py`, then `python scripts/build_heki_contracts.py`.
- Declare every pass in `scripts/pass_decls.py` and list it by name in the pipeline tables of `Parser`;
  `scripts/check_pass_pipeline.py` says what is missing. heki sees only the calls it resolves, so no heki finding does
  not mean a pass keeps to its declaration.
- The finality check (`DATAMODEL_CODE_GENERATOR_CHECK_FACT_FINALITY`, on in the Python 3.14 coverage shards and on
  `main`) reads the pipeline tables and the freeze list `tests/checks/freezes.py`: a row freezes at B1 unless the list
  says otherwise, and only the modules it names as late writers change it after that. A pass that must write a row
  later adds its module to the row's group there, with the reason.
- A pass with nothing to do returns early at the top of its body, reading once the collection the body iterates (never
  a proxy such as the number of modules); its `when` reads only options.
- For a fix that spans passes, write the design (the facts it reads, where each becomes final, the outputs it changes,
  and since which release) and have it reviewed before implementing.

## Opening several pull requests

- Before you open a pull request while others of yours are open, merge them one after another onto `main` in a
  scratch clone, then run `tox run -e generated-docs-check` and `python -m scripts.verify` on the result. Two pull
  requests that merge cleanly with `main` can still conflict with each other, or only once a third one is in.
- `merge=union` in `.gitattributes` does not apply on GitHub: turn it off in the clone (`*.refs merge=text` in
  `.git/info/attributes`) so a merge fails where GitHub's would.
- If they conflict, or one needs another, open them as a stack with `gh stack` (the `github/gh-stack` extension),
  the pull request the others need at the bottom.

## Opening issues and pull requests

These rules are for agents working for someone who is not a maintainer of this repository (policy:
`.github/CONTRIBUTING.md`).

- Open an issue or a pull request only for a problem the person you work for met in their own use, or reproduced on
  the current `main` after reading the code. Write how they met it, in their words, with the schema and the command.
- Link every pull request to its issue (`Fixes #<n>`); if there is none, open the issue first. Do not open a pull
  request for an issue assigned to a maintainer unless a maintainer asked for one in that issue.
- Do not open issues or pull requests without the person's review of the text and the change.
