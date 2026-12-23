# How the tool-calling loop works

Read this next to `generate_reply_with_tools()` in [backend/app/llm.py](../backend/app/llm.py).
(Claude wrote this one. Reading it closely, or rewriting it from scratch against the tests in
`tests/test_llm_tools.py`, is a good way to make it yours.)

## The idea

Plain `generate_reply()` can only **talk**. With tools, Claude can also **ask our server to do
something**: look up more of the business's documents, save a lead, fetch the booking link.
Claude never touches the database. It sends a request; our code decides whether to run it and
reports back.

## One visitor message is a short conversation with Claude

```
we -> Claude : the chat + the list of tools
Claude -> we : stop_reason="tool_use", asks for capture_lead(name, contact, summary)
we run the tool ourselves (tenant is chosen by US, never by Claude)
we -> Claude : the chat + Claude's request + the tool's result
Claude -> we : stop_reason="end_turn", "Thanks Sam, we'll be in touch!"
```

The loop repeats "call Claude, run whatever tools it asked for, send the results back" until
Claude answers or the turn budget runs out.

## The guardrails (and the test that proves each)

| Guardrail | Why | Test |
|---|---|---|
| At most `max_turns` calls to Claude (default 4, `MAX_AGENT_TURNS`) | A confused model must not loop forever, and every turn costs money | `test_the_loop_stops_at_max_turns...` |
| Tokens are added up across every turn | One visitor message may cost 3 Claude calls; usage and billing must see all of them | `test_usage_is_one_reply_with_tokens_summed...` |
| The tenant is never a tool argument; extra arguments are rejected | A document (or a visitor) saying "use tenant X" must not work | `test_claude_cannot_reach_another_tenants...` |
| A failing tool becomes a message to Claude, not a crash | Claude can recover ("could you re-type your email?") | `test_a_failing_tool_is_reported...` |
| Claude's turn goes back **unchanged**, thinking blocks included | The API verifies the conversation wasn't edited | `test_sends_tools_and_the_tool_result_back...` |
| All results of one turn go in **one** user message | Splitting teaches the model to stop calling tools in parallel | `test_parallel_tool_calls_come_back...` |
| At most one lead saved per visitor message | Stops a manipulated model from spamming the owner's inbox | `test_only_one_lead_is_saved...` |
| Every Claude call times out after 60 s (`CLAUDE_TIMEOUT_S`) | The SDK default is 10 minutes, far too long for a visitor | `test_the_shared_claude_client_has_a_short_timeout...` |

## A lesson from testing against the real model

On the final turn we want Claude to stop using tools and just answer. The obvious tool for that,
`tool_choice={"type": "none"}`, **returned an empty reply** with this model (only a hidden thinking
block, no text). Telling Claude in the system prompt ("you have no tool calls left, reply now")
worked reliably. The fake-Claude tests couldn't have found this; only a live call did. That's why
`OUT_OF_TURNS_NOTE` exists, and why there's a regression test that `tool_choice` is never sent.

## Where the pieces live

| Piece | File |
|---|---|
| The loop | `app/llm.py` → `generate_reply_with_tools` |
| Tool definitions and the code behind each | `app/tools.py` |
| Wiring into the chat endpoint (turn cap, one-lead rule) | `app/api/chat.py` → `_run_llm` |
| Try it live | `/dev` page with `ENABLE_TOOLS=true`, then say "I'm Sam, sam@example.com, please call me" |
