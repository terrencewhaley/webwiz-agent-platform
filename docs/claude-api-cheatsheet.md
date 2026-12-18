# Claude API cheat sheet: write `generate_reply()`

Your job: fill in `generate_reply()` in [backend/app/llm.py](../backend/app/llm.py).
It asks Claude to answer one visitor message and reports how much that cost.

## The idea in one minute

Claude's API is a single HTTP call: **you send text in, you get text back**. The
Python library (`anthropic`) wraps that call so you don't write HTTP yourself.
Think `fetch()` with nicer types.

Claude remembers **nothing** between calls. Every request must carry the whole
conversation so far. Your server will keep that list and send it each time.

## What you send

```python
response = await client.messages.create(
    model="claude-opus-5-5",     # which Claude (a setting, so we can change it)
    max_tokens=16000,            # ceiling on the reply length; you only pay for what's used
    system="You are a receptionist...",   # standing instructions (its own field)
    messages=[                   # the conversation so far, oldest first
        {"role": "user", "content": "Are you open Saturday?"},
    ],
)
```

- `system` is **not** a message. It's a separate argument.
- `messages` alternate `"user"` and `"assistant"`, starting with `"user"`.
- It's `await` because we use the async client (so one slow reply doesn't block other visitors).

## What you get back

`response` is an object, not a string. The parts you need:

| Field | What it is |
|---|---|
| `response.content` | A **list of blocks**. Each block has a `.type`. |
| `response.usage.input_tokens` / `.output_tokens` | What this call cost, in tokens |
| `response.stop_reason` | Why Claude stopped: `"end_turn"` (finished), `"max_tokens"` (cut off), `"refusal"` (declined) |

### The gotcha (this is why there's a test for it)

This model thinks before it answers, so `response.content` often looks like:

```
[ ThinkingBlock(type="thinking", ...), TextBlock(type="text", text="We're open 9 to 5.") ]
```

So `response.content[0].text` **crashes**: the first block is a thinking block and
has no `.text`. Instead, look at each block's `.type` and collect the text from the
ones where it equals `"text"`.

## Hints (open one at a time)

<details><summary>Hint 1: the shape</summary>

Four short steps: call the API, check for refusal, collect text, return a `Reply`.
</details>

<details><summary>Hint 2: collecting text</summary>

```python
parts = [block.text for block in response.content if block.type == "text"]
text = "".join(parts)
```
</details>

<details><summary>Hint 3: the whole thing</summary>

```python
response = await client.messages.create(
    model=model, max_tokens=max_tokens, system=system_prompt, messages=messages
)
if response.stop_reason == "refusal":
    text = REFUSAL_REPLY
else:
    text = "".join(b.text for b in response.content if b.type == "text")
return Reply(
    text=text,
    input_tokens=response.usage.input_tokens,
    output_tokens=response.usage.output_tokens,
    stop_reason=response.stop_reason,
)
```

Try without this first. Reading it teaches much less than writing it.
</details>

## Run it

```bash
cd backend
uv run pytest tests/test_llm.py -v       # fake Claude, free, instant. Aim for all green.
uv run python -m scripts.try_claude      # the real thing, about a cent
```

For the real run, put your key in the repo-root `.env`:
`ANTHROPIC_API_KEY=sk-ant-...` (never paste it into chat, never commit it).

## Stretch: after yours works

- Read `response.usage` for the three questions in `try_claude`. Which costs most? Why?
- Change `CHAT_MODEL` in `.env` to `claude-haiku-5-5` and rerun. Compare answers and token counts.
- Ask it something not in the slices ("How much is a crown?"). What does it say? Why?
