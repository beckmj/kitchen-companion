"""Meal planning agent - handles meal plan creation and refinement."""

import os
import sys
import json
from pathlib import Path
from anthropic import Anthropic
from dotenv import load_dotenv

# Enable UTF-8 output on Windows
if sys.platform == 'win32' and sys.stdout is not None:
    sys.stdout.reconfigure(encoding='utf-8')

load_dotenv()
client = Anthropic()

from mealplanner.tools import (
    get_family_preferences, check_constraints, save_feedback, 
    get_url_recipe, build_grocery_list
)
from mealplanner.database import RecipeDatabase

recipe_db = RecipeDatabase()


class MealPlanSessionMemory:
    """Manages session state for meal planning conversations."""
    
    def __init__(self):
        self.current_plan = None
        self.conversation_history = []
        self.interaction_count = 0
    
    def set_plan(self, plan: dict) -> None:
        """Store the current meal plan."""
        self.current_plan = plan
    
    def get_plan(self) -> dict:
        """Retrieve the current meal plan."""
        return self.current_plan or {}
    
    def has_plan(self) -> bool:
        """Check if a plan exists in session memory."""
        return self.current_plan is not None
    
    def add_to_history(self, role: str, content) -> None:
        """Add a message to the conversation history."""
        self.conversation_history.append({
            "role": role,
            "content": content
        })
    
    def get_history(self) -> list:
        """Get the full conversation history."""
        return self.conversation_history
    
    def increment_interaction(self) -> None:
        """Track the number of interactions in this session."""
        self.interaction_count += 1
    
    def get_interaction_count(self) -> int:
        """Get the number of interactions so far."""
        return self.interaction_count
    
    def reset(self) -> None:
        """Clear session memory for a new plan request."""
        self.current_plan = None
        self.conversation_history = []
        self.interaction_count = 0
    
    def get_plan_summary(self) -> str:
        """Get a brief summary of the current plan for context."""
        if not self.current_plan:
            return "No meal plan created yet."
        
        plan = self.current_plan
        days = plan.get("days", [])
        summary_lines = [f"Current meal plan ({len(days)} days):"]
        
        for day in days[:5]:
            day_name = day.get("day_of_week", "Unknown")
            dinner = day.get("dinner", {})
            if isinstance(dinner, dict):
                meal_name = dinner.get("name", "Unknown")
                summary_lines.append(f"  {day_name}: {meal_name}")
        
        if len(days) > 5:
            summary_lines.append(f"  ... and {len(days) - 5} more days")
        
        return "\n".join(summary_lines)


# Global session memory
_meal_plan_session = MealPlanSessionMemory()


def get_meal_plan_session() -> MealPlanSessionMemory:
    """Get the meal planning session."""
    return _meal_plan_session


def reset_meal_plan_session() -> None:
    """Reset meal planning session."""
    global _meal_plan_session
    _meal_plan_session = MealPlanSessionMemory()


