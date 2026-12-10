from typing import get_args

import anthropic
import pytest
from pydantic import ValidationError

from app.spec import (
    LayoutSpec,
    MapSpec,
    MaxDensityRule,
    MinDistanceRule,
    ObjectKind,
    SpecDraft,
    SpecField,
)

FULL_SPEC = {
    "theme": "abandoned library",
    "mood": "creepy",
    "kit": "dungeon",
    "width": 20,
    "height": 14,
    "shape": "rect",
    "boundary": "wall",
    "decor": "none",
    "doors": 2,
    "objects": [
        {"kind": "player_spawn", "count": 1},
        {"kind": "enemy", "count": 2},
        {"kind": "chest", "count": 6},
    ],
    "zones": [],
    "rules": [
        {"type": "max_density", "max": 0.2},
        {"type": "min_distance", "a": "enemy", "b": "player_spawn", "tiles": 5},
    ],
}


def test_valid_spec_roundtrips_json():
    spec = MapSpec.model_validate(FULL_SPEC)
    assert MapSpec.model_validate_json(spec.model_dump_json()) == spec


def test_rules_parse_by_type():
    spec = MapSpec.model_validate(FULL_SPEC)
    assert spec.rules == [
        MaxDensityRule(type="max_density", max=0.2),
        MinDistanceRule(
            type="min_distance", a=ObjectKind.ENEMY, b=ObjectKind.PLAYER_SPAWN, tiles=5
        ),
    ]


def test_optional_fields_default_to_empty(make_spec):
    spec = make_spec()
    assert (spec.doors, spec.objects, spec.rules) == (1, [], [])


@pytest.mark.parametrize("field", ["theme", "mood", "kit", "width", "height"])
def test_requires_core_fields(field):
    data = {k: v for k, v in FULL_SPEC.items() if k != field}
    with pytest.raises(ValidationError):
        MapSpec.model_validate(data)


def test_rejects_unknown_rule_type():
    with pytest.raises(ValidationError):
        MapSpec.model_validate({**FULL_SPEC, "rules": [{"type": "no_such_rule"}]})


@pytest.mark.parametrize("rule", [{"max": 0.2}, {"type": "max-density", "max": 0.2}])
def test_rejects_missing_or_misspelled_rule_type(rule):
    with pytest.raises(ValidationError):
        MapSpec.model_validate({**FULL_SPEC, "rules": [rule]})


@pytest.mark.parametrize(
    ("rule", "tag"), [("MaxDensityRule", "max_density"), ("MinDistanceRule", "min_distance")]
)
def test_schema_sent_to_claude_requires_rule_type(rule, tag):
    schema = anthropic.transform_schema(MapSpec)["$defs"][rule]
    assert "type" in schema["required"]
    assert schema["properties"]["type"]["enum"] == [tag]


def test_rejects_unknown_kit():
    with pytest.raises(ValidationError):
        MapSpec.model_validate({**FULL_SPEC, "kit": "no_such_kit"})


def test_rejects_unknown_object_kind():
    with pytest.raises(ValidationError):
        MapSpec.model_validate({**FULL_SPEC, "objects": [{"kind": "dragon", "count": 1}]})


def test_rejects_duplicate_object_kinds():
    objects = [{"kind": "chest", "count": 1}, {"kind": "chest", "count": 2}]
    with pytest.raises(ValidationError, match="once in objects: chest"):
        MapSpec.model_validate({**FULL_SPEC, "objects": objects, "rules": []})


@pytest.mark.parametrize(("width", "height", "room"), [(4, 5, 2), (5, 5, 4), (8, 6, 6), (5, 7, 4)])
def test_doors_must_fit_on_the_walls(make_spec, width, height, room):
    make_spec(width=width, height=height, doors=room)
    with pytest.raises(ValidationError, match="doors do not fit"):
        make_spec(width=width, height=height, doors=room + 1)


def test_rejects_a_room_with_no_space_for_a_door(make_spec):
    with pytest.raises(ValidationError, match="1 doors do not fit"):
        make_spec(width=4, height=4)


def test_rejects_too_many_objects_for_room(make_spec):
    # A 4x5 room has 2x3 = 6 interior tiles.
    make_spec(width=4, height=5, objects=[{"kind": "chest", "count": 6}])
    with pytest.raises(ValidationError, match="do not fit"):
        make_spec(width=4, height=5, objects=[{"kind": "chest", "count": 7}])


def test_rejects_min_distance_with_missing_kind():
    rules = [{"type": "min_distance", "a": "enemy", "b": "key", "tiles": 3}]
    with pytest.raises(ValidationError, match="not in objects: key"):
        MapSpec.model_validate({**FULL_SPEC, "rules": rules})


