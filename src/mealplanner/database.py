"""SQLite database management for recipes."""

import sqlite3
import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import List, Dict, Optional

from mealplanner.agents import ingredient_classifier_agent
from mealplanner.paths import data_directory
from mealplanner.tools import build_grocery_list, grocery_categories


class RecipeDatabase:
    """Manages persistent recipe storage using SQLite."""
    
    def __init__(self, db_path: Optional[str] = None):
        """
        Initialize the recipe database.
        
        Args:
            db_path: Path to SQLite database file. Defaults to data/recipes.db
        """
        if db_path is None:
            db_path = data_directory() / "recipes.db"
        
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
    
    def close(self) -> None:
        """Close the database connection."""
        pass
    
    def _init_db(self) -> None:
        """Create database tables if they don't exist."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS recipes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT,
                    prep_time_minutes INTEGER,
                    ingredients TEXT NOT NULL,
                    source TEXT,
                    rating INTEGER DEFAULT 0,
                    last_served DATE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS current_meal_plan (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    plan_json TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS grocery_list_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    unit TEXT NOT NULL DEFAULT '',
                    aisle TEXT NOT NULL,
                    source TEXT NOT NULL CHECK (source IN ('plan', 'manual')),
                    checked INTEGER NOT NULL DEFAULT 0
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS grocery_list_meta (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    warnings_json TEXT NOT NULL
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS ingredient_categories (
                    name TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    normalized_name TEXT
                )
            """)
            columns = {row[1] for row in cursor.execute("PRAGMA table_info(ingredient_categories)")}
            if "normalized_name" not in columns:
                cursor.execute("ALTER TABLE ingredient_categories ADD COLUMN normalized_name TEXT")
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_rating 
                ON recipes(rating DESC)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_last_served 
                ON recipes(last_served DESC)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_prep_time 
                ON recipes(prep_time_minutes)
            """)
            
            self._migrate_embedded_grocery_list(conn)
            conn.commit()

    def classify_ingredients(self, names: List[str], categories: List[str]) -> Dict[str, Dict[str, str]]:
        """Map ingredient names to {"category", "name"} (normalized), using the cache before the model.

        Only unseen names are sent to the classifier. A classifier failure returns
        whatever was cached so callers can fall back for the rest.
        """
        keys = list(dict.fromkeys(name.casefold().strip() for name in names if name.strip()))
        allowed = set(categories)
        result: Dict[str, Dict[str, str]] = {}
        with sqlite3.connect(self.db_path) as conn:
            for start in range(0, len(keys), 500):
                chunk = keys[start:start + 500]
                placeholders = ",".join("?" * len(chunk))
                rows = conn.execute(
                    f"SELECT name, category, normalized_name FROM ingredient_categories WHERE name IN ({placeholders})",
                    chunk,
                ).fetchall()
                result.update((name, {"category": category, "name": normalized or name})
                              for name, category, normalized in rows if category in allowed)
        missing = [key for key in keys if key not in result]
        if missing:
            try:
                found = ingredient_classifier_agent.classify_ingredients(missing, categories)
            except Exception:
                return result
            found = {name: info for name, info in found.items()
                     if name in missing and info.get("category") in allowed}
            with sqlite3.connect(self.db_path) as conn:
                conn.executemany(
                    "INSERT OR REPLACE INTO ingredient_categories (name, category, normalized_name) VALUES (?, ?, ?)",
                    [(name, info["category"], info.get("name")) for name, info in found.items()],
                )
            result.update(found)
        return result

    def set_current_meal_plan(self, plan: dict) -> Dict:
        """Persist the current meal plan and regenerate the plan part of the grocery list.

        Manually added grocery items are kept; previous plan items are replaced.
        """
        if not isinstance(plan, dict) or not plan:
            return {"success": False, "message": "A non-empty meal plan is required"}
        try:
            generated = build_grocery_list(plan, self.classify_ingredients)
            plan_json = json.dumps({k: v for k, v in plan.items() if k != "grocery_list"}, allow_nan=False)
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    INSERT INTO current_meal_plan (id, plan_json) VALUES (1, ?)
                    ON CONFLICT(id) DO UPDATE SET plan_json = excluded.plan_json
                """, (plan_json,))
                self._replace_plan_grocery_items(conn, generated["items"], generated.get("warnings", []))
            return {"success": True, "message": "Current meal plan and grocery list saved",
                    "grocery_list": self.get_grocery_list()}
        except (sqlite3.Error, OSError, TypeError, ValueError) as e:
            return {"success": False, "message": f"Error saving current meal plan: {e}"}

    def get_current_meal_plan(self) -> Dict:
        """Retrieve the persisted current meal plan, if one has been set."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    "SELECT plan_json FROM current_meal_plan WHERE id = 1"
                ).fetchone()
            if row is None:
                return {"success": True, "plan": None, "message": "No current meal plan has been set"}
            plan = json.loads(row[0])
            if not isinstance(plan, dict) or not plan:
                return {"success": False, "message": "Stored current meal plan is invalid"}
            return {"success": True, "plan": plan, "message": "Retrieved current meal plan"}
        except (sqlite3.Error, json.JSONDecodeError, TypeError) as e:
            return {"success": False, "message": f"Error retrieving current meal plan: {e}"}

    def _replace_plan_grocery_items(self, conn: sqlite3.Connection, items: List[Dict], warnings: List[str]) -> None:
        conn.execute("DELETE FROM grocery_list_items WHERE source = 'plan'")
        conn.executemany(
            "INSERT INTO grocery_list_items (name, quantity, unit, aisle, source) VALUES (?, ?, ?, ?, 'plan')",
            [(item["name"], item["quantity"], item["unit"], item["aisle"]) for item in items],
        )
        conn.execute("""
            INSERT INTO grocery_list_meta (id, warnings_json) VALUES (1, ?)
            ON CONFLICT(id) DO UPDATE SET warnings_json = excluded.warnings_json
        """, (json.dumps(warnings),))

    def _migrate_embedded_grocery_list(self, conn: sqlite3.Connection) -> None:
        """Move a grocery list embedded in the saved plan (older versions) into its own table."""
        row = conn.execute("SELECT plan_json FROM current_meal_plan WHERE id = 1").fetchone()
        if row is None:
            return
        try:
            plan = json.loads(row[0])
        except json.JSONDecodeError:
            return
        if not isinstance(plan, dict) or "grocery_list" not in plan:
            return
        embedded = plan.pop("grocery_list")
        items = embedded.get("items") if isinstance(embedded, dict) else None
        checked = set()
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'current_grocery_state'").fetchone():
            state = conn.execute("SELECT checked_json FROM current_grocery_state WHERE id = 1").fetchone()
            try:
                loaded = json.loads(state[0]) if state else []
                checked = {i for i in loaded if type(i) is int} if isinstance(loaded, list) else set()
            except json.JSONDecodeError:
                pass
        if isinstance(items, list) and not conn.execute(
                "SELECT 1 FROM grocery_list_items WHERE source = 'plan'").fetchone():
            for index, item in enumerate(items):
                if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
                    continue
                quantity = item.get("quantity")
                conn.execute(
                    "INSERT INTO grocery_list_items (name, quantity, unit, aisle, source, checked) "
                    "VALUES (?, ?, ?, ?, 'plan', ?)",
                    (item["name"].strip(),
                     float(quantity) if type(quantity) in (int, float) and math.isfinite(quantity) else 1.0,
                     item["unit"] if isinstance(item.get("unit"), str) else "",
                     item["aisle"] if isinstance(item.get("aisle"), str) and item["aisle"] else "Other",
                     1 if index in checked else 0),
                )
            warnings = embedded.get("warnings") if isinstance(embedded, dict) else None
            conn.execute("""
                INSERT INTO grocery_list_meta (id, warnings_json) VALUES (1, ?)
                ON CONFLICT(id) DO UPDATE SET warnings_json = excluded.warnings_json
            """, (json.dumps([w for w in warnings if isinstance(w, str)] if isinstance(warnings, list) else []),))
        conn.execute("UPDATE current_meal_plan SET plan_json = ? WHERE id = 1", (json.dumps(plan),))

    def get_grocery_list(self) -> Dict:
        """Return the grocery list (plan and manual items) grouped by aisle."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    "SELECT id, name, quantity, unit, aisle, source, checked FROM grocery_list_items"
                ).fetchall()
                meta = conn.execute("SELECT warnings_json FROM grocery_list_meta WHERE id = 1").fetchone()
            try:
                order = {category: index for index, category in enumerate(grocery_categories())}
            except (OSError, ValueError):
                order = {}
            items = [
                {"id": row[0], "name": row[1], "quantity": round(row[2], 2), "unit": row[3] or "unit",
                 "aisle": row[4], "source": row[5], "checked": bool(row[6])}
                for row in rows
            ]
            items.sort(key=lambda i: (order.get(i["aisle"], 998 if i["aisle"] != "Other" else 999),
                                      i["aisle"], i["name"].casefold(), i["id"]))
            by_aisle: Dict[str, List[Dict]] = {}
            for item in items:
                by_aisle.setdefault(item["aisle"], []).append(item)
            result = {"success": True, "items": items, "by_aisle": by_aisle, "total_items": len(items)}
            warnings = json.loads(meta[0]) if meta else []
            if warnings:
                result["warnings"] = warnings
            return result
        except (sqlite3.Error, json.JSONDecodeError) as e:
            return {"success": False, "message": f"Error retrieving grocery list: {e}"}

    def add_grocery_item(self, name: str, quantity: float = 1, unit: str = "") -> Dict:
        """Add a non-plan ingredient, classifying its aisle and merging with a matching manual item."""
        if (not isinstance(name, str) or not name.strip() or len(name.strip()) > 100
                or isinstance(quantity, bool) or not isinstance(quantity, (int, float))
                or not math.isfinite(quantity) or quantity <= 0
                or not isinstance(unit, str) or len(unit.strip()) > 30):
            return {"success": False, "message": "Enter an item name and a positive quantity"}
        name, unit = name.strip(), unit.strip()
        try:
            try:
                categories = grocery_categories()
            except (OSError, ValueError):
                categories = ["Other"]
            info = self.classify_ingredients([name], categories).get(name.casefold()) or {}
            aisle = info.get("category") if info.get("category") in categories else "Other"
            canonical = info.get("name") if isinstance(info.get("name"), str) and info["name"].strip() else name
            canonical = canonical.strip()
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("BEGIN IMMEDIATE")
                existing = conn.execute(
                    "SELECT id FROM grocery_list_items WHERE source = 'manual' AND checked = 0 "
                    "AND lower(name) = ? AND unit = ? AND aisle = ?",
                    (canonical.casefold(), unit, aisle),
                ).fetchone()
                if existing:
                    conn.execute("UPDATE grocery_list_items SET quantity = quantity + ? WHERE id = ?",
                                 (quantity, existing[0]))
                else:
                    conn.execute(
                        "INSERT INTO grocery_list_items (name, quantity, unit, aisle, source) "
                        "VALUES (?, ?, ?, ?, 'manual')", (canonical, quantity, unit, aisle))
            return {"success": True, "message": f"Added {canonical} to the {aisle} section",
                    "aisle": aisle, "categorized": bool(info)}
        except sqlite3.Error as e:
            return {"success": False, "message": f"Error adding grocery item: {e}"}

    def set_grocery_item_checked(self, item_id: int, checked: bool) -> Dict:
        """Check or uncheck a grocery item."""
        if type(item_id) is not int or type(checked) is not bool:
            return {"success": False, "message": "Invalid grocery item selection"}
        try:
            with sqlite3.connect(self.db_path) as conn:
                updated = conn.execute("UPDATE grocery_list_items SET checked = ? WHERE id = ?",
                                       (int(checked), item_id)).rowcount
            if not updated:
                return {"success": False, "message": "Grocery item not found. Refresh the list."}
            return {"success": True}
        except sqlite3.Error as e:
            return {"success": False, "message": f"Error saving grocery selection: {e}"}

    def remove_grocery_item(self, item_id: int) -> Dict:
        """Remove an item from the grocery list."""
        if type(item_id) is not int:
            return {"success": False, "message": "Invalid grocery item selection"}
        try:
            with sqlite3.connect(self.db_path) as conn:
                removed = conn.execute("DELETE FROM grocery_list_items WHERE id = ?", (item_id,)).rowcount
            if not removed:
                return {"success": False, "message": "Grocery item not found. Refresh the list."}
            return {"success": True}
        except sqlite3.Error as e:
            return {"success": False, "message": f"Error removing grocery item: {e}"}
    
    def save_recipe(self, name: str, description: str, prep_time_minutes: int, 
                   ingredients: list, source: str) -> Dict:
        """
        Save a recipe to the database.
        
        Args:
            name: Recipe name
            description: Recipe description
            prep_time_minutes: Preparation time in minutes
            ingredients: List of ingredient dicts with {quantity, unit, name}
            source: Recipe source (URL or "Meal planner agent")
        
        Returns:
            Dict with success status and message
        """
        try:
            ingredients_json = json.dumps(ingredients)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO recipes 
                    (name, description, prep_time_minutes, ingredients, source, rating)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (name, description, prep_time_minutes, ingredients_json, source, 0))
                conn.commit()
                recipe_id = cursor.lastrowid
            
            return {
                "success": True,
                "message": f"Recipe '{name}' saved successfully",
                "recipe_id": recipe_id
            }
        except sqlite3.IntegrityError:
            return {
                "success": False,
                "message": f"Recipe '{name}' already exists in database"
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error saving recipe: {str(e)}"
            }
    
    def get_saved_recipes(self, search_term: Optional[str] = None, 
                         min_rating: int = 0, max_prep_time: Optional[int] = None,
                         limit: int = 10, offset: int = 0) -> Dict:
        """
        Retrieve recipes from the database with optional filtering.
        
        Args:
            search_term: Search recipes by name or description (case-insensitive)
            min_rating: Minimum rating (0-5)
            max_prep_time: Maximum prep time in minutes
            limit: Maximum number of results to return
        
        Returns:
            Dict with recipes list and metadata
        """
        try:
            query = "SELECT * FROM recipes WHERE rating >= ?"
            params = [min_rating]
            
            if search_term:
                query += " AND (name LIKE ? OR description LIKE ?)"
                search = f"%{search_term}%"
                params.extend([search, search])
            
            if max_prep_time is not None:
                query += " AND prep_time_minutes <= ?"
                params.append(max_prep_time)
            
            query += " ORDER BY rating DESC, last_served DESC, id ASC LIMIT ? OFFSET ?"
            params.extend([limit, offset])
            
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(query, params)
                rows = cursor.fetchall()
            
            recipes = []
            for row in rows:
                recipe = dict(row)
                recipe['ingredients'] = json.loads(recipe['ingredients'])
                recipes.append(recipe)
            
            return {
                "success": True,
                "recipes": recipes,
                "count": len(recipes)
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error retrieving recipes: {str(e)}",
                "recipes": []
            }
    
    def rate_recipe(self, recipe_name: str, rating: int) -> Dict:
        """
        Rate a recipe (1-5 stars, 0 to unrate).
        
        Args:
            recipe_name: Name of the recipe to rate
            rating: Rating from 0-5 (0 = unrated)
        
        Returns:
            Dict with success status and message
        """
        if not 0 <= rating <= 5:
            return {
                "success": False,
                "message": "Rating must be between 0 and 5"
            }
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE recipes 
                    SET rating = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE name = ?
                """, (rating, recipe_name))
                
                if cursor.rowcount == 0:
                    return {
                        "success": False,
                        "message": f"Recipe '{recipe_name}' not found"
                    }
                
                conn.commit()
            
            star_display = "⭐" * rating if rating > 0 else "unrated"
            return {
                "success": True,
                "message": f"Recipe '{recipe_name}' rated {star_display}",
                "rating": rating
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error rating recipe: {str(e)}"
            }
    
    def mark_served(self, recipe_name: str) -> Dict:
        """
        Mark a recipe as served today.
        
        Args:
            recipe_name: Name of the recipe that was served
        
        Returns:
            Dict with success status and message
        """
        return self.set_last_served(recipe_name, date.today().isoformat())

    def set_last_served(self, recipe_name: str, served_date: str) -> Dict:
        """Set a recipe's last-served date using an ISO calendar date."""
        try:
            parsed = date.fromisoformat(served_date)
            if parsed.isoformat() != served_date:
                raise ValueError("Date must use YYYY-MM-DD format")
        except (TypeError, ValueError):
            return {"success": False, "message": "Enter a valid date in YYYY-MM-DD format"}

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE recipes 
                    SET last_served = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE name = ?
                """, (served_date, recipe_name))
                
                if cursor.rowcount == 0:
                    return {
                        "success": False,
                        "message": f"Recipe '{recipe_name}' not found"
                    }
                
                conn.commit()
            
            return {
                "success": True,
                "message": f"Recipe '{recipe_name}' marked as served on {served_date}"
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error marking recipe as served: {str(e)}"
            }
    
    def update_recipe(self, recipe_name: str, **kwargs) -> Dict:
        """
        Update a recipe's fields.
        
        Args:
            recipe_name: Name of the recipe to update
            **kwargs: Fields to update (description, prep_time_minutes, source, etc.)
        
        Returns:
            Dict with success status and message
        """
        allowed_fields = {'description', 'prep_time_minutes', 'ingredients', 'source'}
        updates = {k: v for k, v in kwargs.items() if k in allowed_fields}
        
        if not updates:
            return {
                "success": False,
                "message": "No valid fields to update"
            }
        
        try:
            # Handle ingredients specially (convert to JSON)
            if 'ingredients' in updates:
                updates['ingredients'] = json.dumps(updates['ingredients'])
            
            updates['updated_at'] = datetime.now().isoformat()
            
            set_clause = ", ".join([f"{k} = ?" for k in updates.keys()])
            query = f"UPDATE recipes SET {set_clause} WHERE name = ?"
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(query, list(updates.values()) + [recipe_name])
                
                if cursor.rowcount == 0:
                    return {
                        "success": False,
                        "message": f"Recipe '{recipe_name}' not found"
                    }
                
                conn.commit()
            
            return {
                "success": True,
                "message": f"Recipe '{recipe_name}' updated successfully"
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error updating recipe: {str(e)}"
            }
    
    def delete_recipe(self, recipe_name: str) -> Dict:
        """
        Delete a recipe from the database.
        
        Args:
            recipe_name: Name of the recipe to delete
        
        Returns:
            Dict with success status and message
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM recipes WHERE name = ?", (recipe_name,))
                
                if cursor.rowcount == 0:
                    return {
                        "success": False,
                        "message": f"Recipe '{recipe_name}' not found"
                    }
                
                conn.commit()
            
            return {
                "success": True,
                "message": f"Recipe '{recipe_name}' deleted successfully"
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error deleting recipe: {str(e)}"
            }
    
    def get_recipe_stats(self) -> Dict:
        """
        Get statistics about saved recipes.
        
        Returns:
            Dict with recipe statistics
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute("SELECT COUNT(*) FROM recipes")
                total_recipes = cursor.fetchone()[0]
                
                cursor.execute("SELECT AVG(rating) FROM recipes WHERE rating > 0")
                avg_rating = cursor.fetchone()[0]
                
                cursor.execute("SELECT AVG(prep_time_minutes) FROM recipes")
                avg_prep_time = cursor.fetchone()[0]
                
                cursor.execute("""
                    SELECT COUNT(*) FROM recipes 
                    WHERE last_served IS NOT NULL
                """)
                recipes_served = cursor.fetchone()[0]
            
            return {
                "total_recipes": total_recipes,
                "average_rating": round(avg_rating, 2) if avg_rating else 0,
                "average_prep_time": round(avg_prep_time, 1) if avg_prep_time else 0,
                "recipes_ever_served": recipes_served
            }
        except Exception as e:
            return {
                "error": f"Error getting statistics: {str(e)}"
            }
    
    def get_recipe_by_url(self, url: str) -> Dict:
        """
        Check if a recipe URL is already in the database.
        
        Args:
            url: Recipe source URL to check
        
        Returns:
            Dict with recipe if found, or empty dict if not found
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT * FROM recipes WHERE source = ?
                """, (url,))
                row = cursor.fetchone()
            
            if row:
                recipe = dict(row)
                recipe['ingredients'] = json.loads(recipe['ingredients'])
                return {
                    "found": True,
                    "recipe": recipe,
                    "message": f"Recipe '{recipe['name']}' already in database"
                }
            else:
                return {
                    "found": False,
                    "recipe": None,
                    "message": "Recipe URL not found in database"
                }
        except Exception as e:
            return {
                "error": f"Error checking recipe: {str(e)}",
                "found": False
            }
    
    def get_recipes_by_rating_and_date(self, min_rating: int = 3, 
                                      days_since_served: int = 30) -> Dict:
        """
        Get recipes that haven't been served recently and have good ratings.
        
        Args:
            min_rating: Minimum rating to include (default 3)
            days_since_served: Days since last served to consider "old" (default 30)
        
        Returns:
            Dict with list of matching recipes
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT * FROM recipes 
                    WHERE rating >= ? 
                    AND (last_served IS NULL 
                         OR last_served <= date('now', '-' || ? || ' days'))
                    ORDER BY rating DESC, created_at DESC
                """, (min_rating, days_since_served))
                rows = cursor.fetchall()
            
            recipes = []
            for row in rows:
                recipe = dict(row)
                recipe['ingredients'] = json.loads(recipe['ingredients'])
                recipes.append(recipe)
            
            return {
                "success": True,
                "recipes": recipes,
                "count": len(recipes),
                "message": f"Found {len(recipes)} recipes with rating >= {min_rating} not served in {days_since_served}+ days"
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"Error retrieving recipes: {str(e)}",
                "recipes": [],
                "count": 0
            }

