"""Recipe manager agent - handles recipe operations (save, rate, search, etc.)."""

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

from mealplanner.database import RecipeDatabase

recipe_db = RecipeDatabase()


# Recipe management tools only
RECIPE_MANAGER_TOOLS = [
    {
        "name": "save_recipe",
        "description": "Save a new recipe to the persistent recipe database.",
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
                    "description": "Recipe source (URL or 'Manual entry')"
                }
            },
            "required": ["name", "description", "prep_time_minutes", "ingredients", "source"]
        }
    },
    {
        "name": "get_saved_recipes",
        "description": "Search and retrieve saved recipes from the database with optional filtering by rating, prep time, or search term.",
        "input_schema": {
            "type": "object",
            "properties": {
                "search_term": {
                    "type": "string",
                    "description": "Search by recipe name or description"
                },
                "min_rating": {
                    "type": "integer",
                    "description": "Minimum rating (0-5)"
                },
                "max_prep_time": {
                    "type": "integer",
                    "description": "Maximum prep time in minutes"
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of results to return (default 10)"
                }
            },
            "required": []
        }
    },
    {
        "name": "rate_recipe",
        "description": "Rate a saved recipe with a star rating (0-5, where 0 unrates the recipe).",
        "input_schema": {
            "type": "object",
            "properties": {
                "recipe_name": {
                    "type": "string",
                    "description": "Name of the recipe that was served"
                },
                "rating": {
                    "type": "integer",
                    "description": "Rating from 0-5 stars"
                }
            },
            "required": ["recipe_name", "rating"]
        }
    },
    {
        "name": "mark_served",
        "description": "Mark a recipe as served today (tracks when it was last prepared).",
        "input_schema": {
            "type": "object",
            "properties": {
                "recipe_name": {
                    "type": "string",
                    "description": "Name of the recipe that was served"
                }
            },
            "required": ["recipe_name"]
        }
    },
    {
        "name": "recipe_stats",
        "description": "Get statistics about your saved recipe collection including total count, average rating, and average prep time.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "delete_recipe",
        "description": "Delete a recipe from the database permanently.",
        "input_schema": {
            "type": "object",
            "properties": {
                "recipe_name": {
                    "type": "string",
                    "description": "Name of the recipe to delete"
                }
            },
            "required": ["recipe_name"]
        }
    }
]


def process_recipe_manager_tool_call(tool_name: str, tool_input: dict) -> str:
    """Execute recipe management tool and return result as JSON string."""
    
    if tool_name == "save_recipe":
        result = recipe_db.save_recipe(
            tool_input.get("name", ""),
            tool_input.get("description", ""),
            tool_input.get("prep_time_minutes", 0),
            tool_input.get("ingredients", []),
            tool_input.get("source", "")
        )
    elif tool_name == "get_saved_recipes":
        result = recipe_db.get_saved_recipes(
            search_term=tool_input.get("search_term"),
            min_rating=tool_input.get("min_rating", 0),
            max_prep_time=tool_input.get("max_prep_time"),
            limit=tool_input.get("limit", 10)
        )
    elif tool_name == "rate_recipe":
        result = recipe_db.rate_recipe(
            tool_input.get("recipe_name", ""),
            tool_input.get("rating", 0)
        )
    elif tool_name == "mark_served":
        result = recipe_db.mark_served(
            tool_input.get("recipe_name", "")
        )
    elif tool_name == "recipe_stats":
        result = recipe_db.get_recipe_stats()
    elif tool_name == "delete_recipe":
        result = recipe_db.delete_recipe(
            tool_input.get("recipe_name", "")
        )
    else:
        result = {"error": f"Unknown tool: {tool_name}"}
    
    return json.dumps(result)


def run_recipe_manager_agent(user_message: str) -> str:
    """
    Run the recipe manager agent.
    Handles recipe operations: save, search, rate, track, and manage recipes.
    """
    
    system_prompt = """You are a recipe manager assistant. Your job is to help users manage their recipe collection.

You can:
- Save new recipes to the database
- Search for recipes by name, rating, or prep time
- Rate recipes they've cooked (1-5 stars)
- Mark recipes as served to track when they were last made
- Delete recipes they no longer want
- View statistics about their recipe collection

Always be helpful and confirm actions. If a recipe doesn't exist, let the user know and suggest alternatives."""
    
    messages = [{"role": "user", "content": user_message}]
    
    # Agentic loop
    while True:
        response = client.messages.create(
            model="claude-sonnet-5-5",
            max_tokens=2048,
            system=system_prompt,
            tools=RECIPE_MANAGER_TOOLS,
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
            
            return final_response
        
        # Process tool calls
        if response.stop_reason == "tool_use":
            # Add assistant's response to messages
            messages.append({"role": "assistant", "content": response.content})
            
            # Process each tool call
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    result = process_recipe_manager_tool_call(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result
                    })
            
            # Add tool results to messages
            messages.append({"role": "user", "content": tool_results})
        else:
            # Unexpected stop reason
            break
    
    return "Recipe manager conversation ended."
