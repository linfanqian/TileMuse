import io
import json
import zipfile
from random import Random

import httpx2
import pytest
from fastapi.testclient import TestClient

from app import api, explainer
from app.api import MAX_MESSAGES
from app.drawing import placeables, tool_tiles
from app.generator import generate
from app.interview import MAX_MESSAGE
from app.kits import ASSETS
from app.llm import TextDelta
from app.main import app
from app.models import MAX_OBJECTS, MAX_SIZE, GameMap
from app.spec import MapSpec, Recipe, SpecDraft
from app.tiled import FIRST_GID, to_tiled
from app.tileset import load_tileset

client = TestClient(app)


def test_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_generate_requires_seed(make_spec):
    res = client.post("/api/generate", json={"spec": make_spec().model_dump(mode="json")})
    assert res.status_code == 422


def test_generate_then_validate_roundtrip(make_spec):
    spec = make_spec().model_dump(mode="json")  # No spawn: a map may have none.
    res = client.post("/api/generate", json={"spec": spec, "seed": 1})
    assert res.status_code == 200
    generated = res.json()
    assert generated["violations"] == []
    assert generated["explanations"] == []

    res = client.post("/api/validate", json={"spec": spec, "map": generated["map"]})
    assert res.status_code == 200
    assert res.json()["violations"] == []

    res = client.post("/api/export", json={"spec": spec, "map": generated["map"]})
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/zip"
    assert 'filename="tilemuse-map.zip"' in res.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(res.content)) as archive:
        assert sorted(archive.namelist()) == ["tilemuse-map.tmj", "tilesheet.png"]
        tiled = json.loads(archive.read("tilemuse-map.tmj"))
    assert tiled["type"] == "map"
    assert tiled["tilesets"][0]["image"] == "tilesheet.png"


def test_validate_explains_each_violation(make_spec):
    spec = make_spec(
        width=5,
        height=5,
        objects=[{"kind": "player_spawn", "count": 1}],
        rules=[{"type": "max_density", "max": 0.2}],
    ).model_dump(mode="json")
    # All walls: no spawn, no door, both keys on a wall, and 2 objects on 9 interior tiles.
    walls = {
        "width": 5,
        "height": 5,
        "tiles": [[1] * 5 for _ in range(5)],
        "objects": [{"kind": "key", "x": 0, "y": 0}, {"kind": "key", "x": 1, "y": 1}],
    }
    res = client.post("/api/validate", json={"spec": spec, "map": walls})
    assert res.status_code == 200
    body = res.json()
    assert [v["code"] for v in body["violations"]] == [
        "missing_object",
        "door_count",
        "object_on_wall",
        "object_on_wall",
        "max_density",
    ]
    assert [e["code"] for e in body["explanations"]] == [v["code"] for v in body["violations"]]
    assert body["explanations"][0]["text"].startswith("Too few of player spawn")


def test_validate_keeps_a_violation_whose_template_cannot_be_filled(make_spec, monkeypatch):
    monkeypatch.setitem(explainer.TEMPLATES, "door_count", "Doors: {no_such_detail}.")
    spec = make_spec(width=6, height=6).model_dump(mode="json")
    room = {"width": 6, "height": 6, "tiles": [[1] * 6 for _ in range(6)], "objects": []}
    res = client.post("/api/validate", json={"spec": spec, "map": room})
    assert res.status_code == 200
    body = res.json()
    codes = [v["code"] for v in body["violations"]]
    assert "door_count" in codes
    assert [e["code"] for e in body["explanations"]] == codes
    assert "Rule 'door_count' was violated." in [e["text"] for e in body["explanations"]]


def test_zone_lays_a_zone_out_at_a_size_it_may_take():
    res = client.post(
        "/api/zone", json={"kit": "farm", "kind": "farm_plot", "width": 9, "height": 5}
    )
    assert res.status_code == 200
    plot = res.json()
    assert (plot["layer"], plot["size"]) == ("zone", [9, 5])
    layout = GameMap.model_validate(plot["layout"])
    assert (layout.width, layout.height) == (9, 5)
    assert layout.crops and all(c.zone == 0 for c in layout.crops)
    again = client.post(
        "/api/zone", json={"kit": "farm", "kind": "farm_plot", "width": 9, "height": 5}
    )
    assert again.json() == plot
    # Past its largest, a zone that can't be sized, and a house, which places as a building.
    for body in (
        {"kit": "farm", "kind": "farm_plot", "width": 17, "height": 5},
        {"kit": "dungeon", "kind": "shrine", "width": 6, "height": 4},
        {"kit": "farm", "kind": "house", "width": 5, "height": 4},
        {"kit": "dungeon", "kind": "farm_plot", "width": 6, "height": 4},
    ):
        assert client.post("/api/zone", json=body).status_code == 422, body
    shrine = client.post(
        "/api/zone", json={"kit": "dungeon", "kind": "shrine", "width": 5, "height": 4}
    )
    assert shrine.status_code == 200 and shrine.json()["kind"] == "shrine"