def test_rejects_objects_not_in_kit(make_spec):
    for kind in ("enemy", "npc"):
        with pytest.raises(
            ValidationError, match=f"factory kit does not have these objects: {kind}"
        ):
            make_spec(kit="factory", objects=[{"kind": kind, "count": 1}])


def test_rejects_density_below_required_objects(make_spec):
    # 6x6 room: 16 interior tiles, so 4 objects need max >= 0.25.
    objects = [{"kind": "chest", "count": 4}]
    make_spec(width=6, height=6, objects=objects, rules=[{"type": "max_density", "max": 0.25}])
    with pytest.raises(ValidationError, match="max_density"):
        make_spec(width=6, height=6, objects=objects, rules=[{"type": "max_density", "max": 0.2}])


def test_density_boundary_is_not_rejected_by_rounding(make_spec):
    # 0.29 * 100 is 28.999999999999996 in floating point; 29 / 100 <= 0.29 must still pass.
    objects = [{"kind": "chest", "count": 29}]
    make_spec(width=12, height=12, objects=objects, rules=[{"type": "max_density", "max": 0.29}])


def test_rejects_same_kind_min_distance_with_one_object(make_spec):
    rule = {"type": "min_distance", "a": "enemy", "b": "enemy", "tiles": 3}
    make_spec(objects=[{"kind": "enemy", "count": 2}], rules=[rule])
    with pytest.raises(ValidationError, match="at least 2"):
        make_spec(objects=[{"kind": "enemy", "count": 1}], rules=[rule])


def test_rejects_min_distance_beyond_room(make_spec):
    # 6x6 room: interior corners are (1, 1) and (4, 4), 6 tiles apart.
    objects = [{"kind": "enemy", "count": 2}]
    rule = {"type": "min_distance", "a": "enemy", "b": "enemy"}
    make_spec(width=6, height=6, objects=objects, rules=[{**rule, "tiles": 6}])
    with pytest.raises(ValidationError, match="exceeds"):
        make_spec(width=6, height=6, objects=objects, rules=[{**rule, "tiles": 7}])


@pytest.mark.parametrize(
    "rules",
    [
        [{"type": "max_density", "max": 0.5}, {"type": "max_density", "max": 0.4}],
        [
            {"type": "min_distance", "a": "enemy", "b": "chest", "tiles": 2},
            {"type": "min_distance", "a": "chest", "b": "enemy", "tiles": 3},
        ],
    ],
)
def test_rejects_repeated_rules(make_spec, rules):
    objects = [{"kind": "enemy", "count": 1}, {"kind": "chest", "count": 1}]
    with pytest.raises(ValidationError, match="may not repeat"):
        make_spec(objects=objects, rules=rules)


def test_draft_and_spec_fields_match():
    # A spec's recipes come after the interview, from the LLM's suggestions.
    assert list(SpecDraft.model_fields) == list(get_args(SpecField))
    assert list(MapSpec.model_fields) == [*get_args(SpecField), "recipes"]


def test_empty_draft_is_missing_every_field():
    draft = SpecDraft()
    assert draft.missing() == list(get_args(SpecField))
    assert draft.to_spec() is None


@pytest.mark.parametrize(
    "field",
    [
        {"width": 200},
        {"theme": ""},
        {"kit": "no_such_kit"},
        {"doors": 0},
        {"rules": [{"type": "nope"}]},
    ],
)
def test_draft_checks_each_field(field):
    with pytest.raises(ValidationError):
        SpecDraft.model_validate(field)


def test_partial_draft_is_not_a_spec():
    draft = SpecDraft.model_validate({k: v for k, v in FULL_SPEC.items() if k != "rules"})
    assert draft.missing() == ["rules"]
    assert draft.to_spec() is None


def test_complete_draft_becomes_spec():
    assert SpecDraft.model_validate(FULL_SPEC).to_spec() == MapSpec.model_validate(FULL_SPEC)


def test_complete_draft_checks_consistency():
    # Each field is valid alone, but 9 objects don't fit in a 4x5 room's 6 interior tiles.
    draft = SpecDraft.model_validate({**FULL_SPEC, "width": 4, "height": 5, "rules": []})
    with pytest.raises(ValidationError, match="do not fit"):
        draft.to_spec()


