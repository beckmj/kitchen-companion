# Getting Started with the Meal Planner Agent

## 🚀 Quick Start

### 1. Set Up Your API Key

Add your Anthropic API key to `.env`:

```bash
cp .env.example .env
# Edit .env and add your key (from https://console.anthropic.com)
```

### 2. Try the Agent

For a Windows desktop window, install the desktop dependencies and build it:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[desktop]"
.\.venv\Scripts\python.exe -m PyInstaller mealplanner-desktop.spec --noconfirm
.\dist\MealPlanner\MealPlanner.exe
```

Keep the executable and its supporting files in the project's `dist` folder.
It uses the project's `.env` and `data` directory, including the existing
recipe database and preferences. It requires the Microsoft Edge WebView2
Runtime and an internet connection. If a chat request fails, details are
written to `data/desktop.log`. The key and personal data are not bundled in
the executable.

The desktop chat displays structured agent responses in a readable layout;
the command-line chat retains the original response format.

Run the demo:
```bash
.\.venv\Scripts\python.exe demo.py
```

Or start the interactive chat:
```bash
.\.venv\Scripts\python.exe -m mealplanner.agent
```

### 3. Run Tests

```bash
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

## 📋 Project Structure

| File | Purpose |
|------|---------|
| `src/mealplanner/agent.py` | Main agentic loop using Claude Sonnet with session memory |
| `src/mealplanner/database.py` | RecipeDatabase class for persistent recipe storage |
| `src/mealplanner/tools.py` | Tool implementations (preferences, recipes, constraints, grocery lists, feedback) |
| `src/mealplanner/models.py` | Pydantic data models (Meal, WeekPlan, etc.) |
| `data/preferences.json` | Your family's dietary constraints & preferences |
| `data/grocery_items.json` | Category (aisle) list the ingredient classifier chooses from |
| `data/recipes.db` | SQLite database of saved recipes (created on first save) |
| `tests/test_tools.py` | Unit tests for all tools, session memory, and database |
| `demo.py` | Simple demo script |

## 🎯 How It Works

The agent uses Claude 5.5 Sonnet with tool calling:

1. **User Request** → "Create a weekly meal plan" (or provide recipe URLs)
2. **Agent Calls Tools**:
   - `get_family_preferences()` - Retrieves allergies, dislikes, prep time limits
   - `get_url_recipe()` - Fetches recipe details from provided URLs (name, prep time, calories, ingredients)
   - `check_constraints()` - Validates the draft plan
   - `build_grocery_list()` - Extracts ingredients and generates organized shopping list
   - `save_meal_plan()` - Stores plan in session memory for future modifications
   - `get_meal_plan()` - Retrieves plan from session memory when user requests changes
   - `save_recipe()` - Saves recipes to persistent SQLite database
   - `get_saved_recipes()` - Searches saved recipes by name, rating, or prep time
   - `rate_recipe()` - Rates a recipe 1-5 stars
   - `mark_served()` - Tracks when recipes are prepared
   - `recipe_stats()` - Shows statistics on recipe collection
   - `save_feedback()` - Learns from your ratings
3. **Loop** → Revises plan until all constraints are met
4. **Output** → Returns a JSON-structured weekly meal plan with optional grocery list

## 🧠 Session Memory

The agent maintains conversation memory **during a session**. This means:

- **Create a plan** → Agent saves it to session memory
- **Request changes** → Agent retrieves the plan from memory and modifies only what you ask
- **No regeneration** → You can say "make Monday vegan" or "swap Tuesday" without starting over

### Session Commands

In the interactive chat:

```
You: "Create a 5-day meal plan"
Agent: [Creates plan, saves to memory]

You: "Make Monday vegan"
Agent: [Retrieves plan from memory, modifies Monday, saves changes]

You: "new"
Agent: [Clears session memory for a fresh start]

You: "exit"
Agent: [Quits]
```

Session memory is **temporary** (cleared when the program ends). For persistent storage, features will be added in future milestones.

## 📝 Customizing Your Preferences

Edit `data/preferences.json`:

```json
{
  "family_size": 4,
  "allergies": ["peanuts", "shellfish"],
  "dislikes": ["mushrooms"],
  "max_prep_time_minutes": 45
}
```

## 📚 Using Recipe URLs

You can provide recipe URLs directly to the agent, and it will fetch and parse them:

```
You: "Create a meal plan using these recipes:
  https://www.allrecipes.com/recipe/12345/chicken-piccata/
  https://www.example.com/recipes/pasta-carbonara"

Agent: Fetches recipe details → validates against preferences → creates plan
```

