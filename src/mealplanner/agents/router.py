"""CLI router to direct user input to the appropriate agent."""

import sys

def detect_intent(user_input: str) -> str:
    """
    Detect user intent from input and return 'meal_plan' or 'recipe_manager'.
    
    Recipe manager keywords: rate, save, search, find, show recipes, list recipes, 
                           delete, stats, how many, what recipes, my recipes, mark served
    Meal plan keywords: create, plan, generate, suggest, make, dinner plan, lunch plan,
                       this week, 5 day, weekly, adjust, modify, change, weekly menu
    """
    lower_input = user_input.lower()

    # Recipe manager keywords - check these first (more specific)
    recipe_keywords = [
        "mark served",
        "rate recipe", "rating",
        "save recipe",
        "search recipes", "find recipes",
        "show recipes", "list recipes", "listing",
        "delete recipe",
        "stats", "statistics",
        "how many recipes", "what recipes", "my recipes",
        "my favorite recipes"
    ]
    
    # Meal plan keywords
    meal_plan_keywords = [
        "dinner menu", "lunch menu", "weekly menu",
        "meal menu",
        "create", "creating",
        "generate", "generating",
        "dinner plan", "lunch plan", "breakfast plan",
        "suggest", "suggesting",
        "plan", "planning", "planned",
        "make", "making",
        "meal plan",
        "this week", "next week", "weekly",
        "5 day", "five day",
        "adjust", "adjusting", "modify", "modifying", "change", "changing",
        "refine", "refining",
        "revise", "revising"
    ]
    
    # Check for recipe manager keywords first (more specific)
    for keyword in recipe_keywords:
        if keyword in lower_input:
            return "recipe_manager"

    if "current" in lower_input and any(word in lower_input for word in ("plan", "menu")):
        return "meal_plan"
    
    # Check for meal plan keywords
    for keyword in meal_plan_keywords:
        if keyword in lower_input:
            return "meal_plan"
    
    # Fallback: check simpler keywords
    if any(word in lower_input for word in ["rate", "save", "search", "find", "mark", "delete", "my recipes"]):
        return "recipe_manager"
    
    if any(word in lower_input for word in ["plan", "menu", "dinner", "lunch", "week"]):
        return "meal_plan"
    
    # Default to meal planning
    return "meal_plan"


def route_to_agent(user_input: str):
    """
    Route user input to the appropriate agent.
    Returns the agent module name and function.
    """
    intent = detect_intent(user_input)
    
    if intent == "recipe_manager":
        from mealplanner.agents.recipe_manager_agent import run_recipe_manager_agent
        return run_recipe_manager_agent
    else:  # meal_plan
        from mealplanner.agents.meal_plan_agent import run_meal_plan_agent
        return run_meal_plan_agent


def print_intent_banner(intent: str) -> None:
    """Print a banner showing which agent is being used."""
    if intent == "recipe_manager":
        print("\n[Recipe Manager Mode]")
        print("-" * 50)
    else:
        print("\n[Meal Planning Mode]")
        print("-" * 50)