def test_draw_returns_the_tiles_the_export_uses(make_spec):
    spec = make_spec(kit="dungeon", objects=[{"kind": "enemy", "count": 1}])
    game_map = client.post(
        "/api/generate", json={"spec": spec.model_dump(mode="json"), "seed": 1}
    ).json()["map"]
    res = client.post("/api/draw", json={"kit": "dungeon", "map": game_map})
    assert res.status_code == 200
    drawing = res.json()
    assert (drawing["tile_size"], drawing["columns"]) == (16, 12)
    assert (drawing["width"], drawing["height"], drawing["shift"]) == (16, 13, 1)
    assert drawing["tools"] == tool_tiles("dungeon")  # So the palette shows the kit.
    # So the editor knows how many cells each prop covers.
    sizes = load_tileset().prop_sizes("dungeon")
    assert drawing["prop_sizes"] == {kind: list(size) for kind, size in sizes.items()}
    assert drawing["prop_sizes"]["grave"] == [1, 2]
    # So the editor can offer what the kit places.
    listed = placeables("dungeon", api._zone_layouts("dungeon"))
    assert drawing["placeables"] == [p.model_dump(mode="json") for p in listed]
    assert drawing["zones"] == load_tileset().kits["dungeon"].zone_kinds
    grave = next(p for p in drawing["placeables"] if p["kind"] == "grave")
    assert (grave["layer"], grave["size"], len(grave["tiles"])) == ("prop", [1, 2], 2)

    tiled = to_tiled(GameMap.model_validate(game_map), "dungeon")
    for name in ("floor", "walls"):
        drawn = [0 if t is None else t + FIRST_GID for row in drawing[name] for t in row]
        assert drawn == next(layer for layer in tiled["layers"] if layer["name"] == name)["data"]
    ((obj,), (exported,)) = (
        drawing["objects"],
        next(layer for layer in tiled["layers"] if layer["name"] == "objects")["objects"],
    )
    assert obj["tile"] + FIRST_GID == exported["gid"]


def test_draw_rejects_an_unknown_kit():
    game_map = {"width": 1, "height": 1, "tiles": [[0]]}
    res = client.post("/api/draw", json={"kit": "moon", "map": game_map})
    assert res.status_code == 422


def test_serves_the_tile_sheet():
    res = client.get("/api/tilesheet.png")
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/png"
    assert res.content == (ASSETS / "tilesheet.png").read_bytes()


def test_rejects_map_whose_tiles_do_not_match_its_size(make_spec):
    bad_map = {"width": 3, "height": 2, "tiles": [[0, 0, 0], [0, 0]]}
    spec = make_spec().model_dump(mode="json")
    for route in ("/api/export", "/api/validate"):
        res = client.post(route, json={"spec": spec, "map": bad_map})
        assert res.status_code == 422


def test_validate_rejects_map_of_a_different_size_than_the_spec(make_spec):
    spec = make_spec(width=5, height=5).model_dump(mode="json")
    wide = {"width": 6, "height": 5, "tiles": [[0] * 6 for _ in range(5)]}
    res = client.post("/api/validate", json={"spec": spec, "map": wide})
    assert res.status_code == 422
    assert "the spec asks for 5x5" in res.text