The `get_url_recipe` tool automatically extracts:
- **Recipe name** (from h1, title tag)
- **Description** (from meta description or first paragraph)
- **Prep time** (parsed from common time patterns)
- **Calories** (from JSON-LD structured data if available)
- **Ingredients** (with quantities and units parsed from JSON-LD or HTML lists)

## 🛒 Generating Grocery Lists

The agent can generate organized shopping lists from meal plans:

```
You: "Create a 5-day meal plan and show me the grocery list"

Agent: 
  1. Plans 5 dinners with ingredients
  2. Calls build_grocery_list() 
  3. Returns consolidated list organized by store aisle
```

The `build_grocery_list` tool:
- **Consolidates** duplicate ingredients across meals
- **Groups by aisle** (Produce, Meat, Dairy, Condiments, etc.)
- **Handles quantities** including fractions and ranges
- **Example output**:
  ```json
  {
    "by_aisle": {
      "Produce": [
        {"name": "tomatoes", "quantity": 4, "unit": "lbs"},
        {"name": "spinach", "quantity": 2, "unit": "oz"}
      ],
      "Meat": [
        {"name": "chicken breast", "quantity": 3, "unit": "lbs"}
      ]
    },
    "total_items": 24
  }
  ```

## 💾 Persistent Recipe Database

The agent can save recipes you like to a **SQLite database** for future planning:

```
You: "Create a 5-day meal plan"
Agent: [Creates plan]

You: "Save these recipes for later"
Agent: 
  1. Saves all 5 recipes with name, description, prep time, ingredients, source
  2. Stores in data/recipes.db (SQLite database)
  3. Confirms: "5 recipes saved to your collection"
```

### Recipe Database Features:

**Save Recipes**
- Automatically extracts: name, description, prep time, ingredients, source
- Prevents duplicate recipe names
- Tracks creation and update timestamps

**Rate & Track**
- Rate recipes 1-5 stars (⭐⭐⭐⭐⭐)
- Mark recipes as "served" to track usage
- View statistics: average rating, most-used recipes, average prep time

**Search & Filter**
- Find recipes by name or description
- Filter by minimum rating or maximum prep time
- View top-rated recipes
- Find recipes you haven't made recently

**Use in Planning**
- Pull from your saved collection when creating plans
- Reuse favorite recipes
- Build plans around highly-rated recipes

### Example Workflow:

```
You: "Save Monday's pasta recipe"
Agent: Calls save_recipe("Spaghetti Carbonara", ...)
Result: Recipe saved with 0 stars initially

You: "I made it and loved it!"
Agent: Calls rate_recipe("Spaghetti Carbonara", 5)
       Calls mark_served("Spaghetti Carbonara")
Result: ⭐⭐⭐⭐⭐ rating and marked as served on Nov 24

You: "Show me my top recipes under 20 minutes"
Agent: Calls get_saved_recipes(min_rating=4, max_prep_time=20)
Result: Returns your fastest, highest-rated recipes
```

For detailed documentation, see [RECIPE_DATABASE.md](RECIPE_DATABASE.md).

## 🧪 Testing

The agent and tools are fully tested:

```bash
pytest tests/test_tools.py -v
```

Tests verify:
- **Session Memory**: Plan storage, retrieval, interaction tracking, reset
- **Recipe Database**: Save, search, rate, mark served, delete, statistics (11 tests)
- **Preferences**: Loading and constraint checking
- **Grocery Lists**: Empty plans, ingredient consolidation, aisle organization
- **Ingredients**: Parsing quantities, units, fractions, and ranges

**Test Results**: 23 of 24 tests passing ✅
(1 pre-existing test failure in constraint checking)

## 🔄 Next Steps (Milestones 5+)

1. **Recipe Search API** (Future)
   - Integrate with Spoonacular or Edamam API
   - Import recipes from online
   - Filter by cuisine, dietary restrictions

2. **Recipe Analytics** (Future)
   - Integrate recipe API (Spoonacular, Edamam)
   - Filter by prep time, calories, allergies
   - Return top matches

3. **Web UI + Feedback** (Future)
   - Streamlit or Flask frontend
   - Save ratings → improve future plans
   - Weekly email delivery

## 💡 Tips

- **Allergies**: Always list in `preferences.json` - the agent treats these as absolute must-nots
- **Dislikes**: The agent checks these but can be overridden in conversation
- **Prep Time**: Average calculated across the week
- **Variety**: Encourage the agent to avoid repetition
- **Session Memory**: Use "new" command to start fresh, or just close and rerun the program

## 🐛 Debugging

If the agent seems stuck:
- Check `.env` has your valid API key
- Run `pytest tests/ -v` to verify tools work
- Look at tool calls printed in console (shown as `[Agent] Calling tool: ...`)
- Try a simpler request like "Quick meal ideas for Monday"
- Use "new" command to clear session memory if needed

Enjoy! 🎉

