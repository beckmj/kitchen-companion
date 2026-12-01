"""Tools available to the meal planning agent."""

from mealplanner.models import FamilyPreferences, Meal, DayPlan
from mealplanner.paths import data_directory
import ipaddress
import json
import socket
from urllib.parse import urlsplit
import httpx
from bs4 import BeautifulSoup
import re
from collections.abc import Callable


def _validate_recipe_url(url: str) -> None:
    """Reject recipe URLs that could target local or private network services."""
    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("Recipe URLs must use HTTPS and include a hostname")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Recipe URLs must not include credentials")

    try:
        port = parsed.port or 443
    except ValueError as exc:
        raise ValueError("Recipe URL has an invalid port") from exc
    if port != 443:
        raise ValueError("Recipe URLs must use the standard HTTPS port")

    try:
        addresses = socket.getaddrinfo(
            parsed.hostname, port, type=socket.SOCK_STREAM
        )
    except OSError as exc:
        raise ValueError("Recipe URL hostname could not be resolved") from exc

    if not addresses:
        raise ValueError("Recipe URL must resolve only to public IP addresses")

    for address in addresses:
        resolved_host = address[4][0]
        if not isinstance(resolved_host, str):
            raise ValueError("Recipe URL resolved to an invalid IP address")
        resolved_ip = ipaddress.ip_address(resolved_host.split("%", 1)[0])
        if not resolved_ip.is_global:
            raise ValueError("Recipe URL must resolve only to public IP addresses")


def get_url_recipe(url: str) -> dict:
    """
    Retrieve recipe details from a URL by fetching and parsing the page.
    Returns {name: str, description: str, prep_time_minutes: int, calories: int, ingredients: list, error: str (if applicable)}
    """
    try:
        _validate_recipe_url(url)
        response = httpx.get(
            url, timeout=10, follow_redirects=False, trust_env=False
        )
        if response.is_redirect:
            raise ValueError("Recipe URL redirects are not allowed")
        response.raise_for_status()
        
        # Parse HTML
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Extract recipe name from various possible locations
        name = None
        h1 = soup.find('h1')
        if h1:
            name = h1.get_text(strip=True)
        
        if not name:
            title = soup.find('title')
            if title:
                name = title.get_text(strip=True)
        
        # Extract description/summary
        description = None
        # Try common recipe meta descriptions
        meta_desc = soup.find('meta', attrs={'name': 'description'})
        if meta_desc:
            description = meta_desc.get('content', '')
        
        if not description:
            # Try to find first paragraph
            p = soup.find('p')
            if p:
                description = p.get_text(strip=True)
        
        # Extract prep time (look for common patterns)
        prep_time_minutes = 30  # default
        time_patterns = ['prep', 'active', 'working', 'preptime']
        for text in soup.stripped_strings:
            text_lower = text.lower()
            for pattern in time_patterns:
                if pattern in text_lower:
                    # Try to extract number
                    match = re.search(r'(\d+)\s*(?:min|hour)', text_lower)
                    if match:
                        minutes = int(match.group(1))
                        if 'hour' in text_lower:
                            minutes *= 60
                        prep_time_minutes = minutes
                        break
        
        # Extract calories (if available in structured data)
        calories = None
        json_ld = soup.find_all('script', type='application/ld+json')
        for script in json_ld:
            try:
                data = json.loads(script.string)
                if isinstance(data, dict) and 'nutrition' in data:
                    nutrition = data['nutrition']
                    if isinstance(nutrition, dict) and 'calories' in nutrition:
                        calories = int(nutrition['calories'])
                        break
            except (json.JSONDecodeError, ValueError, TypeError):
                continue
        
        # Extract ingredients
        ingredients = _extract_ingredients(soup, json_ld)
        
        return {
            "name": name or "Recipe from URL",
            "description": description or f"Recipe from {url}",
            "prep_time_minutes": prep_time_minutes,
            "calories": calories,
            "ingredients": ingredients,
            "url": url
        }
    except Exception as e:
        return {
            "error": f"Failed to fetch recipe from {url}: {str(e)}",
            "url": url
        }