@pytest.mark.parametrize(
    "game_map",
    [
        pytest.param({"width": 129, "height": 1, "tiles": [[0] * 129]}, id="too wide"),
        pytest.param({"width": 1, "height": 129, "tiles": [[0]] * 129}, id="too tall"),
        # Width and height within the cap, so only the caps on the tile lists can refuse these.
        pytest.param({"width": 1, "height": 1, "tiles": [[0]] * 129}, id="too many rows"),
        pytest.param({"width": 1, "height": 1, "tiles": [[0] * 129]}, id="row too long"),
        pytest.param(
            {
                "width": 1,
                "height": 1,
                "tiles": [[0]],
                "objects": [{"kind": "key", "x": 0, "y": 0}] * (MAX_OBJECTS + 1),
            },
            id="too many objects",
        ),
    ],
)
def test_rejects_map_over_the_size_limits(make_spec, game_map):
    spec = make_spec().model_dump(mode="json")
    for route in ("/api/export", "/api/validate", "/api/draw"):
        body = {"map": game_map, **({"kit": "dungeon"} if route == "/api/draw" else {"spec": spec})}
        res = client.post(route, json=body)
        assert res.status_code == 422, route
        # Refused by the cap itself, not by /validate's spec-size check, which would also 422.
        errors = res.json()["detail"]
        assert any(
            e["loc"][1] == "map" and e["type"] in {"less_than_equal", "too_long"} for e in errors
        ), (route, errors)


def test_accepts_map_at_the_size_limit(make_spec):
    spec = make_spec(width=MAX_SIZE, height=MAX_SIZE)
    game_map = generate(spec, Random(1))
    res = client.post(
        "/api/validate",
        json={"spec": spec.model_dump(mode="json"), "map": game_map.model_dump(mode="json")},
    )
    assert res.status_code == 200


def test_rejects_map_with_object_outside_it(make_spec):
    bad_map = {
        "width": 2,
        "height": 1,
        "tiles": [[0, 0]],
        "objects": [{"kind": "chest", "x": 2, "y": 0}],
    }
    spec = make_spec().model_dump(mode="json")
    res = client.post("/api/export", json={"spec": spec, "map": bad_map})
    assert res.status_code == 422


def test_generate_rejects_invalid_spec(make_spec):
    spec = make_spec().model_dump(mode="json")
    spec["objects"] = [{"kind": "dragon", "count": 1}]
    res = client.post("/api/generate", json={"spec": spec, "seed": 1})
    assert res.status_code == 422


def test_generate_tags_a_spec_conflict_with_its_field(make_spec):
    spec = make_spec().model_dump(mode="json")
    spec["doors"] = 8
    spec["width"] = spec["height"] = 6
    res = client.post("/api/generate", json={"spec": spec, "seed": 1})
    assert res.status_code == 422
    [error] = res.json()["detail"]
    assert error["loc"] == ["body", "spec"]
    assert error["ctx"] == {"field": "doors"}
    assert "doors do not fit" in error["msg"]


IDEA = {"role": "user", "content": "a creepy library where the player sneaks past guards"}
QUESTION = {"field": "mood", "reason": "Mood sets the lighting.", "suggestions": ["creepy", "calm"]}


def interview_events(body):
    res = client.post("/api/interview", json=body)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/jsonl")
    return [json.loads(line) for line in res.text.splitlines()]


def test_interview_streams_text_then_done(fake_llm):
    draft = SpecDraft(theme="abandoned library").model_dump()
    fake_llm.reply("What mood?", submit={"draft": draft, "question": QUESTION})
    text, done = interview_events({"messages": [IDEA]})
    assert text == {"type": "text", "text": "What mood?"}
    assert done["type"] == "done"
    assert (done["message"], done["question"], done["spec"]) == ("What mood?", QUESTION, None)
    assert done["draft"]["theme"] == "abandoned library"


def test_interview_done_carries_the_spec(fake_llm, make_spec):
    spec = make_spec()
    fake_llm.reply("Ready.", submit={"draft": spec.model_dump(), "question": None})
    *_, done = interview_events({"messages": [IDEA], "draft": {"theme": "dungeon"}})
    assert MapSpec.model_validate(done["spec"]) == spec


