"""Test suite for the meal planner agent."""

import pytest
import json
import shutil
import sqlite3
import tempfile
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from mealplanner.agent import SessionMemory, get_session_memory, reset_session_memory
from mealplanner.database import RecipeDatabase
from mealplanner.paths import data_directory
from mealplanner.tools import (
    get_family_preferences,
    check_constraints,
    build_grocery_list,
    _parse_ingredient_string,
)


# ==================== Session Memory Tests ====================

def test_session_memory_creation():
    """Test that session memory can be created and accessed."""
    session = SessionMemory()
    assert session.get_plan() == {}
    assert not session.has_plan()
    assert session.get_interaction_count() == 0
    assert session.get_history() == []


def test_session_memory_plan_operations():
    """Test setting and retrieving plans from session memory."""
    session = SessionMemory()
    plan = {"days": [{"day_of_week": "Monday", "dinner": {"name": "Pasta"}}]}
    
    session.set_plan(plan)
    assert session.has_plan()
    assert session.get_plan() == plan
    
    # Test plan summary
    summary = session.get_plan_summary()
    assert "Monday" in summary
    assert "Pasta" in summary


def test_session_memory_conversation_history():
    """Test storing and retrieving conversation history."""
    session = SessionMemory()
    
    session.add_to_history("user", "Create a meal plan")
    session.add_to_history("assistant", "Here's your meal plan")
    
    history = session.get_history()
    assert len(history) == 2
    assert history[0]["role"] == "user"
    assert history[0]["content"] == "Create a meal plan"
    assert history[1]["role"] == "assistant"


def test_session_memory_interactions():
    """Test tracking interaction count."""
    session = SessionMemory()
    assert session.get_interaction_count() == 0
    
    session.increment_interaction()
    assert session.get_interaction_count() == 1
    
    session.increment_interaction()
    assert session.get_interaction_count() == 2


def test_session_memory_reset():
    """Test resetting session memory."""
    session = SessionMemory()
    session.set_plan({"days": []})
    session.add_to_history("user", "test")
    session.increment_interaction()
    
    assert session.has_plan()
    assert len(session.get_history()) == 1
    assert session.get_interaction_count() == 1
    
    session.reset()
    
    assert not session.has_plan()
    assert len(session.get_history()) == 0
    assert session.get_interaction_count() == 0


def test_global_session_memory():
    """Test accessing global session memory."""
    reset_session_memory()
    
    session = get_session_memory()
    plan = {"days": [{"day_of_week": "Tuesday", "dinner": {"name": "Tacos"}}]}
    session.set_plan(plan)
    
    # Accessing again should return the same plan
    session2 = get_session_memory()
    assert session2.has_plan()
    assert session2.get_plan() == plan


def test_meal_plan_turn_keeps_thinking_only_during_tool_round_trip(monkeypatch):
    from mealplanner.agents import meal_plan_agent

    meal_plan_agent.reset_meal_plan_session()
    session = meal_plan_agent.get_meal_plan_session()
    thinking = SimpleNamespace(type="thinking", thinking="private", signature="signed")
    tool = SimpleNamespace(type="tool_use", id="tool-1", name="save_meal_plan",
                           input={"plan": {"recipes": [{"recipe_name": "Soup"}]}})
    calls = []

    def create(**kwargs):
        messages = deepcopy(kwargs["messages"])
        calls.append(messages)
        if len(calls) == 1:
            return SimpleNamespace(stop_reason="tool_use", content=[thinking, tool])
        if len(calls) == 2:
            assert messages[-2]["content"][0].signature == "signed"
            assert messages[-1]["content"][0]["tool_use_id"] == "tool-1"
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Soup plan")])
        for message in messages:
            if isinstance(message["content"], list):
                assert all(getattr(block, "type", None) != "thinking" for block in message["content"])
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Updated")])

    monkeypatch.setattr(meal_plan_agent, "client", SimpleNamespace(messages=SimpleNamespace(create=create)))
    assert meal_plan_agent.run_meal_plan_agent("Make a plan") == "Soup plan"
    assert session.has_plan()
    assert meal_plan_agent.run_meal_plan_agent("Change it") == "Updated"
    assert calls[2][1]["content"][0].type == "tool_use"
    meal_plan_agent.reset_meal_plan_session()


