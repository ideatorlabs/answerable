from __future__ import annotations

from pathlib import Path

import pytest

from answerable.config import DEFAULT_BANNED_PHRASES, Config, load_config, parse_config

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def test_defaults_without_a_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    cfg = load_config()
    assert cfg == Config()
    assert cfg.content.answer_first_words == 60
    assert cfg.content.max_paragraph_sentences == 5
    assert cfg.content.banned_phrases == list(DEFAULT_BANNED_PHRASES)
    assert cfg.matrix.log == "matrix.jsonl" and cfg.cadence.log == "DONE.md"
    assert cfg.indexnow.endpoint == "https://api.indexnow.org/indexnow"
    assert sorted(cfg.cadence.weekdays) == ["fri", "mon", "sat", "sun", "thu", "tue", "wed"]
    assert cfg.cadence.monthly and cfg.cadence.quarterly
    assert not cfg.matrix.provider.configured


def test_default_file_in_current_folder_is_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "answerable.toml").write_text('[site]\nname = "Example Co"\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    cfg = load_config()
    assert cfg.site.name == "Example Co" and cfg.path == "answerable.toml"


def test_explicit_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "nope.toml")


def test_example_config_loads_cleanly() -> None:
    cfg = load_config(EXAMPLES / "answerable.toml")
    assert cfg.warnings == []
    assert cfg.site.brand_names == ["Example Co", "ExampleCo", "Example Company"]
    assert cfg.site.own_domains == ["docs.example.com", "example.com"]
    assert cfg.site.competitors == ["Sample Store", "Demo Supplies"]
    assert cfg.cadence.weekdays["sat"].checks[0] == "Update the public price-history dataset"
    assert cfg.cadence.weekdays["mon"].focus == "Technical health and Search Console"


def test_full_parse_and_unknown_keys_warn() -> None:
    cfg = parse_config(
        {
            "site": {
                "url": "https://www.example.com/",
                "name": "Example Co",
                "aliases": "ExampleCo",
                "colour": 1,
            },
            "content": {
                "banned_phrases": ["synergy"],
                "answer_first_words": 40,
                "max_paragraph_sentences": 0,
            },
            "matrix": {
                "questions": "q.toml",
                "engines": ["chatgpt"],
                "provider": {
                    "base_url": "https://llm.example.test/v1",
                    "model": "m",
                    "api_key_env": "K",
                    "x": 1,
                },
            },
            "cadence": {
                "weekdays": {
                    "Monday": "Fixes only",
                    "fri": {"focus": "Matrix", "checks": ["Ask", 3], "extra": 1},
                },
                "monthly": ["M"],
                "max_age_days": True,
            },
            "indexnow": {"key": "abcdef0123456789", "key_location": "https://example.com/k.txt"},
            "extras": {},
        }
    )
    assert cfg.site.aliases == ["ExampleCo"] and cfg.site.own_domains == ["example.com"]
    assert cfg.content.banned_phrases == ["synergy"] and cfg.content.answer_first_words == 40
    assert cfg.content.max_paragraph_sentences == 5
    assert cfg.matrix.provider.configured and cfg.matrix.questions == "q.toml"
    assert cfg.cadence.weekdays["mon"].focus == "Fixes only" and cfg.cadence.weekdays["mon"].checks == []
    assert cfg.cadence.weekdays["fri"].checks == ["Ask"]
    assert cfg.cadence.monthly == ["M"] and cfg.cadence.max_age_days == 30
    assert cfg.indexnow.key == "abcdef0123456789"
    assert cfg.warnings == [
        "unknown section [extras] ignored",
        "unknown key site.colour ignored",
        "unknown key matrix.provider.x ignored",
        "content.max_paragraph_sentences should be a positive whole number; using 5",
        "unknown key cadence.weekdays.fri.extra ignored",
        "cadence.max_age_days should be a positive whole number; using 30",
    ]


def test_wrong_types_warn_and_fall_back() -> None:
    cfg = parse_config(
        {
            "site": "oops",
            "content": {"banned_phrases": [1, 2]},
            "matrix": {"log": 5},
            "cadence": {"weekdays": {"xyz": "?", "tue": 4}},
        }
    )
    assert cfg.site.name == "" and cfg.content.banned_phrases == []
    assert cfg.matrix.log == "matrix.jsonl"
    assert cfg.warnings == [
        "[site] should be a table; ignored",
        "content.banned_phrases should be a list of strings; ignored",
        "matrix.log should be a string; ignored",
        "unknown weekday [cadence.weekdays] xyz ignored",
        "cadence.weekdays.tue should be a string or a table",
    ]
