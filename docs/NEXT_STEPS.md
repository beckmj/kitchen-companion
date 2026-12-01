# Next Steps - Your Meal Planner Roadmap

## 🎯 Immediate: Try It Out

1. **Add your API key** to `.env`:
   ```
   ANTHROPIC_API_KEY=sk-ant-...
   ```
   (Get one free at https://console.anthropic.com)

2. **Run the demo**:
   ```powershell
   .\.venv\Scripts\python.exe demo.py
   ```

3. **Or start interactive mode**:
   ```powershell
   .\.venv\Scripts\python.exe -m mealplanner.agent
   ```

4. **Example prompts**:
   - "Create a 7-day meal plan for my family"
   - "Plan meals for next week that avoid mushrooms"
   - "What quick dinners would work for us?"

## 📊 Milestone 2: Grocery List (Next Priority)

**Goal**: Extract ingredients from meals → generate a shopping list

**Add to `tools.py`**:
```python
def build_grocery_list(plan_dict: dict) -> dict:
    """
    Extract ingredients from meals and build a grocery list.
    Returns:
    {
      "items": [
        {"name": "chicken breast", "qty": 2, "unit": "lbs", "aisle": "meat"},
        ...
      ]
    }
    """
    # Parse meal descriptions to extract ingredients
    # Group by aisle (Produce, Meat, Dairy, etc.)
```

**Add to agent.py**:
- Include `build_grocery_list` in TOOLS list
- System prompt: "Call this tool to generate the grocery list from the final plan"

**Update demo.py** to show grocery list alongside meal plan

**Test**: Write test in `tests/test_tools.py` to verify ingredient extraction

## 🔎 Milestone 3: Recipe Search (Enhancement)

**Goal**: Let Claude choose from real recipes, not make them up

**Options**:
1. **Spoonacular API** (easiest, free tier available)
   - Search by diet/restrictions
   - Get exact ingredients & prep time
   - License check for each recipe

2. **Local recipe JSON** (simplest)
   - Create `data/recipes.json` with 100+ recipes
   - Search by cuisine/ingredients
   - No API calls needed

**Add tool**:
```python
def search_recipes(query: str, filters: dict) -> dict:
    """
    Find recipes matching query and filters.
    filters = {"prep_time_max": 45, "servings": 4, "allergies": [...]}
    Returns: list of recipes with ingredients
    """
```

## 🌐 Milestone 4: Web UI (Later)

**Simple web interface** using Streamlit (easiest):

```python
# new file: web_ui.py
import streamlit as st
from mealplanner.agent import run_agent

st.title("🍽️ Weekly Meal Planner")

st.sidebar.header("Your Preferences")
family_size = st.sidebar.number_input("Family size", 1, 10, 4)
allergies = st.sidebar.multiselect("Allergies", ["peanuts", "shellfish", ...])

if st.button("Generate Meal Plan"):
    plan = run_agent("Create a weekly meal plan...")
    st.json(plan)
    st.download_button("Download as JSON", plan)
```

Then run: `streamlit run web_ui.py`

## 🏗️ Future Enhancements

- **Nutritional analysis**: Use USDA database to calculate calories/macros
- **Weekly emails**: Send plan + grocery list automatically
- **Meal ratings**: Learn from feedback, avoid meals you didn't like
- **Leftover reuse**: Create meals that reuse ingredients
- **Seasonal focus**: Prioritize in-season produce
- **Cultural variety**: Rotate cuisines throughout month
- **Batch cooking**: Identify meals that can be prepped ahead

## 📚 Key Files to Understand

| File | Purpose | When You'll Edit It |
|------|---------|-------------------|
| [agent.py](/c:/Users/gregb/Projects/meal-planner/src/mealplanner/agent.py) | Agentic loop | Adding new tools |
| [tools.py](/c:/Users/gregb/Projects/meal-planner/src/mealplanner/tools.py) | Tool implementations | Adding grocery list, recipe search |
| [models.py](/c:/Users/gregb/Projects/meal-planner/src/mealplanner/models.py) | Data structures | Adding new fields (e.g., nutrition) |
| [preferences.json](/c:/Users/gregb/Projects/meal-planner/data/preferences.json) | Your settings | Customizing for your family |

## 🧪 Testing Checklist

Before each milestone, verify:
- ✅ All existing tests still pass: `pytest tests/ -v`
- ✅ New tool is called by agent correctly
- ✅ Tool output matches expected schema
- ✅ Agent loop terminates (doesn't get stuck)
- ✅ No hardcoded API keys in code

## 💡 Pro Tips

1. **Test tools independently** before adding to agent:
   ```python
   from mealplanner.tools import build_grocery_list
   result = build_grocery_list({...})
   print(result)
   ```

2. **Use Claude's API console** to debug tool schemas:
   - If a tool call fails, Claude will explain why

3. **Keep preferences.json updated**:
   - Add new allergies/dislikes there, not in code
   - Easier for end users to customize

4. **Log tool calls for debugging**:
   - Already done in `agent.py` as `[Agent] Calling tool: ...`

5. **Start with simple, then iterate**:
   - Milestone 2 (grocery list) is small but adds huge value
   - Don't jump to web UI until core logic is solid

## 📞 Getting Help

- Read [ARCHITECTURE.md](/c:/Users/gregb/Projects/meal-planner/ARCHITECTURE.md) for how the agent works
- Read [GETTING_STARTED.md](/c:/Users/gregb/Projects/meal-planner/GETTING_STARTED.md) for setup help
- Check test examples in [tests/test_tools.py](/c:/Users/gregb/Projects/meal-planner/tests/test_tools.py)

---

**Ready to build Milestone 2?** Ask me to help you add the grocery list tool! 🛒
