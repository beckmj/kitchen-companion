# Recipe Database Storage

## Overview

The meal planner now includes a **persistent SQLite database** for saving, organizing, and managing recipes. Users can save recipes from meal plans and build a personalized recipe collection.

## Desktop Recipe Management

Open the **Recipes** tab in the desktop app to search by name or description,
filter by minimum rating and maximum prep time, and browse results. Add recipes
with structured ingredients, change ratings, set a last-served date (or mark
served today), and delete recipes after confirmation. These operations access
the database directly and do not use the AI agent or tokens.

## Storage Solution: SQLite

**Why SQLite?**
- ✅ Zero external dependencies (built-in to Python)
- ✅ Single portable file (`data/recipes.db`)
- ✅ Powerful SQL queries for filtering and searching
- ✅ ACID transactions prevent data corruption
- ✅ Excellent performance for 50-200 recipes
- ✅ Easy to backup and version control

## Database Schema

```sql
CREATE TABLE recipes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT,
    prep_time_minutes INTEGER,
    ingredients TEXT NOT NULL,              -- JSON array stored as text
    source TEXT,                             -- URL or "Meal planner agent"
    rating INTEGER DEFAULT 0,                -- 1-5 stars, 0 = unrated
    last_served DATE,                        -- Date recipe was last prepared
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for fast queries
CREATE INDEX idx_rating ON recipes(rating DESC);
CREATE INDEX idx_last_served ON recipes(last_served DESC);
CREATE INDEX idx_prep_time ON recipes(prep_time_minutes);
```

## Recipe Format

Recipes are stored with the following structure:

```python
{
    "id": 1,
    "name": "Spaghetti Carbonara",
    "description": "Classic Italian pasta with eggs and bacon",
    "prep_time_minutes": 20,
    "ingredients": [
        {"quantity": 1, "unit": "lbs", "name": "spaghetti"},
        {"quantity": 6, "unit": "oz", "name": "bacon"},
        {"quantity": 4, "unit": "", "name": "eggs"},
        {"quantity": 2, "unit": "cups", "name": "parmesan cheese"}
    ],
    "source": "https://www.example.com/recipes/carbonara",
    "rating": 5,
    "last_served": "2026-11-24",
    "created_at": "2026-11-20T10:30:00",
    "updated_at": "2026-11-24T18:45:00"
}
```

## RecipeDatabase Class

The `RecipeDatabase` class in `src/mealplanner/database.py` provides all database operations:

### Methods

#### `save_recipe(name, description, prep_time_minutes, ingredients, source)`
Save a new recipe to the database.

```python
result = recipe_db.save_recipe(
    name="Pasta Carbonara",
    description="Classic Italian pasta",
    prep_time_minutes=20,
    ingredients=[
        {"quantity": 1, "unit": "lbs", "name": "pasta"},
        {"quantity": 6, "unit": "oz", "name": "bacon"}
    ],
    source="https://www.example.com/recipes/carbonara"
)
# Returns: {"success": True, "message": "Recipe 'Pasta Carbonara' saved successfully", "recipe_id": 1}
```

**Returns:**
- `success` (bool): Whether save was successful
- `message` (str): Status message
- `recipe_id` (int): ID of saved recipe (if successful)

---

#### `get_saved_recipes(search_term=None, min_rating=0, max_prep_time=None, limit=10, offset=0)`
Retrieve recipes with optional filtering.

```python
# Get all 4+ star recipes under 30 minutes
result = recipe_db.get_saved_recipes(
    search_term="Chicken",  # Optional: search by name/description
    min_rating=4,           # Optional: minimum rating
    max_prep_time=30,       # Optional: max prep time
    limit=10                # Optional: max results (default 10)
)
# Returns: {"success": True, "recipes": [...], "count": 3}
```

**Returns:**
- `success` (bool): Whether query was successful
- `recipes` (list): List of matching recipe dicts
- `count` (int): Number of recipes returned

---

#### `rate_recipe(recipe_name, rating)`
Rate a recipe with a star rating (0-5, where 0 unrates).

```python
result = recipe_db.rate_recipe("Pasta Carbonara", 5)
# Returns: {"success": True, "message": "Recipe 'Pasta Carbonara' rated ⭐⭐⭐⭐⭐", "rating": 5}
```