def _extract_ingredients(soup: BeautifulSoup, json_ld_scripts: list) -> list:
    """
    Extract ingredients and quantities from a recipe page.
    Returns a list of dicts with 'quantity', 'unit', and 'name' keys.
    """
    ingredients = []
    
    # Try to extract from JSON-LD structured data first
    for script in json_ld_scripts:
        try:
            data = json.loads(script.string)
            if isinstance(data, dict) and 'recipeIngredient' in data:
                for ingredient_str in data['recipeIngredient']:
                    parsed = _parse_ingredient_string(ingredient_str)
                    if parsed:
                        ingredients.append(parsed)
                if ingredients:
                    return ingredients
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    
    # Fallback: Look for common HTML patterns for ingredients
    # Common class/id patterns used by recipe sites
    ingredient_selectors = [
        'li[class*="ingredient"]',
        'div[class*="ingredient"]',
        'span[class*="ingredient"]',
        'li[class*="recipeIngredient"]',
        'div[data-ingredient]',
        'li[data-ingredient]',
    ]
    
    for selector in ingredient_selectors:
        elements = soup.select(selector)
        if elements:
            for elem in elements:
                text = elem.get_text(strip=True)
                if text:
                    parsed = _parse_ingredient_string(text)
                    if parsed:
                        ingredients.append(parsed)
            if ingredients:
                return ingredients
    
    # Last resort: look for ul/ol lists that might contain ingredients
    # Usually found after "Ingredients" heading
    for heading in soup.find_all(['h2', 'h3', 'h4']):
        if 'ingredient' in heading.get_text().lower():
            # Look for the next list
            next_list = heading.find_next(['ul', 'ol'])
            if next_list:
                for li in next_list.find_all('li'):
                    text = li.get_text(strip=True)
                    if text:
                        parsed = _parse_ingredient_string(text)
                        if parsed:
                            ingredients.append(parsed)
                if ingredients:
                    return ingredients
    
    return ingredients


def _parse_ingredient_string(ingredient_str: str) -> dict:
    """
    Parse a single ingredient string into quantity, unit, and name.
    Examples:
      "2 cups flour" -> {"quantity": 2, "unit": "cups", "name": "flour"}
      "1/2 teaspoon salt" -> {"quantity": 0.5, "unit": "teaspoon", "name": "salt"}
      "3-4 large eggs" -> {"quantity": "3-4", "unit": "", "name": "large eggs"}
      "salt to taste" -> {"quantity": "", "unit": "", "name": "salt to taste"}
    """
    if not ingredient_str or not isinstance(ingredient_str, str):
        return None
    
    ingredient_str = ingredient_str.strip()
    if not ingredient_str:
        return None
    
    # Common cooking units
    units = [
        'teaspoon', 'tsp', 'tablespoon', 'tbsp', 'cup', 'cups',
        'ounce', 'oz', 'pound', 'lb', 'lbs', 'gram', 'g', 'kg', 'ml',
        'liter', 'l', 'pint', 'quart', 'gallon',
        'pinch', 'dash', 'handful', 'clove', 'cloves', 'can', 'cans',
        'package', 'pkg', 'head', 'heads', 'slice', 'slices', 'piece',
        'pieces', 'stalk', 'stalks', 'bunch'
    ]
    
    # Try to extract quantity and unit
    quantity = ""
    unit = ""
    name = ingredient_str
    
    # Match patterns like "2 cups", "1/2 tsp", "3-4 large", "1 (14 oz)"
    pattern = r'^([\d\s\-/]+\.?[\d\s/]*)\s*([a-zA-Z]*)\s+(.*?)$'
    match = re.match(pattern, ingredient_str)
    
    if match:
        qty_str = match.group(1).strip()
        potential_unit = match.group(2).strip().lower()
        name = match.group(3).strip()
        
        # Try to parse quantity
        try:
            # Handle fractions like 1/2
            if '/' in qty_str and ' ' not in qty_str:
                parts = qty_str.split('/')
                quantity = float(parts[0]) / float(parts[1])
            else:
                # Handle ranges like "3-4"
                if '-' in qty_str and not qty_str.startswith('-'):
                    quantity = qty_str
                else:
                    quantity = float(qty_str.split()[0])
        except (ValueError, IndexError):
            quantity = qty_str
        
        # Verify unit is actually a unit
        if potential_unit in units:
            unit = potential_unit
        elif potential_unit:
            # If not a recognized unit, treat it as part of the name
            name = f"{potential_unit} {name}"
    
    return {
        "quantity": quantity,
        "unit": unit,
        "name": name
    }