# Meal planning tools only
MEAL_PLAN_TOOLS = [
    {
        "name": "get_family_preferences",
        "description": "Retrieve stored family dietary preferences, allergies, dislikes, and time constraints.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "check_constraints",
        "description": "Validate that a proposed meal plan respects family constraints (prep time, allergies, dislikes).",
        "input_schema": {
            "type": "object",
            "properties": {
                "plan": {
                    "type": "object",
                    "description": "The meal plan to validate (with days, each containing breakfast/lunch/dinner)"
                }
            },
            "required": ["plan"]
        }
    },
    {
        "name": "save_feedback",
        "description": "Save feedback on a meal for future improvements.",
        "input_schema": {
            "type": "object",
            "properties": {
                "meal_name": {"type": "string", "description": "Name of the meal"},
                "rating": {"type": "integer", "description": "Rating from 1-5 stars"}
            },
            "required": ["meal_name", "rating"]
        }
    },
    {
        "name": "get_url_recipe",
        "description": "Fetch and parse recipe details from a URL. Extracts name, description, prep time, and calorie information.",
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "The URL of the recipe page to fetch"
                }
            },
            "required": ["url"]
        }
    },
    {
        "name": "check_recipe_exists",
        "description": "Check if a recipe URL is already in the database before fetching it. Prevents redundant URL fetches.",
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Recipe URL to check"
                }
            },
            "required": ["url"]
        }
    },
    {
        "name": "get_saved_recipes_by_rating",
        "description": "Get saved recipes by minimum rating and days since last served. Use this to suggest recipes from your collection for meal planning.",
        "input_schema": {
            "type": "object",
            "properties": {
                "min_rating": {
                    "type": "integer",
                    "description": "Minimum rating (0-5), default 3"
                },
                "days_since_served": {
                    "type": "integer",
                    "description": "Only include recipes not served in this many days, default 30"
                }
            },
            "required": []
        }
    },
    {
        "name": "build_grocery_list",
        "description": "Extract ingredients from a meal plan and generate a consolidated grocery list organized by store aisle.",
        "input_schema": {
            "type": "object",
            "properties": {
                "plan": {
                    "type": "object",
                    "description": "The meal plan dict containing days with meals that have ingredients"
                }
            },
            "required": ["plan"]
        }
    },
    {
        "name": "save_meal_plan",
        "description": "Save the current meal plan to session memory for future reference and modifications.",
        "input_schema": {
            "type": "object",
            "properties": {
                "plan": {
                    "type": "object",
                    "description": "The meal plan to save to session memory"
                }
            },
            "required": ["plan"]
        }
    },
    {
        "name": "get_meal_plan",
        "description": "Retrieve the previously saved meal plan from session memory. Use this when the user asks to modify the existing plan.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "set_current_meal_plan",
        "description": "Persist the complete meal plan as the current plan and regenerate the plan part of the grocery list. This replaces any previous current plan and its plan ingredients; items the user added manually are kept. Use only when the user explicitly asks to mark or save a plan as current or explicitly asks to overwrite the current plan.",
        "input_schema": {
            "type": "object",
            "properties": {
                "plan": {
                    "type": "object",
                    "description": "Complete meal plan to make current"
                }
            },
            "required": ["plan"]
        }
    },
    {
        "name": "get_current_meal_plan",
        "description": "Retrieve the persisted current meal plan. It remains available after the session is reset or the application restarts.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "get_grocery_list",
        "description": "Retrieve the saved grocery list (plan ingredients and manually added items) grouped by aisle, including which items are checked off.",
        "input_schema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "add_grocery_item",
        "description": "Add an ingredient that is not part of the meal plan to the saved grocery list. Its aisle is classified automatically.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Item name, for example 'paper towels' or 'bananas'"},
                "quantity": {"type": "number", "description": "Quantity, default 1"},
                "unit": {"type": "string", "description": "Optional unit, for example 'lb' or 'box'"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "save_recipe",
        "description": "Save an individual recipe to the persistent recipe database. Called when a user accepts a meal plan and wants to save a recipe for future use.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Recipe name"
                },
                "description": {
                    "type": "string",
                    "description": "Recipe description"
                },
                "prep_time_minutes": {
                    "type": "integer",
                    "description": "Prep time in minutes"
                },
                "ingredients": {
                    "type": "array",
                    "description": "List of ingredients with quantity, unit, and name"
                },
                "source": {
                    "type": "string",
                    "description": "Recipe source (URL or 'Meal planner agent')"
                }
            },
            "required": ["name", "description", "prep_time_minutes", "ingredients", "source"]
        }
    }
]