@pytest.mark.parametrize("failure", ["api", "api_after_tool", "tool", "stop"])
def test_meal_plan_failed_turn_does_not_poison_history(monkeypatch, failure):
    import httpx
    from anthropic import BadRequestError
    from mealplanner.agents import meal_plan_agent

    meal_plan_agent.reset_meal_plan_session()
    session = meal_plan_agent.get_meal_plan_session()
    session.set_plan({"recipes": [{"recipe_name": "Saved draft"}]})
    session.add_to_history("user", "Earlier")
    session.add_to_history("assistant", "Earlier response")
    previous_history = deepcopy(session.get_history())
    tool = SimpleNamespace(type="tool_use", id="tool-1", name="test", input={})

    def create(**kwargs):
        if failure == "api" or (failure == "api_after_tool" and len(kwargs["messages"]) > 3):
            response = httpx.Response(400, request=httpx.Request("POST", "https://example.test"))
            raise BadRequestError("Invalid thinking signature", response=response, body=None)
        if failure == "stop":
            return SimpleNamespace(stop_reason="max_tokens", content=[])
        return SimpleNamespace(stop_reason="tool_use", content=[tool])

    def fail_tool(*args):
        if failure == "tool":
            raise ValueError("Tool failed")
        return '{"success": true}'

    monkeypatch.setattr(meal_plan_agent, "client", SimpleNamespace(messages=SimpleNamespace(create=create)))
    monkeypatch.setattr(meal_plan_agent, "process_meal_plan_tool_call", fail_tool)
    with pytest.raises((BadRequestError, RuntimeError, ValueError)):
        meal_plan_agent.run_meal_plan_agent("New request")
    assert session.get_history() == previous_history
    assert session.get_plan() == {"recipes": [{"recipe_name": "Saved draft"}]}
    def recover(**kwargs):
        assert kwargs["messages"] == previous_history + [{"role": "user", "content": "Try again"}]
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Recovered")])

    monkeypatch.setattr(meal_plan_agent, "client", SimpleNamespace(messages=SimpleNamespace(create=recover)))
    assert meal_plan_agent.run_meal_plan_agent("Try again") == "Recovered"
    meal_plan_agent.reset_meal_plan_session()


def test_cli_continues_after_anthropic_error(monkeypatch, capsys):
    import httpx
    from anthropic import BadRequestError
    from mealplanner import agent

    response = httpx.Response(400, request=httpx.Request("POST", "https://example.test"))
    error = BadRequestError("Invalid thinking signature", response=response, body=None)
    answers = iter([error, "Recovered"])
    inputs = iter(["plan", "retry", "exit"])

    def run(message):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr("builtins.input", lambda prompt: next(inputs))
    monkeypatch.setattr(agent, "run_agent", run)
    agent.main()
    captured = capsys.readouterr()
    assert "Invalid thinking signature" in captured.err
    assert "may have completed" in captured.err
    assert "Agent: Recovered" in captured.out
    assert "Goodbye!" in captured.out


def test_current_plan_persists_across_sessions_and_overwrites(tmp_path, monkeypatch):
    from mealplanner.agents import meal_plan_agent

    db_path = tmp_path / "recipes.db"
    monkeypatch.setattr(meal_plan_agent, "recipe_db", RecipeDatabase(str(db_path)))
    meal_plan_agent.reset_meal_plan_session()
    call = meal_plan_agent.process_meal_plan_tool_call
    plan = {
        "start_date": "2026-12-07",
        "recipes": [
            {"recipe_name": "Soup", "ingredients": [{"name": "onion", "quantity": 1, "unit": ""}]},
            {"recipe_name": "Stew", "ingredients": [{"name": "onion", "quantity": 2, "unit": ""}]},
        ],
        "grocery_list": {"items": [{"name": "stale"}]},
    }
    revised = {"start_date": "2026-12-07", "recipes": [
        {"recipe_name": "Pasta", "ingredients": [{"name": "pasta", "quantity": 1, "unit": "lbs"}]}
    ]}

    assert json.loads(call("get_current_meal_plan", {}))["plan"] is None
    result = json.loads(call("set_current_meal_plan", {"plan": plan}))
    assert result["success"]
    grocery_list = result["grocery_list"]
    assert grocery_list["total_items"] == 1
    assert grocery_list["items"][0]["name"] == "onion"
    assert grocery_list["items"][0]["quantity"] == 3
    assert plan["grocery_list"]["items"][0]["name"] == "stale"
    saved = {k: v for k, v in plan.items() if k != "grocery_list"}
    call("save_meal_plan", {"plan": revised})
    assert json.loads(call("get_current_meal_plan", {}))["plan"] == saved

    meal_plan_agent.reset_meal_plan_session()
    monkeypatch.setattr(meal_plan_agent, "recipe_db", RecipeDatabase(str(db_path)))
    assert json.loads(call("get_current_meal_plan", {}))["plan"] == saved
    assert json.loads(call("get_meal_plan", {}))["success"] is False
    replacement = json.loads(call("set_current_meal_plan", {"plan": revised}))
    assert replacement["success"]
    assert replacement["grocery_list"]["items"][0]["name"] == "pasta"
    assert json.loads(call("get_current_meal_plan", {}))["plan"] == revised
    assert [i["name"] for i in json.loads(call("get_grocery_list", {}))["items"]] == ["pasta"]
    meal_plan_agent.reset_meal_plan_session()


@pytest.mark.parametrize("plan", [None, {}, [], "invalid"])
def test_current_plan_rejects_invalid_input_without_overwriting(tmp_path, monkeypatch, plan):
    from mealplanner.agents import meal_plan_agent

    db = RecipeDatabase(str(tmp_path / "recipes.db"))
    monkeypatch.setattr(meal_plan_agent, "recipe_db", db)
    original = {"recipes": [{"recipe_name": "Soup"}]}
    saved = db.set_current_meal_plan(original)
    assert saved["success"]

    result = json.loads(meal_plan_agent.process_meal_plan_tool_call(
        "set_current_meal_plan", {"plan": plan}
    ))

    assert result["success"] is False
    assert db.get_current_meal_plan()["plan"] == original