def grocery_categories() -> list[str]:
    """Return the ordered aisle categories from the grocery catalog, ending with "Other"."""
    with open(data_directory() / "grocery_items.json", encoding="utf-8") as f:
        catalog = json.load(f)
    if not isinstance(catalog, list):
        raise ValueError("Grocery catalog must be a list")
    categories = []
    for item in catalog:
        if (not isinstance(item, dict) or not isinstance(item.get("category"), str)
                or not item["category"].strip() or type(item.get("active")) is not bool):
            raise ValueError("Invalid grocery catalog entry")
        if item["active"] and item["category"] not in categories:
            categories.append(item["category"])
    if "Other" not in categories:
        categories.append("Other")
    return categories

def build_grocery_list(plan_dict: dict, classify: Callable[[list[str], list[str]], dict[str, dict]] | None = None) -> dict:
    """
    Extract ingredients from a recipes- or days-based meal plan and build a
    consolidated grocery list. If both are present, use recipes.
    Groups items by aisle. Aisles come from `classify(names, categories)`, which
    maps each ingredient name to {"category": ..., "name": normalized name};
    unclassified items go under "Other". Items with the same normalized name and
    unit are merged.
    
    Returns:
    {
      "items": [
        {"name": "chicken breast", "quantity": 2, "unit": "lbs", "aisle": "Meat & Seafood"},
        ...
      ],
      "by_aisle": {
        "Produce": [...],
        "Meat & Seafood": [...],
        ...
      },
      "total_items": 24
    }
    """
    categories = grocery_categories()
    aisle_order = {category: index for index, category in enumerate(categories)}
    
    # Prefer the planner's recipes format if both representations are present.
    all_ingredients = []
    warnings = []
    meals = []
    if "recipes" in plan_dict:
        recipes = plan_dict["recipes"]
        if not isinstance(recipes, list):
            raise ValueError("Plan recipes must be a list")
        meals = recipes
    else:
        days = plan_dict.get("days", [])
        if not isinstance(days, list):
            raise ValueError("Plan days must be a list")
        for day in days:
            if not isinstance(day, dict):
                raise ValueError("Each plan day must be an object")
            for meal_type in ("breakfast", "lunch", "dinner"):
                if meal_type in day and day[meal_type] is not None:
                    meals.append(day[meal_type])

    if not meals:
        warnings.append("No meals with ingredient details were provided; the grocery list is empty.")
    for meal in meals:
        if not isinstance(meal, dict):
            raise ValueError("Each meal must be an object")
        ingredients = meal.get("ingredients")
        if ingredients is None or ingredients == []:
            label = meal.get("recipe_name") or meal.get("name") or "A meal"
            warnings.append(f"{label} has no ingredient details; the grocery list may be incomplete.")
            continue
        if not isinstance(ingredients, list):
            raise ValueError("Meal ingredients must be a list")
        all_ingredients.extend(ingredients)
    
    # Merge identical ingredients and sum quantities
    ingredient_map = {}
    for ingredient in all_ingredients:
        if not isinstance(ingredient, dict):
            raise ValueError("Each ingredient must be an object")
        
        raw_name = ingredient.get("name", "")
        if not isinstance(raw_name, str):
            raise ValueError("Ingredient names must be strings")
        name = raw_name.lower().strip()
        if not name:
            raise ValueError("Each ingredient must have a name")
        
        quantity = ingredient.get("quantity", 1)
        unit = ingredient.get("unit", "")
        if "quantity" not in ingredient:
            warnings.append(f"No quantity provided for {raw_name}; used 1.")
        if not isinstance(unit, str):
            raise ValueError(f"Unit for {raw_name} must be a string")
        
        # Normalize quantity to float if possible
        if isinstance(quantity, str):
            try:
                # Handle ranges like "3-4" by taking the average
                if "-" in quantity:
                    parts = quantity.split("-")
                    quantity = (float(parts[0]) + float(parts[1])) / 2
                else:
                    quantity = float(quantity)
            except (ValueError, IndexError):
                quantity = 1
                warnings.append(f"Could not interpret the quantity for {raw_name}; used 1.")
        
        # Create a key for grouping (name + unit)
        key = f"{name}|{unit}"
        
        if key not in ingredient_map:
            ingredient_map[key] = {
                "name": name,
                "quantity": 0,
                "unit": unit,
                "original_name": ingredient.get("name", name)
            }
        
        ingredient_map[key]["quantity"] += quantity
    
    classified = {}
    if classify is not None and ingredient_map:
        try:
            names = list(dict.fromkeys(data["name"] for data in ingredient_map.values()))
            classified = classify(names, categories) or {}
        except Exception:
            classified = {}
    elif ingredient_map:
        warnings.append("Ingredient categories were not assigned; items were placed under Other.")
    
    # Merge items that normalize to the same name and unit
    merged = {}
    unclassified = []
    for ing_data in ingredient_map.values():
        info = classified.get(ing_data["name"]) or {}
        category = info.get("category")
        canonical = info.get("name")
        if not isinstance(canonical, str) or not canonical.strip():
            canonical = ing_data["original_name"]
        canonical = canonical.strip()
        if category not in aisle_order:
            category = "Other"
            unclassified.append(ing_data["original_name"])
        key = (canonical.casefold(), ing_data["unit"], category)
        if key not in merged:
            merged[key] = {"name": canonical, "quantity": 0, "unit": ing_data["unit"] or "unit", "aisle": category}
        merged[key]["quantity"] += ing_data["quantity"]
    grocery_items = list(merged.values())
    for item in grocery_items:
        item["quantity"] = round(item["quantity"], 2)
    if classify is not None and unclassified:
        warnings.append(f"Could not categorize: {', '.join(unclassified)}; placed under Other.")
        # Sort by aisle
    grocery_items.sort(key=lambda x: (aisle_order.get(x["aisle"], 999), x["name"]))
    
    # Group by aisle
    by_aisle = {}
    for item in grocery_items:
        aisle = item["aisle"]
        if aisle not in by_aisle:
            by_aisle[aisle] = []
        by_aisle[aisle].append(item)
    
    result = {
        "items": grocery_items,
        "by_aisle": by_aisle,
        "total_items": len(grocery_items)
    }
    if warnings:
        result["warnings"] = warnings
    return result

