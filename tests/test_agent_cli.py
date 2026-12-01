from mealplanner import agent


def test_main_handles_reset_message_and_exit(monkeypatch, capsys):
    messages = iter(["new", "Plan dinner", "exit"])
    agent_calls = []
    reset_calls = []

    monkeypatch.setattr("builtins.input", lambda _prompt: next(messages))
    monkeypatch.setattr(agent, "run_agent", lambda message: agent_calls.append(message) or "Done")
    monkeypatch.setattr(agent, "reset_session_memory", lambda: reset_calls.append(True))

    agent.main()

    output = capsys.readouterr().out
    assert reset_calls == [True]
    assert agent_calls == ["Plan dinner"]
    assert "Session reset." in output
    assert "Agent: Done" in output
    assert "Goodbye!" in output
