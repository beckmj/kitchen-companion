"""Local Windows desktop interface for the meal planner."""

import ctypes
import logging
import math
import os
import sys
from pathlib import Path
from threading import Lock

from dotenv import load_dotenv

from mealplanner.desktop_format import format_agent_response
from mealplanner.database import RecipeDatabase

_agent_lock = Lock()
logger = logging.getLogger(__name__)


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        start = Path(sys.executable).resolve().parent
    else:
        start = Path(__file__).resolve().parent
    for path in (start, *start.parents):
        if (path / "pyproject.toml").is_file() and (path / "data").is_dir():
            return path
    raise RuntimeError(
        "Could not find the meal-planner project and data folder. "
        "Keep the desktop app in the project's dist folder."
    )


class ChatAPI:
    def __init__(self) -> None:
        self._recipe_db = None

    def _database(self) -> RecipeDatabase:
        if self._recipe_db is None:
            self._recipe_db = RecipeDatabase()
        return self._recipe_db

    def search_recipes(self, search: str, min_rating: int, max_prep_time, offset: int) -> dict:
        if (not isinstance(search, str) or type(min_rating) is not int
                or not 0 <= min_rating <= 5 or type(offset) is not int or offset < 0
                or (max_prep_time is not None
                    and (type(max_prep_time) is not int or max_prep_time < 0))):
            return {"success": False, "message": "Invalid search filters"}
        return self._database().get_saved_recipes(
            search_term=search.strip(), min_rating=min_rating,
            max_prep_time=max_prep_time, limit=21, offset=offset
        )

    def add_recipe(self, recipe: dict) -> dict:
        if not isinstance(recipe, dict):
            return {"success": False, "message": "Invalid recipe"}
        name, description = recipe.get("name"), recipe.get("description")
        source, prep = recipe.get("source"), recipe.get("prep_time_minutes")
        ingredients = recipe.get("ingredients")
        if (not isinstance(name, str) or not name.strip()
                or not isinstance(description, str) or not isinstance(source, str)
                or type(prep) is not int or prep < 0
                or not isinstance(ingredients, list) or not ingredients):
            return {"success": False, "message": "Enter a name, prep time, and at least one ingredient"}
        cleaned = []
        for item in ingredients:
            if not isinstance(item, dict):
                return {"success": False, "message": "Invalid ingredient"}
            ingredient, unit, quantity = item.get("name"), item.get("unit"), item.get("quantity")
            if (not isinstance(ingredient, str) or not ingredient.strip()
                    or not isinstance(unit, str)
                    or isinstance(quantity, bool) or not isinstance(quantity, (int, float))
                    or (isinstance(quantity, float) and not math.isfinite(quantity))
                    or quantity < 0):
                return {"success": False, "message": "Each ingredient needs a name and a non-negative quantity"}
            cleaned.append({"name": ingredient.strip(), "quantity": quantity, "unit": unit.strip()})
        return self._database().save_recipe(
            name.strip(), description.strip(), prep, cleaned, source.strip() or "Manual entry"
        )

    def rate_recipe(self, name: str, rating: int) -> dict:
        if not isinstance(name, str) or not name or type(rating) is not int or not 0 <= rating <= 5:
            return {"success": False, "message": "Choose a rating from 0 to 5"}
        return self._database().rate_recipe(name, rating)

    def set_recipe_served(self, name: str, served_date: str) -> dict:
        if not isinstance(name, str) or not name:
            return {"success": False, "message": "Recipe name is required"}
        return self._database().set_last_served(name, served_date)

    def delete_recipe(self, name: str) -> dict:
        if not isinstance(name, str) or not name:
            return {"success": False, "message": "Recipe name is required"}
        return self._database().delete_recipe(name)

    def current_plan(self) -> dict:
        database = self._database()
        plan = database.get_current_meal_plan()
        if not plan["success"]:
            return plan
        grocery = database.get_grocery_list()
        if not grocery["success"]:
            return grocery
        return {"success": True, "plan": plan["plan"], "grocery_list": grocery}

    def add_grocery_item(self, name: str, quantity: float, unit: str) -> dict:
        return self._database().add_grocery_item(name, quantity, unit)

    def set_grocery_item_checked(self, item_id: int, checked: bool) -> dict:
        return self._database().set_grocery_item_checked(item_id, checked)

    def remove_grocery_item(self, item_id: int) -> dict:
        return self._database().remove_grocery_item(item_id)

    def chat(self, message: str) -> dict:
        if not isinstance(message, str) or not message.strip() or len(message) > 4000:
            return {"error": "Messages must contain 1 to 4,000 characters."}
        try:
            with _agent_lock:
                from mealplanner.agent import run_agent

                response = run_agent(message.strip())
            return {"response": format_agent_response(response)}
        except Exception:
            logger.exception("The meal planner agent failed")
            return {
                "error": "Could not get a response. Check data/desktop.log for details. "
                "Some requested actions may have completed; check before retrying."
            }

    def reset(self) -> dict:
        try:
            with _agent_lock:
                from mealplanner.agent import reset_session_memory

                reset_session_memory()
            return {"message": "Started a new chat."}
        except Exception:
            logger.exception("Could not reset the meal planner session")
            return {"error": "Could not start a new chat. Check data/desktop.log for details."}


def main() -> None:
    root = project_root()
    os.environ["MEALPLANNER_DATA_DIR"] = str(root / "data")
    load_dotenv(root / ".env")
    logging.basicConfig(
        filename=root / "data" / "desktop.log",
        level=logging.ERROR,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )

    import webview

    page = Path(__file__).parent / "desktop_ui" / "chat.html"
    webview.create_window(
        "Meal Planner", page.as_uri(), js_api=ChatAPI(),
        width=1000, height=800, min_size=(360, 500), text_select=True
    )
    webview.start()


def launch() -> None:
    try:
        main()
    except Exception as exc:
        if sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(None, str(exc), "Meal Planner", 0x10)
        else:
            raise


if __name__ == "__main__":
    launch()
