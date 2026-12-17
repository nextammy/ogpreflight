# Contributing

Thanks for helping make link previews less painful.

## Setup

```bash
git clone https://github.com/nextammy/ogpreflight
cd ogpreflight
pip install -e . pytest
pytest
```

The tool has no runtime dependencies. Please keep it that way: only the Python standard library in `src/`.

## Adding a rule

1. Register it in `src/ogpreflight/rules.py` with `_rule(id, severity, summary)`.
2. Add the check in `check_page` or `_check_image`. Messages should say what is wrong, which platform it affects and how to fix it.
3. Add a test in `tests/test_rules.py`.
4. Add a row to the rules table in `README.md`.

If a rule is based on a platform limit, link the source in your pull request.

## Reporting a wrong limit

Platforms change their rules. If a limit here is out of date, open an issue with a link to the platform's docs or a screenshot of what you saw.
