## `--search-options` {#search-options}

Look up options of the command line by flag, config field or words, then exit (experimental).

Each option found is printed with its flags, category, help, choices, `pyproject.toml` key, its relations to other
options, the dated presets that set it and what the option recommender does with it. The search reads only the
installed package: no `pyproject.toml`, no input and no other option but `--output-format`.

How the query is read:

- One word that starts with a dash is a flag and finds only the option of that flag, such as `--use-annotated`,
  `--no-use-annotated` or `-h`. A flag nothing has finds nothing; it is not searched for as words.
- One word that is the name of an option or a config field finds that option: `use-annotated` and `use_annotated`
  find `--use-annotated`, and `formatters` finds both options of that field, `--formatters` and `--no-formatters`.
  To search the help texts for such a word, add a second word.
- Other queries are words: an option is found when every word is in its flags, config field, category, group, help
  or choices. Case does not matter, and `_` is read as `-`.

The options are printed in the order `--help` lists them. A query that finds nothing prints
`No option matches "<query>".` and exits 0.

Argparse reads a value that starts with a dash as another option, so write a flag as the query with `=`:
`--search-options=--use-annotated`, or write its name, `--search-options use-annotated`.

With `--output-format json` the options are the `items` of a `search-options` payload. Each item has the keys of an
option of the `--generate-prompt --output-format json` payload, and `group`, `pyproject_key`, `relations`, `presets`
(for each kind of dated preset that sets the option: the first date, the newest date and the groups of the newest
date that set it, with their values) and `recommender` (`decision` is `rules` with the rule ids that set it,
`not-set-by-rules` with the registry's category and reason, or `preset` when the dated preset it starts from decides
it). `--output-format-json-schema structured-output` describes the payload.

The search runs before generation and before `pyproject.toml` is read, so input and generation options beside it are
ignored, as are `--list-deprecations` and `--list-experimental`. `--recommend-options` cannot be used with it. A
command that prints and exits before it runs instead, and nothing is searched: `--install-skill`, `--version`,
`--output-format-json-schema`, `--generate-pyproject-config` and `--generate-prompt`.

!!! tip "Usage"

    ```bash
    datamodel-codegen --search-options=--use-annotated # (1)!
    datamodel-codegen --search-options use_annotated # (2)!
    datamodel-codegen --search-options "strict nullable" # (3)!
    datamodel-codegen --search-options "xml schema" --output-format json # (4)!
    ```

    1. :material-arrow-left: Find the option of a flag
    2. :material-arrow-left: Find the option of a config field
    3. :material-arrow-left: Find the options whose texts hold both words
    4. :material-arrow-left: Print the options found as JSON items

??? example "Text output"

    ```text
    $ datamodel-codegen --search-options=--use-annotated
    --use-annotated, --no-use-annotated
      category: Typing Customization
      Use typing.Annotated for Field(). Also, `--field-constraints` option will be enabled.
      Will become default for Pydantic v2 in a future version.
      pyproject.toml: use-annotated
      implies --field-constraints=True
      preset standard: since 20260619; 20261208 sets True
      preset practical: since 20260619; 20261208 sets True
      recommender: not set by its rules (preset): Set by every dated preset; the recommendation starts from the preset.
    ```

!!! warning "Experimental"

    How a query matches and the `presets` and `recommender` keys of the items may change.