def test_current_plan_missing_ingredients_is_saved_with_warning(tmp_path):
    db = RecipeDatabase(str(tmp_path / "recipes.db"))
    plan = {"recipes": [{"recipe_name": "Soup"}]}

    result = db.set_current_meal_plan(plan)

    assert result["success"]
    assert result["grocery_list"]["items"] == []
    assert "Soup" in result["grocery_list"]["warnings"][0]
    assert db.get_grocery_list()["warnings"] == result["grocery_list"]["warnings"]


def test_grocery_list_warns_for_partial_ingredients_and_avoids_double_counting():
    meal = {"name": "Soup", "ingredients": [{"name": "onion", "quantity": 2, "unit": ""}]}
    plan = {
        "recipes": [meal, {"recipe_name": "Salad"}],
        "days": [{"dinner": meal}],
    }

    result = build_grocery_list(plan)
    assert result["total_items"] == 1
    assert result["items"][0]["quantity"] == 2
    assert "Salad" in result["warnings"][0]


def test_current_plan_generation_failure_preserves_previous_plan(tmp_path, monkeypatch):
    import mealplanner.database as database

    db = RecipeDatabase(str(tmp_path / "recipes.db"))
    assert db.set_current_meal_plan({"recipes": [{"recipe_name": "Soup"}]})["success"]
    original = db.get_current_meal_plan()["plan"]

    def fail_generation(plan, classify=None):
        raise OSError("ingredient database unavailable")

    monkeypatch.setattr(database, "build_grocery_list", fail_generation)
    result = db.set_current_meal_plan({"recipes": [{"recipe_name": "Pasta"}]})
    assert not result["success"]
    assert "ingredient database unavailable" in result["message"]
    assert db.get_current_meal_plan()["plan"] == original


def test_current_plan_malformed_ingredients_preserve_previous_plan(tmp_path):
    db = RecipeDatabase(str(tmp_path / "recipes.db"))
    assert db.set_current_meal_plan({"recipes": [{"recipe_name": "Soup"}]})["success"]
    original = db.get_current_meal_plan()["plan"]

    result = db.set_current_meal_plan({"recipes": [{"ingredients": "not a list"}]})
    assert not result["success"]
    assert "ingredients must be a list" in result["message"]
    assert db.get_current_meal_plan()["plan"] == original


def test_manual_grocery_items_are_classified_and_survive_plan_replacement(tmp_path, monkeypatch):
    from mealplanner.agents import ingredient_classifier_agent as classifier

    shutil.copyfile(data_directory() / "grocery_items.json", tmp_path / "grocery_items.json")
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path))
    calls = []

    def fake(names, categories, client=None):
        calls.append(list(names))
        return {n: {"category": "Produce", "name": "banana" if "banana" in n else n} for n in names}

    monkeypatch.setattr(classifier, "classify_ingredients", fake)
    db = RecipeDatabase(str(tmp_path / "recipes.db"))
    assert db.add_grocery_item("Bananas", 2, "")["aisle"] == "Produce"
    assert db.add_grocery_item("banana", 1, "")["success"]
    assert calls == [["bananas"], ["banana"]]
    items = db.get_grocery_list()["items"]
    assert [(i["name"], i["quantity"], i["source"]) for i in items] == [("banana", 3, "manual")]

    plan = {"recipes": [{"ingredients": [{"name": "onion", "quantity": 1, "unit": ""}]}]}
    assert db.set_current_meal_plan(plan)["success"]
    manual_id = items[0]["id"]
    assert db.set_grocery_item_checked(manual_id, True)["success"]
    assert db.set_current_meal_plan(plan)["success"]
    result = db.get_grocery_list()
    assert {(i["name"], i["source"]) for i in result["items"]} == {("banana", "manual"), ("onion", "plan")}
    assert next(i for i in result["items"] if i["source"] == "manual")["checked"] is True
    assert db.get_current_meal_plan()["plan"] == plan
    assert db.remove_grocery_item(manual_id)["success"]
    assert [i["source"] for i in db.get_grocery_list()["items"]] == ["plan"]
    assert not db.remove_grocery_item(manual_id)["success"]
    assert not db.set_grocery_item_checked(manual_id, True)["success"]


def test_manual_grocery_item_validation_and_classifier_outage(tmp_path, monkeypatch):
    shutil.copyfile(data_directory() / "grocery_items.json", tmp_path / "grocery_items.json")
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path))
    db = RecipeDatabase(str(tmp_path / "recipes.db"))
    for bad in [("", 1, ""), ("milk", 0, ""), ("milk", True, ""), ("milk", float("nan"), ""), (5, 1, "")]:
        assert not db.add_grocery_item(*bad)["success"]
    result = db.add_grocery_item("paper towels", 1, "roll")
    assert result["success"] and result["aisle"] == "Other" and result["categorized"] is False
    assert db.get_grocery_list()["items"][0]["name"] == "paper towels"