**Returns:**
- `success` (bool): Whether rating was successful
- `message` (str): Status message with star display
- `rating` (int): Rating that was set

---

#### `mark_served(recipe_name)`
Mark a recipe as served today (updates `last_served` to today's date).

```python
result = recipe_db.mark_served("Pasta Carbonara")
# Returns: {"success": True, "message": "Recipe 'Pasta Carbonara' marked as served on 2026-11-24"}
```

**Use Case**: After cooking a recipe for dinner, mark it as served to track when it was last used.

---

#### `update_recipe(recipe_name, **kwargs)`
Update recipe fields (description, prep time, ingredients, source).

```python
result = recipe_db.update_recipe(
    "Pasta Carbonara",
    prep_time_minutes=25,
    description="Updated description"
)
# Returns: {"success": True, "message": "Recipe 'Pasta Carbonara' updated successfully"}
```

---

#### `delete_recipe(recipe_name)`
Delete a recipe from the database.

```python
result = recipe_db.delete_recipe("Pasta Carbonara")
# Returns: {"success": True, "message": "Recipe 'Pasta Carbonara' deleted successfully"}
```

---

#### `get_recipe_stats()`
Get statistics about your recipe collection.

```python
stats = recipe_db.get_recipe_stats()
# Returns:
# {
#     "total_recipes": 42,
#     "average_rating": 4.2,
#     "average_prep_time": 24.5,
#     "recipes_ever_served": 18
# }
```

---

#### `get_recipe_by_url(url)`
Check if a recipe URL is already in the database (prevents redundant fetches).

```python
result = recipe_db.get_recipe_by_url("https://www.example.com/recipes/carbonara")
# Returns: {
#     "found": True,
#     "recipe": {...full recipe dict...},
#     "message": "Recipe 'Pasta Carbonara' already in database"
# }
```

**Returns:**
- `found` (bool): Whether URL exists in database
- `recipe` (dict): Recipe details if found, None if not found
- `message` (str): Status message

**Use Case**: Before fetching a recipe from a URL, check if it's already saved to avoid redundant web requests.

---

#### `get_recipes_by_rating_and_date(min_rating=3, days_since_served=30)`
Find recipes that haven't been served recently and have good ratings. Great for reusing favorites.

```python
result = recipe_db.get_recipes_by_rating_and_date(
    min_rating=4,          # Only 4+ star recipes
    days_since_served=30   # Not served in 30+ days
)
# Returns: {
#     "success": True,
#     "recipes": [...list of old, high-rated recipes...],
#     "count": 5,
#     "message": "Found 5 recipes with rating >= 4 not served in 30+ days"
# }
```

**Returns:**
- `success` (bool): Whether query was successful
- `recipes` (list): List of matching recipe dicts
- `count` (int): Number of recipes returned
- `message` (str): Status message with summary

**Use Cases**:
- Find old favorite recipes to reuse in meal plans
- Avoid serving the same recipes too frequently
- Rotate through your most highly-rated recipes

## Agent Tools

The recipe database is integrated into the agent with these tools:

### `save_recipe`
**Description**: Save an individual recipe to the persistent database.

**When called**: After user accepts a meal plan and chooses to save recipes

**Example usage**:
```json
{
  "name": "save_recipe",
  "input": {
    "name": "Spaghetti Carbonara",
    "description": "Classic Italian pasta with eggs and bacon",
    "prep_time_minutes": 20,
    "ingredients": [...],
    "source": "https://www.example.com/recipes/carbonara"
  }
}
```

---

### `get_saved_recipes`
**Description**: Search and retrieve recipes from the database with filtering options.

**Example usage**:
```json
{
  "name": "get_saved_recipes",
  "input": {
    "search_term": "Chicken",
    "min_rating": 4,
    "max_prep_time": 30,
    "limit": 10
  }
}
```

**Use cases**:
- Find highly-rated recipes
- Find quick recipes (under 20 minutes)
- Search for recipes with specific ingredients
- Browse recently saved recipes

---

### `rate_recipe`
**Description**: Rate a saved recipe 1-5 stars.

**Example usage**:
```json
{
  "name": "rate_recipe",
  "input": {
    "recipe_name": "Spaghetti Carbonara",
    "rating": 5
  }
}
```

---

### `mark_served`
**Description**: Mark a recipe as served today (tracks "last served" date).

**Example usage**:
```json
{
  "name": "mark_served",
  "input": {
    "recipe_name": "Spaghetti Carbonara"
  }
}
```

---

### `recipe_stats`
**Description**: Get statistics about your recipe collection.

**Example usage**:
```json
{
  "name": "recipe_stats",
  "input": {}
}
```

---

### `check_recipe_exists`
**Description**: Check if a recipe URL is already in the database before fetching it.

**When called**: Before the agent fetches content from a recipe URL

**Example usage**:
```json
{
  "name": "check_recipe_exists",
  "input": {
    "url": "https://www.example.com/recipes/carbonara"
  }
}
```

**Use cases**:
- Prevent redundant URL fetches for recipes already saved
- Check database before making web requests
- Reuse existing recipe data instead of re-fetching

**Response examples**:
```json
{
  "found": true,
  "recipe": {"name": "Pasta Carbonara", "rating": 5, ...},
  "message": "Recipe 'Pasta Carbonara' already in database"
}
```

```json
{
  "found": false,
  "recipe": null,
  "message": "Recipe URL not found in database"
}
```

---

### `get_saved_recipes_by_rating`
**Description**: Get saved recipes by minimum rating and days since last served. Use this to suggest recipes from your collection for meal planning.

**When called**: When creating meal plans, to reuse old favorites

**Example usage**:
```json
{
  "name": "get_saved_recipes_by_rating",
  "input": {
    "min_rating": 4,
    "days_since_served": 30
  }
}
```

**Parameters**:
- `min_rating` (int, optional): Minimum rating 0-5 (default 3)
- `days_since_served` (int, optional): Only include recipes not served in this many days (default 30)

**Use cases**:
- Find old, highly-rated recipes for meal planning
- Avoid serving the same recipes too frequently
- Rotate through your best recipes

**Response example**:
```json
{
  "success": true,
  "recipes": [
    {"name": "Pasta Carbonara", "rating": 5, "last_served": "2026-10-01", ...},
    {"name": "Grilled Salmon", "rating": 4, "last_served": null, ...}
  ],
  "count": 2,
  "message": "Found 2 recipes with rating >= 4 not served in 30+ days"
}
```

## Workflow Example

### Step 1: Create and Accept a Meal Plan
```
User: "Create a 5-day Italian meal plan"
Agent: 
  - Calls get_family_preferences()
  - Creates plan with 5 dinners
  - Calls check_constraints() to validate
  - Shows plan and asks: "Would you like to save any of these recipes?"
```

### Step 2: User Saves Recipes
```
User: "Save Monday, Wednesday, and Friday recipes"
Agent:
  - Calls save_recipe() for each selected meal
  - Recipes stored in database with:
    - name, description, prep_time_minutes
    - ingredients (parsed and structured)
    - source (URL or "Meal planner agent")
    - rating: 0 (unrated initially)
    - last_served: NULL (never served)
  - Confirms: "3 recipes saved to your collection"
```

### Step 3: Rate and Track Usage
```
User: "I made the Carbonara last night and loved it!"
Agent:
  - Calls rate_recipe("Spaghetti Carbonara", 5)
  - Calls mark_served("Spaghetti Carbonara")
  - Responds: "Great! Recorded ⭐⭐⭐⭐⭐ and marked as served"
```

### Step 4: Search Saved Recipes
```
User: "Show me my top-rated recipes under 30 minutes"
Agent:
  - Calls get_saved_recipes(min_rating=4, max_prep_time=30)
  - Returns list of matching recipes with details
  - Suggests: "These are perfect for a quick weeknight dinner"
```

### Step 5: Plan Using Saved Recipes
```
User: "Create a plan using some of my saved recipes"
Agent:
  - Calls get_saved_recipes() to load user's collection
  - Builds meal plan incorporating user's favorite recipes
  - Calls save_meal_plan() to session memory
  - Shows plan with familiar, well-tested recipes
```

## Example Queries

Here are SQL queries you could run directly on `data/recipes.db`:

```sql
-- Get 5-star recipes
SELECT name, prep_time_minutes FROM recipes WHERE rating = 5;

-- Find recently used recipes
SELECT name, last_served FROM recipes 
WHERE last_served IS NOT NULL 
ORDER BY last_served DESC LIMIT 5;

-- Find recipes never served
SELECT name, created_at FROM recipes 
WHERE last_served IS NULL
ORDER BY created_at DESC;

-- Average rating by prep time
SELECT 
    prep_time_minutes,
    AVG(rating) as avg_rating,
    COUNT(*) as count
FROM recipes
GROUP BY prep_time_minutes
ORDER BY avg_rating DESC;

-- Recipes not served in 30+ days
SELECT name, last_served FROM recipes
WHERE last_served < date('now', '-30 days')
OR last_served IS NULL;
```

## File Location

```
meal-planner/
├── data/
│   ├── grocery_items.json            (aisle categories for the ingredient classifier)
│   ├── preferences.json              (family preferences)
│   └── recipes.db                    (SQLite recipe database)  ← NEW
└── src/mealplanner/
    ├── database.py                   (RecipeDatabase class)    ← NEW
    └── agent.py                      (agent with recipe tools)
```

## Backup and Migration

### Backup Recipe Database
```bash
# Simple file copy
cp data/recipes.db data/recipes.db.backup

# Or use SQLite dump for text-based backup
sqlite3 data/recipes.db ".dump" > recipes_dump.sql
```

### Export Recipes to JSON
```python
from mealplanner.database import RecipeDatabase
import json

db = RecipeDatabase()
result = db.get_saved_recipes(limit=1000)
recipes = result['recipes']

with open('my_recipes.json', 'w') as f:
    json.dump(recipes, f, indent=2)
```

### Import Recipes from JSON
```python
from mealplanner.database import RecipeDatabase
import json

db = RecipeDatabase()

with open('my_recipes.json') as f:
    recipes = json.load(f)

for recipe in recipes:
    db.save_recipe(
        name=recipe['name'],
        description=recipe.get('description', ''),
        prep_time_minutes=recipe.get('prep_time_minutes', 0),
        ingredients=recipe.get('ingredients', []),
        source=recipe.get('source', '')
    )
```

## Testing

The recipe database has 11 comprehensive tests:

```bash
pytest tests/test_tools.py -k "recipe_db" -v
```

**Test Coverage:**
- ✅ Save recipes
- ✅ Prevent duplicate names
- ✅ Retrieve all recipes
- ✅ Search by name/description
- ✅ Filter by prep time
- ✅ Rate recipes (valid and invalid)
- ✅ Mark recipes as served
- ✅ Delete recipes
- ✅ Get statistics

## Future Enhancements

Potential additions in future milestones:

1. **Recipe Categories/Tags**
   - Cuisine type (Italian, Asian, Mexican, etc.)
   - Meal type (Vegetarian, Vegan, Gluten-free, etc.)
   - Custom user tags

2. **Nutrition Tracking**
   - Calories, protein, carbs, fat per recipe
   - Dietary restriction matching

3. **Ingredient Substitutions**
   - Save alternative ingredients for recipes
   - Adapt recipes based on allergies

4. **Meal Planning Integration**
   - Suggest recipes based on preferred cuisines
   - Avoid recently served recipes
   - Balance nutrition across the week

5. **Sharing & Community**
   - Export recipes for sharing
   - Import recipes from family/friends
   - Recipe ratings and reviews

6. **Recipe Analysis**
   - Cost analysis per recipe
   - Most expensive/cheapest recipes
   - Most time-consuming recipes

## Troubleshooting

### "Recipe already exists"
This means a recipe with that exact name is already in your database. Either:
- Use a different name (e.g., "Pasta Carbonara v2")
- Delete the old recipe first
- Update the existing recipe instead

### Database is locked
This can happen if multiple processes access the database simultaneously. The agent handles this internally, but if you get this error:
1. Close all other connections to the database
2. Restart the agent

### Backup file is large
The SQLite database includes indexes and metadata. To compact it:
```bash
sqlite3 data/recipes.db "VACUUM;"
```

## Technical Details

- **Connection Model**: Each database operation opens a fresh connection and closes it after (no long-lived connections)
- **Locking**: SQLite handles concurrent access with file-level locking
- **Data Integrity**: UNIQUE constraint on recipe names prevents duplicates
- **Transactions**: Each operation is wrapped in a transaction for consistency
- **JSON Storage**: Ingredients are serialized to JSON for flexibility
