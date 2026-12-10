from app import explainer
from app.explainer import FALLBACK_TEMPLATE, explain
from app.models import Violation


def test_uses_template_for_code(monkeypatch):
    monkeypatch.setitem(explainer.TEMPLATES, "blocked", "Cell ({x}, {y}) blocks {what}.")
    [out] = explain([Violation(code="blocked", x=1, y=2, details={"what": "the door"})])
    assert out.code == "blocked"
    assert out.text == "Cell (1, 2) blocks the door."


def test_unknown_code_uses_fallback_without_dropping_it():
    [out] = explain([Violation(code="no_template_yet")])
    assert out.text == FALLBACK_TEMPLATE.format(code="no_template_yet")


def test_code_names_in_details_read_as_words(monkeypatch):
    monkeypatch.setitem(explainer.TEMPLATES, "lost", "The {kind} near the {other} broke {rule}.")
    details = {"kind": "player_spawn", "other": "enemy", "rule": "max_density"}
    [out] = explain([Violation(code="lost", details=details)])
    assert out.text == "The player spawn near the enemy broke max_density."


def test_template_missing_a_detail_uses_fallback_without_dropping_it(monkeypatch, caplog):
    monkeypatch.setitem(explainer.TEMPLATES, "blocked", "Cell ({x}, {y}) blocks {what}.")
    out = explain([Violation(code="blocked", x=1, y=2), Violation(code="no_template_yet")])
    assert [e.code for e in out] == ["blocked", "no_template_yet"]
    assert out[0].text == FALLBACK_TEMPLATE.format(code="blocked")
    assert "blocked" in caplog.text