def test_embedded_grocery_list_is_migrated_to_its_own_table(tmp_path):
    db_path = tmp_path / "recipes.db"
    RecipeDatabase(str(db_path))
    legacy = {"recipes": [], "grocery_list": {"items": [
        {"name": "onion", "quantity": 2, "unit": "", "aisle": "Produce"},
        {"name": "rice", "quantity": 1, "unit": "lb", "aisle": "Pasta, Rice & Dry Goods"},
    ], "warnings": ["careful"]}}
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE current_grocery_state (id INTEGER PRIMARY KEY, revision TEXT, checked_json TEXT)")
        conn.execute("INSERT INTO current_grocery_state VALUES (1, ?, ?)", ("r", "[1]"))
        conn.execute("INSERT INTO current_meal_plan (id, plan_json) VALUES (1, ?)", (json.dumps(legacy),))
    db = RecipeDatabase(str(db_path))
    assert db.get_current_meal_plan()["plan"] == {"recipes": []}
    result = db.get_grocery_list()
    assert [(i["name"], i["checked"]) for i in result["items"]] == [("onion", False), ("rice", True)] or \
        {(i["name"], i["checked"]) for i in result["items"]} == {("onion", False), ("rice", True)}
    assert result["warnings"] == ["careful"]
    assert len(RecipeDatabase(str(db_path)).get_grocery_list()["items"]) == 2


def test_current_plan_requests_route_to_meal_planner():
    from mealplanner.agents.router import detect_intent

    assert detect_intent("Save this as my current meal plan") == "meal_plan"
    assert detect_intent("Show my current plan") == "meal_plan"
    assert detect_intent("Show my favorite recipes") == "recipe_manager"
    assert detect_intent("Save recipe from my current meal plan") == "recipe_manager"


def test_current_plan_database_errors_are_reported(tmp_path):
    db = RecipeDatabase(str(tmp_path / "recipes.db"))
    db.db_path = tmp_path / "missing" / "recipes.db"
    assert db.get_current_meal_plan()["success"] is False
    assert db.set_current_meal_plan({"recipes": []})["success"] is False


# ==================== Recipe Database Tests ====================

@pytest.fixture
def temp_db():
    """Create a temporary database for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_recipes.db"
        db = RecipeDatabase(str(db_path))
        yield db
        # Ensure database connections are closed before cleanup
        import gc
        gc.collect()


def test_recipe_db_save_recipe(temp_db):
    """Test saving a recipe to the database."""
    ingredients = [
        {"quantity": 2, "unit": "cups", "name": "flour"},
        {"quantity": 1, "unit": "cup", "name": "sugar"}
    ]
    
    result = temp_db.save_recipe(
        name="Chocolate Cake",
        description="A delicious chocolate cake",
        prep_time_minutes=30,
        ingredients=ingredients,
        source="Meal planner agent"
    )
    
    assert result["success"] is True
    assert "saved successfully" in result["message"]
    assert "recipe_id" in result


def test_recipe_db_save_duplicate_recipe(temp_db):
    """Test that duplicate recipe names are rejected."""
    ingredients = [{"quantity": 1, "unit": "cup", "name": "milk"}]
    
    # Save first recipe
    temp_db.save_recipe(
        name="Pasta",
        description="Simple pasta",
        prep_time_minutes=15,
        ingredients=ingredients,
        source="Meal planner agent"
    )
    
    # Try to save duplicate
    result = temp_db.save_recipe(
        name="Pasta",
        description="Different pasta",
        prep_time_minutes=20,
        ingredients=ingredients,
        source="Meal planner agent"
    )
    
    assert result["success"] is False
    assert "already exists" in result["message"]


def test_recipe_db_get_saved_recipes(temp_db):
    """Test retrieving saved recipes."""
    # Save multiple recipes
    recipes_data = [
        ("Pasta", "Italian pasta dish", 20),
        ("Chicken Stir Fry", "Asian stir fry", 25),
        ("Salad", "Fresh green salad", 10),
    ]
    
    for name, desc, prep_time in recipes_data:
        temp_db.save_recipe(
            name=name,
            description=desc,
            prep_time_minutes=prep_time,
            ingredients=[{"quantity": 1, "unit": "cup", "name": "ingredient"}],
            source="Meal planner agent"
        )
    
    # Get all recipes
    result = temp_db.get_saved_recipes()
    assert result["success"] is True
    assert result["count"] == 3


def test_recipe_db_search_recipes(temp_db):
    """Test searching recipes by name."""
    recipes_data = [
        ("Chicken Pasta", "Pasta with chicken", 25),
        ("Chicken Stir Fry", "Asian chicken", 20),
        ("Beef Salad", "Salad with beef", 15),
    ]
    
    for name, desc, prep_time in recipes_data:
        temp_db.save_recipe(
            name=name,
            description=desc,
            prep_time_minutes=prep_time,
            ingredients=[{"quantity": 1, "unit": "cup", "name": "ingredient"}],
            source="Meal planner agent"
        )
    
    # Search for chicken recipes
    result = temp_db.get_saved_recipes(search_term="Chicken")
    assert result["success"] is True
    assert result["count"] == 2
    assert any("Chicken" in r["name"] for r in result["recipes"])


def test_recipe_db_filter_by_prep_time(temp_db):
    """Test filtering recipes by maximum prep time."""
    recipes_data = [
        ("Quick Salad", "Fast salad", 5),
        ("Pasta", "Medium pasta", 15),
        ("Roast Chicken", "Slow roasted", 60),
    ]
    
    for name, desc, prep_time in recipes_data:
        temp_db.save_recipe(
            name=name,
            description=desc,
            prep_time_minutes=prep_time,
            ingredients=[{"quantity": 1, "unit": "cup", "name": "ingredient"}],
            source="Meal planner agent"
        )
    
    # Get recipes under 20 minutes
    result = temp_db.get_saved_recipes(max_prep_time=20)
    assert result["success"] is True
    assert result["count"] == 2
    assert all(r["prep_time_minutes"] <= 20 for r in result["recipes"])


def test_recipe_db_rate_recipe(temp_db):
    """Test rating a recipe."""
    temp_db.save_recipe(
        name="Pasta",
        description="Simple pasta",
        prep_time_minutes=15,
        ingredients=[{"quantity": 1, "unit": "cup", "name": "milk"}],
        source="Meal planner agent"
    )
    
    # Rate the recipe
    result = temp_db.rate_recipe("Pasta", 5)
    assert result["success"] is True
    assert result["rating"] == 5
    
    # Verify rating was saved
    recipes = temp_db.get_saved_recipes()
    pasta = [r for r in recipes["recipes"] if r["name"] == "Pasta"][0]
    assert pasta["rating"] == 5


def test_recipe_db_rate_invalid_rating(temp_db):
    """Test that invalid ratings are rejected."""
    temp_db.save_recipe(
        name="Pasta",
        description="Simple pasta",
        prep_time_minutes=15,
        ingredients=[{"quantity": 1, "unit": "cup", "name": "milk"}],
        source="Meal planner agent"
    )
    
    result = temp_db.rate_recipe("Pasta", 10)
    assert result["success"] is False
    assert "between 0 and 5" in result["message"]


def test_recipe_db_rate_nonexistent_recipe(temp_db):
    """Test rating a recipe that doesn't exist."""
    result = temp_db.rate_recipe("Nonexistent", 5)
    assert result["success"] is False
    assert "not found" in result["message"]


