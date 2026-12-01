"""Paths for user data shared by the CLI and desktop application."""

import os
from pathlib import Path


def data_directory() -> Path:
    override = os.environ.get("MEALPLANNER_DATA_DIR")
    if override:
        return Path(override)
    return Path(__file__).parent.parent.parent / "data"
