# Session Memory Implementation

## Overview

**Milestone 3** implements temporary session memory that allows the agent to maintain conversation context within a single session. This solves the problem where users had to regenerate entire meal plans when requesting modifications.

## Saved Current Plan

Ask the agent to mark a plan as current to save it in `data/recipes.db`.
Only one current plan is stored; explicitly marking another plan as current
replaces it. Ask to see the current meal plan to retrieve it in a later
session. Editing a session draft does not overwrite the saved plan unless you
explicitly request it. Starting a new chat clears session memory but leaves
the saved current plan intact.

Marking a plan as current automatically generates the grocery list, which is
stored separately from the plan (tables grocery_list_items and
grocery_list_meta). Replacing the current plan regenerates only the plan-derived
items; items you added manually are kept. If ingredient details are missing, the list may be empty
or incomplete and includes a warning. A generation or save failure leaves the
previous current plan and its grocery list unchanged.
Grocery aisles are assigned by a small single-shot classifier model
(`agents/ingredient_classifier_agent.py`, default `claude-haiku-4-5`, override
with `MEALPLANNER_CLASSIFIER_MODEL`). It chooses only from the categories in
`data/grocery_items.json`. It also returns a normalized shopping name (for
example "garlic cloves" and "minced garlic" both become "garlic"), and items
with the same normalized name and unit are merged into one line. Results are
cached per ingredient name in the
`ingredient_categories` table of `recipes.db`, so only new ingredients cost an
API call. If the classifier is unavailable, uncached items go under "Other"
with a warning, and marking the plan current still succeeds. To correct a
category, edit or delete that row in `ingredient_categories`. Lists have no
cost estimates.

The desktop app's Current Plan tab shows the saved meals and grocery list
without calling the agent. The grocery list is always visible, even with no
current plan. Use the add form to add non-plan ingredients (name, quantity,
unit); they are classified into an aisle like plan ingredients (falling back
to "Other") and identical unchecked manual items are merged. Any item can be
checked or removed; checkbox state persists across restarts, and removed plan
items return when a plan is marked current again. The agent can also use the
get_grocery_list and dd_grocery_item tools. Grocery lists embedded in older
saved plans are migrated automatically.

## What Changed

### 1. SessionMemory Class (`agent.py`)

A new class manages in-memory session state:

```python
class SessionMemory:
    """Manages session state and memory for the agent."""
    
    - current_plan: Stores the generated meal plan
    - conversation_history: Maintains full conversation thread
    - interaction_count: Tracks number of user interactions
    
    Methods:
    - set_plan(plan) / get_plan(): Store and retrieve meal plan
    - has_plan(): Check if plan exists
    - add_to_history(role, content): Track conversation
    - increment_interaction(): Count interactions
    - reset(): Clear all state for new plan
    - get_plan_summary(): Brief summary for context
```

### 2. Session Memory Tools

Two new agent tools enable memory management:

#### `save_meal_plan`
- **Purpose**: Store the generated meal plan to session memory
- **Called by Agent**: After successfully creating a plan
- **Input**: The complete meal plan dict
- **Output**: Confirmation + plan summary

#### `get_meal_plan`
- **Purpose**: Retrieve the previously saved plan from memory
- **Called by Agent**: When user asks to modify existing plan
- **Input**: None (retrieves from session context)
- **Output**: Full meal plan dict or error if no plan exists

### 3. Enhanced Agent Loop (`run_agent`)

The agent now:

1. **Checks for existing plan** at start of each turn
2. **Augments system prompt** with plan context if one exists:
   ```
   "You have a previous meal plan in session memory:
    Monday: Pasta
    Tuesday: Chicken Stir Fry
    ...
    
    If the user asks to modify the plan (e.g., 'swap Monday for something else'),
    call get_meal_plan() to retrieve the full plan, make modifications, 
    then save it back with save_meal_plan()."
   ```

3. **Maintains conversation history** across multiple run_agent() calls
4. **Persists history to global session** after each turn

An unfinished turn is not added to conversation history if an API or tool
call fails. Tool actions that already completed are not undone, so check their
results before retrying. Signed thinking blocks are retained unmodified during
tool calls, but not replayed in later turns.

### 4. Interactive Session Commands

The main() loop now accepts commands:

```
You: "Create a 5-day meal plan"
Agent: [Creates plan, saves to memory, shows summary]

You: "Make Monday vegan"
Agent: [Retrieves plan, modifies only Monday, saves]

You: "What about fish instead of chicken on Tuesday?"
Agent: [Retrieves plan, makes change, saves]

You: "new"
Agent: [Clears session memory for fresh start]

You: "exit"
Agent: [Quits]
```

