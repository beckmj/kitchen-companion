# Meal Planner Agent - Architecture Overview

## What You Have

A working **agentic meal planning system** with:

✅ Claude 3.5 Haiku integration  
✅ Tool calling (preferences, constraints, feedback)  
✅ Structured JSON output (Pydantic models)  
✅ Unit tests for core logic  
✅ Customizable family preferences  
✅ Chat CLI interface  

## System Architecture

```
User Request
     ↓
Agent Loop (agent.py)
     ├─ Call Claude Haiku
     ├─ Detect tool_use stop_reason
     ├─ Execute tools (tools.py)
     ├─ Feed results back to Claude
     └─ Repeat until end_turn
     ↓
Structured Output (JSON)
```

## Tools Available to Agent

1. **get_family_preferences()**
   - Returns: dietary restrictions, allergies, dislikes, prep time
   - Used by: Agent to understand constraints

2. **check_constraints(plan)**
   - Validates meal plan against family constraints
   - Checks: allergies, dislikes, prep time
   - Returns: {valid, issues}

3. **save_feedback(meal_name, rating)**
   - Saves 1-5 star ratings on meals
   - Stored in `data/feedback.json`
   - Future versions will use this to improve recommendations

## Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| Claude 3.5 Haiku | Fast, cheap, good for structured output |
| Tool calling, not prompt injection | More reliable, easier to test/debug |
| Pydantic models | Type-safe, validates API responses |
| Allergies as hard constraints in code | Never want an allergic reaction! |
| Dislikes as fuzzy matching | More forgiving, but caught by agent |
| SQLite-free initially | JSON files sufficient for MVP |
| Chat CLI not web UI yet | Faster to iterate, easier to debug |

## How the Agent Loop Works

```python
# Simplified from agent.py

for iteration in range(max_iterations):
    response = client.messages.create(
        model="claude-3-5-haiku-20241022",
        tools=TOOLS,  # get_family_preferences, check_constraints, save_feedback
        messages=conversation_history
    )
    
    if response.stop_reason == "end_turn":
        # Agent is done—extract and return response
        return extract_text(response.content)
    
    elif response.stop_reason == "tool_use":
        # Agent called a tool—execute it
        for tool_call in response.content:
            if tool_call.type == "tool_use":
                result = execute_tool(tool_call.name, tool_call.input)
                # Add result back to conversation
                conversation_history.append(result)
```

## Testing Strategy

- **Unit tests** (`tests/test_tools.py`): Constraint checker logic
- **No E2E tests yet**: Would need API calls, harder to mock
- **Manual testing**: Try `demo.py` or interactive mode

## What's NOT Included Yet

- Grocery list generation (Milestone 2)
- Recipe search API integration (Milestone 3)
- Web UI (Milestone 4)
- Database/persistent storage (uses JSON for now)
- Weekly scheduling/delivery
- Nutritional analysis
- Cost calculation

## To Add a New Tool

1. Implement the function in `tools.py`
2. Add it to `TOOLS` list in `agent.py` with schema
3. Add a case in `process_tool_call()` to call it
4. Write a test in `tests/test_tools.py`
5. Update the system prompt to explain when Claude should use it

## Common Gotchas

- **Allergies in JSON**: Use lowercase, exact names (e.g., "peanuts" not "peanut")
- **Prep time calculation**: Averaged across 7 days, not per meal
- **Claude token limits**: Haiku supports 200k context—plenty for most conversations
- **Tool schema validation**: Anthropic SDK validates inputs against schema; mismatch = error
- **Singular/Plural**: Dislikes checker handles "mushrooms" vs "mushroom"

## Performance Notes

- **Typical agent run**: 2-3 tool calls, ~5-10 seconds with API latency
- **Cost**: Haiku ~$0.80/M input tokens, $0.24/M output tokens (very cheap)
- **Optimization opportunity**: Cache family preferences between requests

---

**You're ready to build Milestone 2!**  
Next: Add `build_grocery_list()` tool to parse meals → extract ingredients.
