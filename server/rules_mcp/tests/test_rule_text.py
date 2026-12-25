"""get_rule_text: whole rules from the parser's JSON (not the overlapping
search chunks), for a reader opening a cited rule (TODO T2)."""

import json
from pathlib import Path

import pytest

from rules_mcp import server

HIERARCHY = [{
    "heading": "7. Additional Rules",
    "sections": [{
        "section_id": "702", "section_title": "Keyword Abilities",
        "rules": [{
            "rule_id": "702.19", "text": "Trample",
            "subrules": [
                {"subrule_id": "702.19a", "text": "Trample is a static ability."},
                {"subrule_id": "702.19b", "text": "The controller first assigns lethal damage."},
            ],
        }],
    }],
}]


@pytest.fixture
def rules_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(HIERARCHY), encoding="utf-8")
    monkeypatch.setattr(server.Config, "PDF_PARSER_DIR", str(tmp_path))
    monkeypatch.setattr(server.Config, "RULES_JSON_FILENAME", "rules.json")
    monkeypatch.setattr(server, "_rule_index", None)
    return path


def test_known_rules_come_back_whole_and_unknown_ones_are_left_out(rules_json: Path) -> None:
    out = json.loads(server.get_rule_text(["702.19", "999.9"]))
    assert out == {"702.19": {
        "section": "702. Keyword Abilities",
        "text": "Trample",
        "subrules": [
            {"id": "702.19a", "text": "Trample is a static ability."},
            {"id": "702.19b", "text": "The controller first assigns lethal damage."},
        ],
    }}


def test_a_rules_update_is_picked_up(rules_json: Path) -> None:
    assert "702.19" in json.loads(server.get_rule_text(["702.19"]))
    HIERARCHY_2 = json.loads(json.dumps(HIERARCHY))
    HIERARCHY_2[0]["sections"][0]["rules"][0]["text"] = "Trample (updated)"
    rules_json.write_text(json.dumps(HIERARCHY_2), encoding="utf-8")
    import os
    os.utime(rules_json, (rules_json.stat().st_atime, rules_json.stat().st_mtime + 10))
    assert json.loads(server.get_rule_text(["702.19"]))["702.19"]["text"] == "Trample (updated)"


def test_no_parsed_rules_yet_returns_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(server.Config, "PDF_PARSER_DIR", str(tmp_path / "missing"))
    monkeypatch.setattr(server, "_rule_index", None)
    assert server.get_rule_text(["702.19"]) == "{}"
