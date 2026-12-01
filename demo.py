"""Quick test of the meal planner agents (router-based)."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from mealplanner.agents.router import route_to_agent, print_intent_banner, detect_intent

if not os.getenv("ANTHROPIC_API_KEY"):
    print("❌ Error: ANTHROPIC_API_KEY not set in .env")
    print("Please add your API key to .env file.")
    sys.exit(1)

print("🍽️  Meal Planner Agent System")
print("=" * 50)

# Test the agent with a simple request
user_message = "Please create a 5-day varied dinner plan for my family of 4.  One night should have pancakes for dinner. Include these recipes: https://smittenkitchen.com/2008/09/eggs-in-tomato-sauce-contest-winners/, https://smittenkitchen.com/2025/11/crunchy-brown-butter-baked-carrots/"

# Detect intent and route
intent = detect_intent(user_message)
print_intent_banner(intent)
agent_function = route_to_agent(user_message)

# Run the appropriate agent
response = agent_function(user_message)

print("\nAgent Response:")
print("-" * 50)
print(response)
