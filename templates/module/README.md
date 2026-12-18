# templates/module

`python -m sgauto new-module <name>` builds a module in every layer (`docs/04-modules/README.md` §1).
The layout and package docstrings are in the generator (`src/sgauto/cli.py`, `plan_module`); the two
files a person fills in come from their templates: `config/modules/_template.yaml` and
`docs/04-modules/_template.md`.
