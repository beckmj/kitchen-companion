"""Main meal planning agent - compatibility wrapper for routing.

This module provides backward compatibility by routing to the appropriate
specialized agent (meal plan or recipe manager) based on user intent.
"""

import os
import sys
from pathlib import Path
from anthropic import APIError
from dotenv import load_dotenv

# Enable UTF-8 output on Windows
if sys.platform == 'win32' and sys.stdout is not None:
    sys.stdout.reconfigure(encoding='utf-8')

load_dotenv()

# Import the router
from mealplanner.agents.router import route_to_agent, detect_intent
from mealplanner.agents.meal_plan_agent import (
    get_meal_plan_session, reset_meal_plan_session, MealPlanSessionMemory
)
from mealplanner.database import RecipeDatabase

recipe_db = RecipeDatabase()


# Keep SessionMemory for backward compatibility
class SessionMemory(MealPlanSessionMemory):
    """Backward compatibility wrapper for MealPlanSessionMemory."""
    pass


def get_session_memory() -> SessionMemory:
    """Get the current session's memory for meal planning."""
    return get_meal_plan_session()


def reset_session_memory() -> None:
    """Reset meal planning session memory."""
    reset_meal_plan_session()


def run_agent(user_message: str) -> str:
    """
    Main entry point that routes to the appropriate agent.
    
    - Meal planning queries → meal_plan_agent (maintains session memory)
    - Recipe operations → recipe_manager_agent
    
    Args:
        user_message: User's input text
        
    Returns:
        Agent response as string
    """
    agent_function = route_to_agent(user_message)
    return agent_function(user_message)


def main() -> None:
    """Run the interactive meal planner chat."""
    print("Meal Planner Agent")
    print("Type 'new' to start a fresh session or 'exit' to quit.")

    while True:
        try:
            user_message = input("You: ").strip()
        except EOFError:
            print()
            break

        if not user_message:
            continue
        if user_message.lower() in {"exit", "quit"}:
            print("Goodbye!")
            break
        if user_message.lower() == "new":
            reset_session_memory()
            print("Session reset.")
            continue

        try:
            print(f"Agent: {run_agent(user_message)}\n")
        except (APIError, RuntimeError) as exc:
            print(f"Could not complete the request: {exc}", file=sys.stderr)
            print("Some requested actions may have completed; check before retrying.", file=sys.stderr)


if __name__ == "__main__":
    main()
