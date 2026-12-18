# Tool calling cheat sheet: write `generate_reply_with_tools()`

Your second exercise, in [backend/app/llm.py](../backend/app/llm.py). The tests in
`tests/test_llm_tools.py` check each step with a scripted fake Claude.

## The idea

So far Claude only **talks**. With tools, Claude can also **ask us to do
something**: "save this lead", "give me the booking link". Claude never touches
the database. It sends a request; our code decides whether to run it and reports
back.

You tell Claude what tools exist by passing a `tools=[...]` list (already written:
`TOOL_DEFINITIONS` in `app/tools.py`). Each has a name, a description, and a JSON
schema for its arguments.

## One tool-using chat turn is several round trips

```
you  -> Claude : conversation + tools list
Claude -> you  : stop_reason="tool_use", content=[ThinkingBlock, ToolUseBlock(name, input, id)]
you run the tool yourself
you  -> Claude : the whole conversation + Claude's turn + a "tool_result" message
Claude -> you  : stop_reason="end_turn", content=[TextBlock("Thanks Sam, we'll call you!")]
```

So your function is a **loop**: call Claude, and if it says `tool_use`, run the
tools, send the results back, and call again. Stop when it says anything else.

## What each round looks like in code

**Claude's reply asks for a tool.** The blocks you care about:

```python
block.type == "tool_use"
block.id      # "toolu_01..."  you must echo this id back
block.name    # "capture_lead"
block.input   # {"visitor_name": "Sam", ...}   (already a dict)
```

**You send back two new messages** after the ones you had:

```python
{"role": "assistant", "content": response.content},   # Claude's turn, UNCHANGED
{"role": "user", "content": [                          # ALL tool results in one message
    {"type": "tool_result", "tool_use_id": block.id,
     "content": json.dumps(result), "is_error": False},
]},
```

## Things the tests check (and why)

| Rule | Why |
|---|---|
| Pass `response.content` back **unchanged**, thinking block included | The API checks the conversation hasn't been edited |
| Send **all** tool results in **one** user message | Splitting them teaches Claude to stop calling tools in parallel |
| A tool that fails becomes `is_error: True`, not a crash | Claude can read the message and recover ("ask for a valid phone number") |
| Don't change the caller's `messages` list | Copy it first |
| Stop after `max_steps` | A confused model must not loop forever (and forever costs money) |

## Hints (open one at a time)

<details><summary>Hint 1: shape of the function</summary>

```python
messages = list(messages)          # a copy
steps = []
for step_number in range(1, max_steps + 1):
    ...call Claude, time it, make an LLMStep...
    if response.stop_reason != "tool_use":
        return TurnResult(text, steps)
    ...run tools, extend messages...
return TurnResult(<polite fallback text>, steps)
```
</details>

<details><summary>Hint 2: running the tools</summary>

```python
results = []
for block in response.content:
    if block.type != "tool_use":
        continue
    call = ToolCall(id=block.id, name=block.name, arguments=block.input)
    try:
        call.result = await run_tool(block.name, block.input)
        content, is_error = json.dumps(call.result), False
    except Exception as exc:
        call.error = str(exc)
        content, is_error = call.error, True
    step.tool_calls.append(call)
    results.append({"type": "tool_result", "tool_use_id": block.id,
                    "content": content, "is_error": is_error})
```
</details>

## Run it

```bash
cd backend
uv run pytest tests/test_llm_tools.py -v   # 7 xfailed now; aim for 7 xpassed
```

Then turn it on for real: set `ENABLE_TOOLS=true` in `.env`, restart the server,
open http://localhost:8000/dev, and say "Hi, I'm Sam, sam@example.com, please
call me about a cleaning". The X-Ray panel shows the tool call and its arguments,
and your terminal prints the lead alert.
