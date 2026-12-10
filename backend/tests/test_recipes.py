import asyncio
import json

from app.recipes import suggest
from app.spec import Recipe

FORGE = {
    "name": "forge",
    "about": "a smithy",
    "size": [5, 4],
    "mark": "anvil",
    "pieces": [{"kinds": ["barrel"], "place": "corners"}],
}


def test_suggests_recipes_for_the_scene_from_its_kit(fake_llm, make_spec):
    vault = {**FORGE, "name": "vault_room", "mark": "open_chest", "pieces": []}
    fake_llm.reply(json.dumps({"recipes": [FORGE, vault, {**FORGE, "about": "again"}]}))
    recipes = asyncio.run(suggest(make_spec(theme="smithy", mood="hot")))
    # Each name once, the first to have it.
    assert recipes == [Recipe.model_validate(FORGE), Recipe.model_validate(vault)]
    (request,) = fake_llm.requests
    scene = request["messages"][0]["content"]
    assert "smithy, hot" in scene and "anvil (1x1)" in scene and '"shrine"' in scene
    # The schema offers only the kit's props, so another kit's can't be picked.
    schema = json.dumps(request["output_config"]["format"]["schema"])
    assert "anvil" in schema and "archery_target" not in schema


def test_retries_a_recipe_of_another_kit_s_props(fake_llm, make_spec):
    fake_llm.reply(json.dumps({"recipes": [{**FORGE, "mark": "archery_target"}]}))
    fake_llm.reply(json.dumps({"recipes": [FORGE]}))
    assert asyncio.run(suggest(make_spec())) == [Recipe.model_validate(FORGE)]
    assert "archery_target" in fake_llm.requests[1]["messages"][-1]["content"]


def test_skips_invalid_recipes_instead_of_dropping_the_whole_batch(fake_llm, make_spec):
    colliding = {**FORGE, "name": "farm_plot"}  # Reserved in another kit (farm).
    bad_scatter = {
        **FORGE,
        "name": "messy_corner",
        "pieces": [{"kinds": ["barrel"], "place": "scatter"}],
    }
    fake_llm.reply(json.dumps({"recipes": [colliding, FORGE, bad_scatter]}))
    assert asyncio.run(suggest(make_spec())) == [Recipe.model_validate(FORGE)]
    assert len(fake_llm.requests) == 1
    assert "farm_plot" in fake_llm.requests[0]["messages"][0]["content"]
