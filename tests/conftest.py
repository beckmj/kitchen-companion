import pytest

from mealplanner.agents import ingredient_classifier_agent


@pytest.fixture(autouse=True)
def offline_classifier(monkeypatch):
    """Keep tests from creating a real Anthropic client for ingredient categories."""
    def unavailable(*args, **kwargs):
        raise RuntimeError("Anthropic client disabled in tests")

    monkeypatch.setattr(ingredient_classifier_agent, "Anthropic", unavailable)