## Usage Pattern

### First Interaction
```
User: "Create a 5-day meal plan for my family"
Agent:
  1. Calls get_family_preferences()
  2. Generates plan
  3. Calls save_meal_plan() → stored in memory
  4. Returns summary
```

### Subsequent Interactions
```
User: "Make Monday vegan"
Agent:
  1. Calls get_meal_plan() → retrieves stored plan
  2. References existing plan in context
  3. Modifies only Monday to be vegan
  4. Calls save_meal_plan() → updates in memory
  5. Returns updated plan
```

### New Session
```
User: "new"
Agent: Clears session memory via reset_session_memory()

User: "Create a different meal plan"
Agent: Starts fresh, no context from previous plan
```

## Technical Details

### Global Session State
```python
# Module-level global
_session_memory = SessionMemory()

def get_session_memory() -> SessionMemory:
    """Get the current session's memory."""
    return _session_memory

def reset_session_memory() -> None:
    """Reset session memory for a new plan."""
    global _session_memory
    _session_memory = SessionMemory()
```

### Session Persistence Within Run
- Session memory persists across multiple `run_agent()` calls within the same program execution
- Each `run_agent()` call increments interaction counter
- Conversation history accumulates across turns
- Meal plan is updated when `save_meal_plan` tool is called

### Session Clearing
- Calling `reset_session_memory()` clears all state
- Used by "new" command in interactive mode
- Useful when starting a completely different meal plan

## Testing

6 new unit tests verify session memory functionality:

1. `test_session_memory_creation` - SessionMemory object creation
2. `test_session_memory_plan_operations` - set/get/has plan operations
3. `test_session_memory_conversation_history` - history tracking
4. `test_session_memory_interactions` - interaction counting
5. `test_session_memory_reset` - reset clears all state
6. `test_global_session_memory` - global session access

All tests pass ✓

## Limitations & Future Work

### Current Limitations
- **Session scope**: Temporary only (cleared on program exit)
- **Single session**: Only one session per program instance
- **No persistence**: Lost when program ends
- **In-memory only**: No database backing

### Future Enhancements (Milestone 4+)
- **Persistent storage**: Save sessions to SQLite/PostgreSQL
- **Session resume**: Reload conversations across restarts
- **Multi-user**: Support multiple concurrent sessions
- **Session history**: Browse/archive past planning sessions
- **Partial modifications**: Smart diffing to show what changed
- **Export/import**: Save plans as JSON files

## Comparison: Before vs After

### Before (Milestone 2)
```
User: "Create a 5-day meal plan"
Agent: [Generates full plan]

User: "Make Monday vegan"
Agent: "Let me create a new plan..."
       [Regenerates entire 5-day plan from scratch]
       [Previous plan is lost]
```

### After (Milestone 3)
```
User: "Create a 5-day meal plan"
Agent: [Generates plan] → saves to memory

User: "Make Monday vegan"
Agent: [Retrieves plan from memory]
       [Modifies only Monday]
       [Saves changes]
       [Previous plan structure maintained]
```

## Implementation Files

| File | Changes |
|------|---------|
| `src/mealplanner/agent.py` | Added SessionMemory class, session tools, enhanced run_agent(), updated main() |
| `tests/test_tools.py` | Added 6 session memory tests |
| `GETTING_STARTED.md` | Added session memory documentation |

## Example Conversation

```
🍽️  Welcome to the Meal Planner Agent!
==================================================
Ask me to create a weekly meal plan for your family.
Type 'new' to start a fresh session, or 'exit' to quit.

You: Create a 3-day meal plan focusing on Italian food
[Meal Planner] Processing your request...

Agent: I've created a 3-day Italian meal plan:
Monday: Spaghetti Carbonara
Tuesday: Risotto Milanese
Wednesday: Tiramisu (dessert-focused dinner)

Plan saved to session memory! You can now ask for modifications.

You: Actually, make Wednesday pasta instead
[Meal Planner] Processing your request...

Agent: Retrieved your meal plan from memory. Changing Wednesday...
Updated plan:
Monday: Spaghetti Carbonara
Tuesday: Risotto Milanese  
Wednesday: Fettuccine Alfredo

Changes saved to session memory!

You: new
✨ Session cleared. Ready for a new meal plan!

You: exit
Goodbye!
```

## Notes

- Session memory is **single-threaded** (fine for single-user CLI)
- Global `_session_memory` object is shared across all function calls
- Conversation history accumulates in memory (could grow large for very long sessions)
- Plan summary shows first 5 days max to keep context window reasonable