def test_recipe_db_mark_served(temp_db):
    """Test marking a recipe as served."""
    temp_db.save_recipe(
        name="Pasta",
        description="Simple pasta",
        prep_time_minutes=15,
        ingredients=[{"quantity": 1, "unit": "cup", "name": "milk"}],
        source="Meal planner agent"
    )
    
    result = temp_db.mark_served("Pasta")
    assert result["success"] is True
    assert "marked as served" in result["message"]


def test_recipe_db_get_stats(temp_db):
    """Test getting recipe statistics."""
    # Save recipes with various ratings
    recipes_data = [
        ("Pasta", "Simple pasta", 20, 5),
        ("Chicken", "Roasted chicken", 40, 4),
        ("Salad", "Green salad", 10, 3),
    ]
    
    for name, desc, prep_time, rating in recipes_data:
        temp_db.save_recipe(
            name=name,
            description=desc,
            prep_time_minutes=prep_time,
            ingredients=[{"quantity": 1, "unit": "cup", "name": "ingredient"}],
            source="Meal planner agent"
        )
        temp_db.rate_recipe(name, rating)
    
    stats = temp_db.get_recipe_stats()
    assert stats["total_recipes"] == 3
    assert stats["average_rating"] == 4.0
    assert stats["average_prep_time"] == 23.3
    assert stats["recipes_ever_served"] == 0


def test_recipe_db_delete_recipe(temp_db):
    """Test deleting a recipe."""
    temp_db.save_recipe(
        name="Pasta",
        description="Simple pasta",
        prep_time_minutes=15,
        ingredients=[{"quantity": 1, "unit": "cup", "name": "milk"}],
        source="Meal planner agent"
    )
    
    # Delete the recipe
    result = temp_db.delete_recipe("Pasta")
    assert result["success"] is True
    
    # Verify it's gone
    recipes = temp_db.get_saved_recipes()
    assert recipes["count"] == 0


# ==================== Tools Tests ====================

def test_get_family_preferences():
    """Test retrieving family preferences."""
    prefs = get_family_preferences()
    assert "family_size" in prefs
    assert "allergies" in prefs
    assert "dislikes" in prefs
    assert prefs["family_size"] == 4


def test_check_constraints_valid():
    """Test constraint checking with a valid plan."""
    plan = {
        "days": [
            {
                "day_of_week": "Monday",
                "breakfast": {"name": "Oatmeal", "prep_time_minutes": 10},
                "lunch": {"name": "Chicken salad", "prep_time_minutes": 15},
                "dinner": {"name": "Pasta", "prep_time_minutes": 20}
            }
        ]
    }
    result = check_constraints(plan)
    assert "valid" in result
    assert "issues" in result


