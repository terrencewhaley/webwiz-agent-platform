"""Try your generate_reply() against the real Claude API (costs about a cent).

Run from backend/:   uv run python -m scripts.try_claude
Needs ANTHROPIC_API_KEY in the repo-root .env.
"""

import asyncio

from app.config import get_settings
from app.llm import build_system_prompt, generate_reply, get_anthropic_client

SLICES = [
    "Open Monday to Friday, 9am to 5pm. Closed weekends.",
    "We accept Delta Dental and Cigna insurance.",
]


async def main() -> None:
    settings = get_settings()
    system_prompt = build_system_prompt("You are the receptionist for Acme Dental.", SLICES)

    for question in ["Are you open on Saturday?", "Do you take Delta Dental?", "How much is a crown?"]:
        reply = await generate_reply(
            get_anthropic_client(),
            model=settings.chat_model,
            system_prompt=system_prompt,
            messages=[{"role": "user", "content": question}],
        )
        print(f"\nVisitor: {question}")
        print(f"Claude:  {reply.text}")
        print(f"         ({reply.input_tokens} tokens in, {reply.output_tokens} out, {reply.stop_reason})")


if __name__ == "__main__":
    asyncio.run(main())
