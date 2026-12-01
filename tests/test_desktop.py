import json
import shutil
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import Mock

from mealplanner import desktop
from mealplanner.desktop_format import format_agent_response
from mealplanner.database import RecipeDatabase
from mealplanner.paths import data_directory
from mealplanner.tools import get_family_preferences, save_feedback


def test_chat_and_reset_call_existing_agent(monkeypatch):
    run = Mock(return_value="Dinner is ready.")
    reset = Mock()
    monkeypatch.setitem(
        sys.modules, "mealplanner.agent",
        SimpleNamespace(run_agent=run, reset_session_memory=reset),
    )
    api = desktop.ChatAPI()

    assert api.chat("  Plan dinner  ") == {"response": "Dinner is ready."}
    run.assert_called_once_with("Plan dinner")
    assert api.reset() == {"message": "Started a new chat."}
    reset.assert_called_once_with()


def test_chat_formats_meal_plan_without_changing_agent_output(monkeypatch):
    plan = json.dumps({
        "start_date": "2026-12-07",
        "recipes": [{
            "day_of_week": "Monday",
            "recipe_name": "Tomato pasta",
            "description": "A quick dinner.",
            "prep_time_minutes": 15,
            "ingredients": [{"quantity": 2, "unit": "cups", "name": "tomatoes"}],
            "source": "Meal planner agent",
        }],
        "nextovers": [{"ingredient": "tomatoes", "used_in_days": ["Monday", "Tuesday"]}],
        "notes": "Save some tomatoes.",
    })
    run = Mock(return_value=f"Here is your plan:\n```json\n{plan}\n```\nWould you like to save it?")
    monkeypatch.setitem(sys.modules, "mealplanner.agent", SimpleNamespace(run_agent=run))

    result = desktop.ChatAPI().chat("Plan dinner")["response"]

    assert "Here is your plan:" in result
    assert "Start date: 2026-12-07" in result
    assert "Monday — Tomato pasta" in result
    assert "Prep time: 15 minutes" in result
    assert "2 cups tomatoes" in result
    assert "Source: Meal planner agent" in result
    assert "tomatoes — Monday, Tuesday" in result
    assert "Notes: Save some tomatoes." in result
    assert "Would you like to save it?" in result
    assert "```" not in result and '"recipes"' not in result
    assert run.return_value.endswith("Would you like to save it?")


def test_response_formatting_preserves_non_json_and_unknown_fields():
    assert format_agent_response("A plain reply with [notes].") == "A plain reply with [notes]."
    assert format_agent_response('```json\n{"broken": [1, }\n```') == '```json\n{"broken": [1, }\n```'
    assert format_agent_response('```python\n{"x": 1}\n```') == '```python\n{"x": 1}\n```'
    formatted = format_agent_response('Details: {"enabled": false, "items": [], "extra": {"count": 0}} Done.')
    assert "Details:" in formatted and "Done." in formatted
    assert "Enabled: No" in formatted
    assert "Items:\n  None" in formatted
    assert "Extra:\n  Count: 0" in formatted


def test_chat_rejects_bad_input_and_surfaces_failures(monkeypatch):
    run = Mock(side_effect=RuntimeError("private diagnostic detail"))
    monkeypatch.setitem(
        sys.modules, "mealplanner.agent",
        SimpleNamespace(run_agent=run),
    )
    api = desktop.ChatAPI()
    assert "error" in api.chat("")
    assert "error" in api.chat("x" * 4001)
    run.assert_not_called()
    result = api.chat("Plan dinner")
    assert "desktop.log" in result["error"]
    assert "may have completed" in result["error"]
    assert "private diagnostic detail" not in result["error"]


def test_desktop_data_directory_uses_existing_project_data(tmp_path, monkeypatch):
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path))
    (tmp_path / "preferences.json").write_text(
        json.dumps({"family_size": 7}), encoding="utf-8"
    )
    assert data_directory() == tmp_path
    assert get_family_preferences()["family_size"] == 7
    save_feedback("Soup", 5)
    assert json.loads((tmp_path / "feedback.json").read_text()) == {"Soup": 5}
    database = RecipeDatabase()
    assert database.db_path == tmp_path / "recipes.db"
    assert database.db_path.is_file()


def test_packaged_application_finds_project_from_dist(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / "data").mkdir()
    executable = tmp_path / "dist" / "MealPlanner" / "MealPlanner.exe"
    executable.parent.mkdir(parents=True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(executable))
    assert desktop.project_root() == tmp_path


def test_desktop_window_allows_text_selection(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(desktop, "project_root", lambda: tmp_path)
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path / "data"))
    window = Mock()
    webview = SimpleNamespace(create_window=window, start=Mock())
    monkeypatch.setitem(sys.modules, "webview", webview)
    monkeypatch.setattr(desktop.logging, "basicConfig", Mock())

    desktop.main()

    assert window.call_args.kwargs["text_select"] is True
    webview.start.assert_called_once_with()


