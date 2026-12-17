import json
import os
import re

from ogpreflight import __version__
from ogpreflight.rules import RULES

ROOT = os.path.join(os.path.dirname(__file__), "..")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def test_skill_frontmatter():
    text = read("skills", "ogpreflight", "SKILL.md")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert match, "SKILL.md needs YAML front matter"
    fields = dict(line.split(": ", 1) for line in match.group(1).splitlines())
    assert fields["name"] == "ogpreflight"
    assert 50 < len(fields["description"]) <= 1024


def test_plugin_manifests_match_version():
    plugin = json.loads(read(".claude-plugin", "plugin.json"))
    market = json.loads(read(".claude-plugin", "marketplace.json"))
    assert plugin["name"] == "ogpreflight" == market["plugins"][0]["name"]
    assert plugin["version"] == __version__
    assert f'version = "{__version__}"' in read("pyproject.toml")


def test_readme_lists_every_rule():
    readme = read("README.md")
    for rule_id in RULES:
        assert f"`{rule_id}`" in readme, rule_id


def test_no_em_dashes_in_docs():
    for parts in (("README.md",), ("CONTRIBUTING.md",), ("CHANGELOG.md",), ("skills", "ogpreflight", "SKILL.md")):
        assert "\u2014" not in read(*parts), parts
