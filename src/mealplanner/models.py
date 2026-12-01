"""Data models for meal planning."""

from pydantic import BaseModel
from datetime import date


class Meal(BaseModel):
    """A single meal."""
    name: str
    description: str
    prep_time_minutes: int
    calories: int | None = None


class DayPlan(BaseModel):
    """Meals for a single day."""
    day_of_week: str
    breakfast: Meal
    lunch: Meal
    dinner: Meal


class WeekPlan(BaseModel):
    """A complete week meal plan."""
    start_date: str
    days: list[DayPlan]
    notes: str


class FamilyPreferences(BaseModel):
    """Family preferences and constraints."""
    family_size: int
    dietary_restrictions: list[str] = []
    allergies: list[str] = []
    dislikes: list[str] = []
    max_prep_time_minutes: int = 45
    pantry_staples: list[str] = []


class GroceryItem(BaseModel):
    """An item for the grocery list."""
    name: str
    quantity: float
    unit: str
    aisle: str | None = None


class GroceryList(BaseModel):
    """A complete grocery list."""
    items: list[GroceryItem]
    grouped_by_aisle: dict[str, list[GroceryItem]] | None = None