def test_object_and_rule_lists_are_capped(make_spec):
    # Bounds the draft that goes into the interview's prompt, which isn't checked for repeats.
    kinds = len(ObjectKind)
    objects = [{"kind": "chest", "count": 1}] * (kinds + 1)
    rules = [{"type": "max_density", "max": 0.5}] * (2 + kinds * (kinds + 1) // 2)
    for data in ({"objects": objects}, {"rules": rules}):
        with pytest.raises(ValidationError, match="at most"):
            SpecDraft.model_validate(data)
        with pytest.raises(ValidationError, match="at most"):
            make_spec(**data)


def test_zone_kinds_appear_once(make_spec):
    zones = [{"kind": "house", "count": 1}, {"kind": "house", "count": 2}]
    with pytest.raises(ValidationError, match="each zone kind"):
        make_spec(zones=zones)


def test_zone_must_fit_inside_its_margin(make_spec):
    # A farm plot is 6x4 by default.
    for width, height in [(11, 10), (12, 9), (10, 8)]:
        with pytest.raises(ValidationError, match="does not fit"):
            make_spec(width=width, height=height, zones=[{"kind": "farm_plot", "count": 1}])
    make_spec(width=12, height=10, zones=[{"kind": "farm_plot", "count": 1}])


def test_zones_and_objects_share_the_interior(make_spec):
    zones = [{"kind": "plaza", "count": 8, "width": 4, "height": 4}]
    with pytest.raises(ValidationError, match="zone tiles do not fit"):
        make_spec(width=12, height=12, zones=zones)


def test_zone_size_defaults_by_kind(make_spec):
    spec = make_spec(zones=[{"kind": "house", "count": 1}, {"kind": "pen", "count": 1, "width": 3}])
    assert [z.size(spec.kit) for z in spec.zones] == [(5, 4), (3, 4)]


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"objects": [{"kind": "enemy", "count": 1}, {"kind": "enemy", "count": 2}]}, "objects"),
        ({"width": 6, "height": 6, "doors": 8}, "doors"),
        (
            {"objects": [{"kind": "chest", "count": 20}], "width": 6, "height": 6, "doors": 1},
            "objects",
        ),
        ({"zones": [{"kind": "house", "count": 1}], "width": 8, "height": 8}, "zones"),
        ({"rules": [{"type": "max_density", "max": 0.2}] * 2}, "rules"),
        ({"rules": [{"type": "max_density", "max": 0.01}]}, "rules"),
        ({"rules": [{"type": "min_distance", "a": "key", "b": "enemy", "tiles": 2}]}, "rules"),
        ({"rules": [{"type": "min_distance", "a": "enemy", "b": "enemy", "tiles": 99}]}, "rules"),
    ],
)
def test_a_conflict_names_the_field_to_change(change, field):
    with pytest.raises(ValidationError) as e:
        MapSpec.model_validate(FULL_SPEC | change)
    [error] = e.value.errors()
    assert error["type"] == "spec_conflict"
    assert error["ctx"] == {"field": field}


FORGE = {
    "name": "forge",
    "about": "a smithy",
    "size": [5, 4],
    "mark": "anvil",
    "pieces": [
        {"kinds": ["barrel"], "place": "corners"},
        {"kinds": ["sword", "spear"], "place": "scatter", "count": [1, 2]},
    ],
}


def test_a_spec_keeps_recipes_of_its_kit_s_props(make_spec):
    (recipe,) = make_spec(recipes=[FORGE]).recipes
    assert (recipe.name, recipe.kinds()) == ("forge", ["anvil", "barrel", "sword", "spear"])


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"mark": "archery_target"}, "the dungeon kit has none of: archery_target"),
        ({"pieces": [{"kinds": ["well", "conveyor"], "place": "top_row"}]}, "none of: conveyor"),
        ({"pieces": [{"kinds": ["barrel"], "place": "around"}]}, "place"),
        ({"pieces": [{"kinds": ["barrel"], "place": "scatter"}]}, "scattered pieces need a count"),
        ({"pieces": [{"kinds": [], "place": "corners"}]}, "at least 1 item"),
        ({"pieces": [{"kinds": ["barrel"] * 9, "place": "corners"}]}, "at most 8 items"),
        ({"name": "shrine"}, "shrine is a kit's zone kind"),
        ({"name": "Forge Room"}, "should match pattern"),
        ({"size": [1, 4]}, "greater than or equal to 2"),
        ({"size": [5, 11]}, "less than or equal to 10"),
        ({"mark": None}, "mark"),
    ],
)
def test_rejects_a_recipe_the_kit_cannot_lay_out(make_spec, change, error):
    with pytest.raises(ValidationError, match=error):
        make_spec(recipes=[{**FORGE, **change}])


def test_rejects_recipes_that_share_a_name(make_spec):
    with pytest.raises(ValidationError, match="a name of its own"):
        make_spec(recipes=[FORGE, {**FORGE, "about": "another"}])


def test_only_a_zone_s_own_layout_asks_for_a_recipe(make_spec):
    zones = [{"kind": "forge", "count": 1}]
    with pytest.raises(ValidationError, match="zones"):
        make_spec(recipes=[FORGE], zones=zones)
    spec = LayoutSpec(**{**make_spec(recipes=[FORGE]).model_dump(), "zones": zones})
    assert spec.zones[0].size(spec.kit, spec.recipes) == (5, 4)
    with pytest.raises(ValidationError, match="no kit or recipe has these zones: forge"):
        LayoutSpec(**{**make_spec().model_dump(), "zones": zones})