def process_meal_plan_tool_call(tool_name: str, tool_input: dict) -> str:
    """Execute meal planning tool and return result as JSON string."""
    session = get_meal_plan_session()
    
    if tool_name == "get_family_preferences":
        result = get_family_preferences()
    elif tool_name == "check_constraints":
        result = check_constraints(tool_input.get("plan", {}))
    elif tool_name == "save_feedback":
        result = save_feedback(tool_input.get("meal_name", ""), tool_input.get("rating", 0))
    elif tool_name == "get_url_recipe":
        result = get_url_recipe(tool_input.get("url", ""))
    elif tool_name == "check_recipe_exists":
        result = recipe_db.get_recipe_by_url(tool_input.get("url", ""))
    elif tool_name == "get_saved_recipes_by_rating":
        result = recipe_db.get_recipes_by_rating_and_date(
            min_rating=tool_input.get("min_rating", 3),
            days_since_served=tool_input.get("days_since_served", 30)
        )
    elif tool_name == "build_grocery_list":
        result = build_grocery_list(tool_input.get("plan", {}), recipe_db.classify_ingredients)
    elif tool_name == "get_grocery_list":
        result = recipe_db.get_grocery_list()
    elif tool_name == "add_grocery_item":
        result = recipe_db.add_grocery_item(
            tool_input.get("name", ""), tool_input.get("quantity", 1), tool_input.get("unit", "")
        )
    elif tool_name == "save_meal_plan":
        plan = tool_input.get("plan", {})
        session.set_plan(plan)
        result = {
            "success": True,
            "message": "Meal plan saved to session memory",
            "summary": session.get_plan_summary()
        }
    elif tool_name == "get_meal_plan":
        plan = session.get_plan()
        if plan:
            result = {
                "success": True,
                "plan": plan,
                "message": "Retrieved meal plan from session memory"
            }
        else:
            result = {
                "success": False,
                "message": "No meal plan found in session memory"
            }
    elif tool_name == "set_current_meal_plan":
        plan = tool_input.get("plan")
        if not isinstance(plan, dict):
            result = {"success": False, "message": "A non-empty meal plan is required"}
        else:
            result = recipe_db.set_current_meal_plan(plan)
    elif tool_name == "get_current_meal_plan":
        result = recipe_db.get_current_meal_plan()
    elif tool_name == "save_recipe":
        result = recipe_db.save_recipe(
            tool_input.get("name", ""),
            tool_input.get("description", ""),
            tool_input.get("prep_time_minutes", 0),
            tool_input.get("ingredients", []),
            tool_input.get("source", "")
        )
    else:
        result = {"error": f"Unknown tool: {tool_name}"}
    
    return json.dumps(result)


def run_meal_plan_agent(user_message: str) -> str:
    """
    Run the meal planning agent.
    Maintains session memory across multiple interactions for plan refinement.
    """
    session = get_meal_plan_session()
    session.increment_interaction()
    
    # Load system prompt
    planner_path = Path(__file__).parent / "agent_planner.md"
    with open(planner_path) as f:
        base_system_prompt = f.read()
    
    # Build system prompt with context
    system_prompt = base_system_prompt
    if session.has_plan():
        system_prompt += f"\n\n## Current Session Context\n{session.get_plan_summary()}"
    
    history = session.get_history()
    turn_start = len(history)
    messages = [*history, {"role": "user", "content": user_message}]
    
    # Agentic loop
    while True:
        response = client.messages.create(
            model="claude-sonnet-5-5",
            max_tokens=4096,
            system=system_prompt,
            tools=MEAL_PLAN_TOOLS,
            messages=messages
        )
        
        # Check if we're done
        if response.stop_reason == "end_turn":
            # Extract final text response
            final_response = ""
            for block in response.content:
                if hasattr(block, "text"):
                    final_response = block.text
                    break
            
            messages.append({"role": "assistant", "content": final_response})
            for message in messages[turn_start:]:
                content = message["content"]
                if message["role"] == "assistant" and isinstance(content, list):
                    content = [
                        block for block in content
                        if getattr(block, "type", None) not in ("thinking", "redacted_thinking")
                    ]
                session.add_to_history(message["role"], content)
            return final_response
        
        # Process tool calls
        if response.stop_reason == "tool_use":
            # Add assistant's response (with tool calls) to history
            messages.append({"role": "assistant", "content": response.content})
            
            # Process each tool call
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    result = process_meal_plan_tool_call(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result
                    })
            
            # Add tool results to history
            messages.append({"role": "user", "content": tool_results})
        else:
            raise RuntimeError(f"Meal planning response stopped unexpectedly: {response.stop_reason}")
