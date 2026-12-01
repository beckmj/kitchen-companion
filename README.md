# Meal Planner Agent

A Python-based agentic application to help families create personalized weekly meal plans, manage their favorite recipes, and build a grocery list.

## Features

- **Claude Sonnet Integration**: Uses Claude Sonnet for fast, cost-effective meal planning
- **Tool Calling**: Agent can retrieve preferences, validate plans, and save feedback
- **Constraint Checking**: Respects allergies, dislikes, and prep time
- **Interactive CLI**: Chat interface for easy meal planning
- **Web UI**: Chat, organize recipes, or build a grocery list
- **Recipe Management**: Provide a URL of a recipe to add it to your recipe list.  The ingredients and general description will be saved, but the method is intentionally **NOT** saved so that recipe authors continue to get page views.

## Setup

```bash
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Configuration

Create a `.env` file with your Anthropic API key:
```
ANTHROPIC_API_KEY=your-key-here
```

Customize family preferences in `data/preferences.json`.

## Usage

```bash
.\.venv\Scripts\python.exe -m mealplanner.agent
```

Then ask the agent to create a meal plan!

## Project Structure

```
meal-planner/
  src/mealplanner/
    models.py         # Pydantic data models
    tools.py          # Tool implementations
    agent.py          # Main agent loop
  data/
    preferences.json  # Family preferences
    feedback.json     # Meal ratings (auto-generated)
  tests/
  .env              # API key (never commit)
  requirements.txt  # Dependencies
```

## Milestones

- [x] Milestone 1: Basic agent with structured output
- [x] Milestone 2: Grocery list generation
- [x] Milestone 3: Recipe storage & advanced constraints
- [ ] Milestone 4: Web hosting