def test_check_constraints_with_dislike():
    """Test constraint checking detects disliked foods."""
    plan = {
        "days": [
            {
                "day_of_week": "Monday",
                "breakfast": {"name": "Greek salad with olives", "prep_time_minutes": 10},
                "lunch": {"name": "Chicken salad", "prep_time_minutes": 15},
                "dinner": {"name": "Pasta", "prep_time_minutes": 20}
            }
        ]
    }
    result = check_constraints(plan)
    # Should flag "olives" as disliked (it's in the default dislikes list)
    assert any("olives" in issue.lower() for issue in result.get("issues", []))


def test_parse_ingredient_string():
    """Test ingredient string parsing."""
    test_cases = [
        ("2 cups flour", {"quantity": 2.0, "unit": "cups", "name": "flour"}),
        ("1/2 teaspoon salt", {"quantity": 0.5, "unit": "teaspoon", "name": "salt"}),
        ("3 large eggs", {"quantity": 3.0, "unit": "", "name": "large eggs"}),
    ]
    for input_str, expected in test_cases:
        result = _parse_ingredient_string(input_str)
        assert result["quantity"] == expected["quantity"]
        assert result["unit"] == expected["unit"]
        assert result["name"] == expected["name"]


def test_build_grocery_list_empty():
    """Test grocery list with empty plan."""
    plan = {"days": []}
    result = build_grocery_list(plan)
    assert "items" in result
    assert "by_aisle" in result
    assert "total_items" in result
    assert result["total_items"] == 0
    assert "total_estimated_cost" not in result


def test_build_grocery_list_with_ingredients():
    """Test grocery list generation from a meal plan."""
    plan = {
        "days": [
            {
                "day_of_week": "Monday",
                "dinner": {
                    "name": "Pasta with Tomato Sauce",
                    "prep_time_minutes": 25,
                    "ingredients": [
                        {"quantity": 16, "unit": "oz", "name": "spaghetti"},
                        {"quantity": 2, "unit": "each", "name": "tomatoes"},
                        {"quantity": 2, "unit": "each", "name": "garlic"},
                    ]
                }
            }
        ]
    }
    result = build_grocery_list(plan)
    
    assert "items" in result
    assert "by_aisle" in result
    assert result["total_items"] == 3
    assert "total_estimated_cost" not in result
    assert all("estimated_cost" not in item for item in result["items"])
    
    # Verify items are grouped by aisle
    assert len(result["by_aisle"]) > 0
    
    # Check that pasta is included
    item_names = [item["name"].lower() for item in result["items"]]
    assert "spaghetti" in item_names


def test_grocery_list_uses_classifier_categories_in_catalog_order(tmp_path, monkeypatch):
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path))
    catalog = [
        {"name": "Chicken", "category": "Meat", "active": True},
        {"name": "Apples", "category": "Produce", "active": True},
        {"name": "Old item", "category": "Dairy", "active": False},
    ]
    (tmp_path / "grocery_items.json").write_text(json.dumps(catalog), encoding="utf-8")
    plan = {"recipes": [{"ingredients": [
        {"name": "Apple", "quantity": 2, "unit": ""},
        {"name": "Chicken Breast", "quantity": 1, "unit": "lb"},
        {"name": "Milk", "quantity": 1, "unit": "cup"},
        {"name": "Mystery", "quantity": 1, "unit": ""},
        {"name": "Apples", "quantity": 1, "unit": ""},
    ]}]}
    seen = {}

    def classify(names, categories):
        seen["names"], seen["categories"] = names, categories
        return {"apple": {"category": "Produce", "name": "apple"},
                "apples": {"category": "Produce", "name": "apple"},
                "chicken breast": {"category": "Meat", "name": "chicken"},
                "milk": {"category": "Dairy", "name": "milk"}}

    result = build_grocery_list(plan, classify)
    assert seen["names"] == ["apple", "chicken breast", "milk", "mystery", "apples"]
    assert seen["categories"] == ["Meat", "Produce", "Other"]
    assert [(i["name"], i["quantity"], i["aisle"]) for i in result["items"]] == [
        ("chicken", 1, "Meat"), ("apple", 3, "Produce"), ("Mystery", 1, "Other"), ("milk", 1, "Other")]
    assert "Milk" in result["warnings"][0] and "Apple" not in result["warnings"][0]

    def failing(names, categories):
        raise RuntimeError("offline")

    result = build_grocery_list(plan, failing)
    assert {i["aisle"] for i in result["items"]} == {"Other"}