def test_recipe_management_without_agent(tmp_path, monkeypatch):
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path))
    api = desktop.ChatAPI()
    recipe = {
        "name": "Soup", "description": "Tomato soup", "prep_time_minutes": 20,
        "source": "", "ingredients": [{"name": "tomatoes", "quantity": 2, "unit": "cups"}],
    }

    assert api.add_recipe(recipe)["success"]
    assert not api.add_recipe(recipe)["success"]
    assert api.rate_recipe("Soup", 4)["success"]
    assert api.set_recipe_served("Soup", "2026-11-25")["success"]
    results = api.search_recipes("tomato", 4, 20, 0)
    assert results["success"] and len(results["recipes"]) == 1
    saved = results["recipes"][0]
    assert saved["rating"] == 4 and saved["last_served"] == "2026-11-25"
    assert saved["ingredients"] == recipe["ingredients"]
    assert api.search_recipes("tomato", 5, None, 0)["recipes"] == []
    assert api.delete_recipe("Soup")["success"]
    assert api.search_recipes("", 0, None, 0)["recipes"] == []


def test_recipe_bridge_rejects_invalid_input(tmp_path, monkeypatch):
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path))
    api = desktop.ChatAPI()
    recipe = {"name": "Soup", "description": "", "prep_time_minutes": 10,
              "source": "", "ingredients": [{"name": "salt", "quantity": 1, "unit": ""}]}
    assert api.add_recipe(recipe)["success"]
    assert not api.set_recipe_served("Soup", "2026-02-30")["success"]
    assert not api.set_recipe_served("Soup", "20261125")["success"]
    assert not api.rate_recipe("Soup", True)["success"]
    assert not api.search_recipes("", 0, -1, 0)["success"]
    assert not api.add_recipe({**recipe, "name": "Other", "ingredients": [
        {"name": "salt", "quantity": float("nan"), "unit": ""}
    ]})["success"]
    assert api.search_recipes("", 0, None, 0)["recipes"][0]["last_served"] is None


def test_recipe_search_paginates_without_losing_matches(tmp_path, monkeypatch):
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path))
    api = desktop.ChatAPI()
    for index in range(25):
        assert api.add_recipe({
            "name": f"Recipe {index}", "description": "", "prep_time_minutes": 5,
            "source": "", "ingredients": [{"name": "salt", "quantity": 1, "unit": ""}],
        })["success"]
    first = api.search_recipes("", 0, None, 0)["recipes"]
    second = api.search_recipes("", 0, None, 20)["recipes"]
    assert len(first) == 21 and len(second) == 5
    assert len({recipe["name"] for recipe in first[:20] + second}) == 25


def test_current_plan_bridge_returns_plan_and_separate_grocery_list(tmp_path, monkeypatch):
    shutil.copyfile(data_directory() / "grocery_items.json", tmp_path / "grocery_items.json")
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path))
    api = desktop.ChatAPI()
    empty = api.current_plan()
    assert empty["success"] and empty["plan"] is None and empty["grocery_list"]["items"] == []
    plan = {"recipes": [{
        "day_of_week": "Monday", "recipe_name": "Soup", "source": "Home",
        "ingredients": [{"name": "onion", "quantity": 2, "unit": ""}],
    }]}
    assert api._database().set_current_meal_plan(plan)["success"]
    assert api.add_grocery_item("paper towels", 1, "roll")["success"]
    current = api.current_plan()
    assert current["plan"] == plan
    items = {i["name"]: i for i in current["grocery_list"]["items"]}
    assert set(items) == {"onion", "paper towels"} and items["paper towels"]["source"] == "manual"

    onion = items["onion"]["id"]
    assert api.set_grocery_item_checked(onion, True)["success"]
    assert desktop.ChatAPI().current_plan()["grocery_list"]["items"][0]["checked"] in (True, False)
    checked = {i["name"]: i["checked"] for i in desktop.ChatAPI().current_plan()["grocery_list"]["items"]}
    assert checked == {"onion": True, "paper towels": False}
    assert api.set_grocery_item_checked(onion, False)["success"]
    assert not api.set_grocery_item_checked(onion, 1)["success"]
    assert not api.set_grocery_item_checked(True, True)["success"]
    assert api.remove_grocery_item(onion)["success"]
    assert not api.remove_grocery_item(onion)["success"]
    assert not api.add_grocery_item("", 1, "")["success"]


def test_current_plan_bridge_handles_legacy_plan_and_database_errors(tmp_path, monkeypatch):
    monkeypatch.setenv("MEALPLANNER_DATA_DIR", str(tmp_path))
    api = desktop.ChatAPI()
    db = api._database()
    legacy = {"days": [{"day_of_week": "Monday", "dinner": {"name": "Soup"}}]}
    with sqlite3.connect(db.db_path) as conn:
        conn.execute("INSERT INTO current_meal_plan (id, plan_json) VALUES (1, ?)", (json.dumps(legacy),))

    current = api.current_plan()
    assert current["success"] and current["plan"] == legacy
    assert current["grocery_list"]["items"] == []
    db.db_path = tmp_path / "missing" / "recipes.db"
    assert not api.current_plan()["success"]