def get_family_preferences() -> dict:
    """Retrieve stored family preferences from JSON file."""
    prefs_file = data_directory() / "preferences.json"
    if prefs_file.exists():
        with open(prefs_file) as f:
            return json.load(f)
    return {
        "family_size": 4,
        "dietary_restrictions": [],
        "allergies": ["peanuts"],
        "dislikes": ["olives"],
        "max_prep_time_minutes": 45,
        "pantry_staples": ["rice", "pasta", "canned beans", "eggs", "milk"],
        "favorite_sites": ["allrecipes.com", "smittenkitchen.com", "loveandlemons.com"]
    }


def check_constraints(plan_dict: dict) -> dict:
    """
    Validate that a plan respects constraints.
    Returns {valid: bool, issues: [str]}
    """
    prefs = get_family_preferences()
    issues = []
    
    total_prep_time = 0
    for day in plan_dict.get("days", []):
        for meal_type in ["breakfast", "lunch", "dinner"]:
            if meal_type in day:
                total_prep_time += day[meal_type].get("prep_time_minutes", 0)
    
    avg_daily_time = total_prep_time / 7 if total_prep_time > 0 else 0
    if avg_daily_time > prefs["max_prep_time_minutes"]:
        issues.append(
            f"Average daily prep time ({avg_daily_time:.0f}m) exceeds limit "
            f"({prefs['max_prep_time_minutes']}m)"
        )
    
    # Check for disliked foods
    dislikes_list = prefs.get("dislikes", [])
    for day in plan_dict.get("days", []):
        for meal_type in ["breakfast", "lunch", "dinner"]:
            if meal_type in day and isinstance(day[meal_type], dict):
                meal_name = day[meal_type].get("name", "").lower()
                for dislike in dislikes_list:
                    dislike_lower = dislike.lower()
                    # Remove trailing 's' for plural matching
                    dislike_singular = dislike_lower.rstrip('s')
                    if dislike_lower in meal_name or dislike_singular in meal_name:
                        issues.append(
                            f"{day.get('day_of_week', 'Unknown')} {meal_type}: "
                            f"'{day[meal_type].get('name', '')}' contains '{dislike}'"
                        )
    
    return {
        "valid": len(issues) == 0,
        "issues": issues
    }


def save_feedback(meal_name: str, rating: int) -> dict:
    """
    Save feedback on a meal (1-5 stars).
    Returns {success: bool, message: str}
    """
    feedback_file = data_directory() / "feedback.json"
    feedback = {}
    if feedback_file.exists():
        with open(feedback_file) as f:
            feedback = json.load(f)
    
    feedback[meal_name] = rating
    feedback_file.parent.mkdir(parents=True, exist_ok=True)
    with open(feedback_file, "w") as f:
        json.dump(feedback, f, indent=2)
    
    return {
        "success": True,
        "message": f"Recorded {rating}/5 stars for '{meal_name}'"
    }