def test_ingredient_categories_are_cached_in_sqlite(tmp_path, monkeypatch):
    from mealplanner.agents import ingredient_classifier_agent as classifier

    calls = []

    def fake(names, categories, client=None):
        calls.append(list(names))
        return {n: {"category": "Produce", "name": n + "!"} for n in names if n != "rock"} | {
            "rock": {"category": "Not a category", "name": "rock"}}

    monkeypatch.setattr(classifier, "classify_ingredients", fake)
    db = RecipeDatabase(str(tmp_path / "recipes.db"))
    cats = ["Produce", "Other"]
    assert db.classify_ingredients(["Apple", "apple ", "Rock"], cats) == {"apple": {"category": "Produce", "name": "apple!"}}
    assert db.classify_ingredients(["APPLE", "pear"], cats) == {
        "apple": {"category": "Produce", "name": "apple!"}, "pear": {"category": "Produce", "name": "pear!"}}
    assert calls == [["apple", "rock"], ["pear"]]
    # a reopened database reuses the cache, and a classifier outage keeps cached results
    monkeypatch.setattr(classifier, "classify_ingredients", lambda *a, **k: 1 / 0)
    assert RecipeDatabase(str(tmp_path / "recipes.db")).classify_ingredients(["pear", "kiwi"], cats) == {
        "pear": {"category": "Produce", "name": "pear!"}}


def test_classifier_agent_validates_model_output():
    from mealplanner.agents import ingredient_classifier_agent as classifier

    block = SimpleNamespace(type="tool_use", input={"items": [
        {"name": "apple", "category": "Produce", "normalized_name": " Apple "},
        {"name": "milk", "category": "Bogus", "normalized_name": "milk"},
        {"name": "injected", "category": "Produce"},
    ]})
    requests = []

    class Messages:
        def create(self, **kwargs):
            requests.append(kwargs)
            return SimpleNamespace(content=[block])

    client = SimpleNamespace(messages=Messages())
    result = classifier.classify_ingredients(["apple", "milk"], ["Produce", "Other"], client)
    assert result == {"apple": {"category": "Produce", "name": "apple"}}
    assert requests[0]["tool_choice"] == {"type": "tool", "name": "record_categories"}
    assert "tools" in requests[0] and "thinking" not in requests[0]