def test_interview_reports_a_missing_key_as_an_error_event(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    (error,) = interview_events({"messages": [IDEA]})
    assert error["type"] == "error"
    assert "ANTHROPIC_API_KEY is not set" in error["message"]


def test_interview_reports_a_failure_mid_reply_after_the_text(fake_llm):
    fake_llm.fail(httpx2.ReadTimeout("timed out"), midway=True)
    text, error = interview_events({"messages": [IDEA]})
    assert text == {"type": "text", "text": "Hel"}
    assert error == {
        "type": "error",
        "message": "Couldn't get the next question from the LLM. Try again.",
    }


@pytest.mark.parametrize(
    "messages",
    [
        [],
        [{"role": "assistant", "content": "Hi!"}, IDEA],
        [IDEA, IDEA],
        [IDEA, {"role": "assistant", "content": "What mood?"}],
        [{"role": "user", "content": "   "}],
        [{"role": "user", "content": "x" * (MAX_MESSAGE + 1)}],
        [IDEA, {"role": "assistant", "content": "?"}] * (MAX_MESSAGES // 2 + 1) + [IDEA],
    ],
)
def test_interview_rejects_bad_history(fake_llm, messages):
    res = client.post("/api/interview", json={"messages": messages})
    assert res.status_code == 422
    assert fake_llm.requests == []


def test_interview_accepts_history_at_the_cap(fake_llm):
    fake_llm.reply("What mood?", submit={"draft": SpecDraft().model_dump(), "question": QUESTION})
    messages = [IDEA, {"role": "assistant", "content": "?"}] * (MAX_MESSAGES // 2) + [IDEA]
    assert len(messages) == MAX_MESSAGES
    *_, done = interview_events({"messages": messages})
    assert done["type"] == "done"


def test_interview_reports_an_unexpected_failure_as_an_error_event(monkeypatch, caplog):
    async def broken(messages, draft):
        yield TextDelta("Hel")
        raise RuntimeError("bug")

    monkeypatch.setattr(api, "interview", broken)
    text, error = interview_events({"messages": [IDEA]})
    assert text == {"type": "text", "text": "Hel"}
    assert error == {"type": "error", "message": "Something went wrong. Try again."}
    assert "Interview turn failed" in caplog.text


def test_interview_accepts_a_draft_that_does_not_fit(fake_llm, make_spec):
    # A stale draft from the client mustn't block the session: Claude asks how to fix it.
    crowded = {
        **make_spec(width=4, height=5).model_dump(),
        "objects": [{"kind": "chest", "count": 7}],
    }
    fake_llm.reply("Which should go?", submit={"draft": crowded, "question": QUESTION})
    *_, done = interview_events({"messages": [IDEA], "draft": crowded})
    assert done["type"] == "done"
    assert done["spec"] is None


@pytest.mark.parametrize("draft", [{"width": 200}, {"theme": ""}, {"rules": [{"type": "nope"}]}])
def test_interview_rejects_an_invalid_draft_field(fake_llm, draft):
    res = client.post("/api/interview", json={"messages": [IDEA], "draft": draft})
    assert res.status_code == 422
    assert fake_llm.requests == []


FORGE = {
    "name": "forge",
    "about": "a smithy",
    "size": [5, 4],
    "mark": "anvil",
    "pieces": [{"kinds": ["barrel"], "place": "corners"}],
}


def test_recipes_suggests_zones_for_the_scene(fake_llm, make_spec):
    fake_llm.reply(json.dumps({"recipes": [FORGE]}))
    spec = make_spec(kit="dungeon").model_dump(mode="json")
    res = client.post("/api/recipes", json={"spec": spec})
    assert res.status_code == 200
    assert [Recipe.model_validate(r) for r in res.json()] == [Recipe.model_validate(FORGE)]


def test_recipes_are_none_when_the_llm_fails(fake_llm, make_spec):
    spec = make_spec(kit="dungeon").model_dump(mode="json")
    for _ in range(2):
        fake_llm.reply(json.dumps({"recipes": [{**FORGE, "mark": "archery_target"}]}))
    assert client.post("/api/recipes", json={"spec": spec}).json() == []


def test_recipes_are_none_without_a_key(monkeypatch, make_spec):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    spec = make_spec(kit="dungeon").model_dump(mode="json")
    assert client.post("/api/recipes", json={"spec": spec}).json() == []


def test_draw_lists_the_spec_s_suggested_zones_above_the_kit_s(make_spec):
    game_map = client.post(
        "/api/generate",
        json={"spec": make_spec(kit="dungeon").model_dump(mode="json"), "seed": 1},
    ).json()["map"]
    res = client.post("/api/draw", json={"kit": "dungeon", "map": game_map, "recipes": [FORGE]})
    assert res.status_code == 200
    zones = [p for p in res.json()["placeables"] if p["layer"] == "zone"]
    assert [z["kind"] for z in zones if z["suggested"]] == ["forge"] == [zones[0]["kind"]]
    forge = GameMap.model_validate(zones[0]["layout"])
    assert (forge.width, forge.height, forge.zones[0].kind) == (5, 4, "forge")
    assert {p.kind for p in forge.props} == {"anvil", "barrel"}
    # Another kit's prop is no recipe of this one.
    foreign = {**FORGE, "mark": "archery_target"}
    res = client.post("/api/draw", json={"kit": "dungeon", "map": game_map, "recipes": [foreign]})
    assert res.status_code == 422