def test_grocery_catalog_missing_or_invalid_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path))
    with pytest.raises(FileNotFoundError):
        build_grocery_list({"recipes": []})
    (tmp_path / "grocery_items.json").write_text("[]", encoding="utf-8")
    db = RecipeDatabase(str(tmp_path / "recipes.db"))
    assert db.set_current_meal_plan({"recipes": []})["success"]
    previous = db.get_current_meal_plan()["plan"]
    (tmp_path / "grocery_items.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="catalog must be a list"):
        build_grocery_list({"recipes": []})
    assert not db.set_current_meal_plan({"recipes": [{"recipe_name": "Soup"}]})["success"]
    assert db.get_current_meal_plan()["plan"] == previous


def test_build_grocery_list_combines_duplicates():
    """Test that duplicate ingredients are combined."""
    plan = {
        "days": [
            {
                "day_of_week": "Monday",
                "lunch": {
                    "name": "Chicken Salad",
                    "prep_time_minutes": 15,
                    "ingredients": [
                        {"quantity": 1, "unit": "lbs", "name": "chicken"},
                    ]
                },
                "dinner": {
                    "name": "Chicken Stir Fry",
                    "prep_time_minutes": 20,
                    "ingredients": [
                        {"quantity": 2, "unit": "lbs", "name": "chicken"},
                    ]
                }
            }
        ]
    }
    result = build_grocery_list(plan)
    
    # Should have combined the 1 + 2 lbs of chicken into one entry
    chicken_items = [item for item in result["items"] if "chicken" in item["name"].lower()]
    
    # Either combined into one item with 3 lbs, or separate items (implementation dependent)
    total_chicken = sum(item["quantity"] for item in chicken_items)
    assert total_chicken == 3.0




# ==================== Recipe Database URL and Rating Query Tests ====================

def test_get_recipe_by_url_found():
    """Test retrieving a recipe by its URL."""
    import gc
    with tempfile.TemporaryDirectory() as tmpdir:
        db = RecipeDatabase(Path(tmpdir) / "test.db")
        
        # Save a recipe with a source URL
        url = "https://example.com/pasta-recipe"
        db.save_recipe(
            name="Pasta Carbonara",
            description="Classic Italian pasta",
            prep_time_minutes=20,
            ingredients=[{"quantity": 400, "unit": "g", "name": "pasta"}],
            source=url
        )
        
        # Check that we can find it by URL
        result = db.get_recipe_by_url(url)
        assert result["found"] is True
        assert result["recipe"]["name"] == "Pasta Carbonara"
        assert result["recipe"]["source"] == url
        
        db.close()
        del db
        gc.collect()


def test_get_recipe_by_url_not_found():
    """Test checking a URL that doesn't exist in the database."""
    import gc
    with tempfile.TemporaryDirectory() as tmpdir:
        db = RecipeDatabase(Path(tmpdir) / "test.db")
        
        result = db.get_recipe_by_url("https://example.com/nonexistent")
        assert result["found"] is False
        assert result["recipe"] is None
        assert "not found" in result["message"].lower()
        
        db.close()
        del db
        gc.collect()


def test_get_recipes_by_rating_and_date():
    """Test retrieving recipes by rating and days since served."""
    import gc
    with tempfile.TemporaryDirectory() as tmpdir:
        db = RecipeDatabase(Path(tmpdir) / "test.db")
        
        # Save several recipes with different ratings
        db.save_recipe("Recipe A", "High rated", 20, [], source="url_a")
        db.save_recipe("Recipe B", "Low rated", 25, [], source="url_b")
        db.save_recipe("Recipe C", "Medium rated", 30, [], source="url_c")
        
        # Rate them
        db.rate_recipe("Recipe A", 5)
        db.rate_recipe("Recipe B", 2)
        db.rate_recipe("Recipe C", 4)
        
        # Mark some as served
        db.mark_served("Recipe A")  # Served recently
        
        # Query for high-rated recipes not served in 30 days
        result = db.get_recipes_by_rating_and_date(min_rating=3, days_since_served=30)
        
        assert result["success"] is True
        # Should get Recipe C (not served) and possibly Recipe B if rating >= 3
        # Recipe A was just served so shouldn't be included
        recipe_names = [r["name"] for r in result["recipes"]]
        assert "Recipe C" in recipe_names
        assert "Recipe A" not in recipe_names  # Recently served
        # Recipe B has rating 2, so won't be included with min_rating=3
        assert "Recipe B" not in recipe_names
        
        db.close()
        del db
        gc.collect()


def test_get_recipes_by_rating_empty_database():
    """Test rating/date query on empty database."""
    import gc
    with tempfile.TemporaryDirectory() as tmpdir:
        db = RecipeDatabase(Path(tmpdir) / "test.db")
        
        result = db.get_recipes_by_rating_and_date(min_rating=3, days_since_served=30)
        
        assert result["success"] is True
        assert result["recipes"] == []
        assert result["count"] == 0
        
        db.close()
        del db
        gc.collect()


def test_get_recipes_by_rating_all_served_recently():
    """Test when all recipes were served recently."""
    import gc
    with tempfile.TemporaryDirectory() as tmpdir:
        db = RecipeDatabase(Path(tmpdir) / "test.db")
        
        # Save and rate recipes
        db.save_recipe("Fresh Recipe", "Just made", 20, [], source="url_1")
        db.rate_recipe("Fresh Recipe", 5)
        db.mark_served("Fresh Recipe")  # Mark as just served
        
        # Query for recipes not served in 30 days
        result = db.get_recipes_by_rating_and_date(min_rating=3, days_since_served=30)
        
        assert result["success"] is True
        # Should be empty since the recipe was just served
        assert len(result["recipes"]) == 0
        
        db.close()
        del db
        gc.collect()


def test_check_recipe_exists_tool_integration():
    """Test the check_recipe_exists tool through the agent."""
    import gc
    from mealplanner.agents.meal_plan_agent import process_meal_plan_tool_call
    
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create a temporary database for testing
        import mealplanner.agents.meal_plan_agent as agent_module
        orig_db = agent_module.recipe_db
        agent_module.recipe_db = RecipeDatabase(Path(tmpdir) / "test.db")
        
        try:
            # Save a recipe
            url = "https://example.com/test-recipe"
            agent_module.recipe_db.save_recipe(
                "Test Recipe", "Test", 20, [], source=url
            )
            
            # Call the tool
            result = process_meal_plan_tool_call("check_recipe_exists", {"url": url})
            
            import json
            result_dict = json.loads(result)
            assert result_dict["found"] is True
            assert result_dict["recipe"]["name"] == "Test Recipe"
        finally:
            agent_module.recipe_db.close()
            del agent_module.recipe_db
            agent_module.recipe_db = orig_db
            gc.collect()


def test_get_saved_recipes_by_rating_tool():
    """Test the get_saved_recipes_by_rating tool."""
    import gc
    from mealplanner.agents.meal_plan_agent import process_meal_plan_tool_call
    
    with tempfile.TemporaryDirectory() as tmpdir:
        import mealplanner.agents.meal_plan_agent as agent_module
        orig_db = agent_module.recipe_db
        agent_module.recipe_db = RecipeDatabase(Path(tmpdir) / "test.db")
        
        try:
            # Save recipes with different ratings
            agent_module.recipe_db.save_recipe("Recipe 1", "Test", 20, [], source="url1")
            agent_module.recipe_db.save_recipe("Recipe 2", "Test", 25, [], source="url2")
            
            agent_module.recipe_db.rate_recipe("Recipe 1", 5)
            agent_module.recipe_db.rate_recipe("Recipe 2", 2)
            
            # Call the tool
            result = process_meal_plan_tool_call(
                "get_saved_recipes_by_rating",
                {"min_rating": 4, "days_since_served": 30}
            )
            
            import json
            result_dict = json.loads(result)
            assert len(result_dict["recipes"]) == 1
            assert result_dict["recipes"][0]["name"] == "Recipe 1"
        finally:
            agent_module.recipe_db.close()
            del agent_module.recipe_db
            agent_module.recipe_db = orig_db
            gc.collect()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
