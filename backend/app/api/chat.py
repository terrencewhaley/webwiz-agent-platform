"""Public chat endpoint: one visitor message in, one grounded reply out.

Steps (each shows up in the debug trace):
  1. find the tenant; check the visitor's website (Origin header) is allowed
  2. enforce the tenant's monthly reply limit
  3. turn the question into numbers (embedding)
  4. find this tenant's closest chunks (pgvector)
  5. build the system prompt and ask Claude
  6. record usage

The trace (debug only) is attached ONLY when DEBUG=true and the request carries a
valid X-Admin-Key, because it exposes the client's documents and system prompt.
"""

import logging
import time
import uuid
from itertools import dropwhile

import anthropic
import openai
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat_schemas import (
    ChatRequest,
    ChatResponse,
    ChatTrace,
    TraceChunk,
    TraceLLMCall,
    TraceMessageUsage,
    TracePricing,
    TracePrompt,
    TraceRetrieval,
    TraceTenant,
    TraceTenantMonth,
    TraceTimings,
    TraceToolCall,
    TraceUsage,
)
from app.config import get_settings
from app.db import get_session
from app.embeddings import EmbeddingConfigError, get_embedder
from app.llm import (
    FALLBACK_REPLY,
    REFUSAL_REPLY,
    LLMStep,
    TurnResult,
    build_system_prompt,
    generate_reply,
    generate_reply_with_tools,
    get_anthropic_client,
)
from app.models import Tenant
from app.origins import origin_allowed
from app.pricing import cost_usd, prices_for
from app.ratelimit import limit_chat
from app.retrieval import TOP_K, ChunkHit, search_chunk_hits
from app.security import is_valid_admin_key
from app.tools import TOOL_DEFINITIONS, ToolError, TurnContext, run_tool
from app.usage import record_reply, replies_this_month

log = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])

LIMIT_MESSAGE = "This assistant has reached its monthly limit. Please contact the business directly."
UNAVAILABLE_MESSAGE = "The assistant is temporarily unavailable. Please try again shortly."


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _detail(reveal: bool, public: str, internal: str) -> str:
    """Public error text for visitors; the real reason only for an authorized developer
    (DEBUG on AND a valid admin key), since provider errors can include account details."""
    return internal if reveal else public


async def _run_llm(
    session: AsyncSession,
    tenant: Tenant,
    system_prompt: str,
    history: list[dict],
    known_text: list[str] | None = None,
) -> TurnResult:
    """`known_text`: this tenant's document slices already shown to Claude (for price checks)."""
    settings = get_settings()
    client = get_anthropic_client()
    if settings.enable_tools:
        leads_saved = 0
        ctx = TurnContext(known_text=list(known_text or []))  # fresh per visitor message

        async def runner(name: str, arguments: object) -> dict:
            # The tenant is bound here, on the server. Claude can't choose it.
            nonlocal leads_saved
            if name == "capture_lead" and leads_saved >= 1:
                # Stops a confused or manipulated model from spamming the owner's inbox.
                raise ToolError("A lead was already saved for this message. Don't save another.")
            result = await run_tool(session, tenant, name, arguments, ctx)
            if name == "capture_lead":
                leads_saved += 1
            return result

        turn = await generate_reply_with_tools(
            client,
            model=settings.chat_model,
            system_prompt=system_prompt,
            messages=history,
            tools=TOOL_DEFINITIONS,
            run_tool=runner,
            max_turns=settings.max_agent_turns,
        )
        # Cards only go with a real answer, not with a refusal or the "couldn't finish" fallback.
        if turn.text not in (FALLBACK_REPLY, REFUSAL_REPLY):
            turn.cards = ctx.cards
        return turn

    started = time.perf_counter()
    reply = await generate_reply(
        client, model=settings.chat_model, system_prompt=system_prompt, messages=history
    )
    step = LLMStep(
        step=1,
        stop_reason=reply.stop_reason,
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
        duration_ms=_ms(started),
        tool_calls=[],
    )
    return TurnResult(text=reply.text, steps=[step])


def _build_trace(
    *,
    tenant: Tenant,
    query: str,
    hits: list[ChunkHit],
    system_prompt: str,
    history: list[dict],
    turn: TurnResult,
    replies_used: int,
    timings: dict[str, int],
) -> ChatTrace:
    settings = get_settings()
    model = settings.chat_model

    calls: list[TraceLLMCall] = []
    for s in turn.steps:
        calls.append(
            TraceLLMCall(
                step=s.step,
                stop_reason=s.stop_reason,
                duration_ms=s.duration_ms,
                input_tokens=s.input_tokens,
                output_tokens=s.output_tokens,
                cost_usd=cost_usd(model, s.input_tokens, s.output_tokens),
                tool_calls=[
                    TraceToolCall(
                        id=tc.id,
                        name=tc.name,
                        arguments=tc.arguments,
                        result=tc.result,
                        error=tc.error,
                    )
                    for tc in s.tool_calls
                ],
            )
        )

    total_in, total_out = turn.input_tokens, turn.output_tokens
    prices = prices_for(model)
    return ChatTrace(
        request_id=str(uuid.uuid4()),
        tenant=TraceTenant(id=str(tenant.id), slug=tenant.slug, business_name=tenant.business_name),
        retrieval=TraceRetrieval(
            query=query,
            embedding_backend=settings.embedding_backend,
            embedding_model=settings.embedding_model,
            k=TOP_K,
            chunks=[
                TraceChunk(
                    rank=rank,
                    chunk_id=str(hit.chunk_id),
                    source_id=str(hit.source_id),
                    source_title=hit.source_title,
                    chunk_index=hit.chunk_index,
                    similarity=round(hit.similarity, 4),
                    content=hit.content,
                )
                for rank, hit in enumerate(hits, start=1)
            ],
        ),
        prompt=TracePrompt(model=model, system_prompt=system_prompt, messages=history),
        llm_calls=calls,
        usage=TraceUsage(
            this_message=TraceMessageUsage(
                input_tokens=total_in,
                output_tokens=total_out,
                cost_usd=cost_usd(model, total_in, total_out),
            ),
            tenant_month=TraceTenantMonth(
                replies_used=replies_used, reply_limit=tenant.monthly_reply_limit
            ),
            pricing=TracePricing(
                model=model,
                input_per_million_usd=prices[0] if prices else None,
                output_per_million_usd=prices[1] if prices else None,
                note=(
                    "List-price estimate for Claude only (embeddings cost is negligible)."
                    if prices
                    else f"No price listed for {model}; add it to app/pricing.py."
                ),
            ),
        ),
        timings_ms=TraceTimings(**timings),
    )


@router.post(
    "/v1/chat",
    response_model=ChatResponse,
    response_model_exclude_unset=True,
    dependencies=[Depends(limit_chat)],
)
async def chat(
    body: ChatRequest,
    session: AsyncSession = Depends(get_session),
    origin: str | None = Header(default=None),
    x_admin_key: str | None = Header(default=None),
) -> ChatResponse:
    settings = get_settings()
    debug = settings.debug
    started = time.perf_counter()

    # 1. Tenant + origin. Unknown and inactive tenants look identical to callers.
    tenant = await session.scalar(
        select(Tenant).where(Tenant.slug == body.tenant_slug, Tenant.is_active.is_(True))
    )
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown assistant")
    if not origin_allowed(origin, tenant, debug):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This website is not allowed to use this assistant")
    want_trace = debug and is_valid_admin_key(x_admin_key)

    # 2. Monthly limit (checked before spending anything).
    used = await replies_this_month(session, tenant.id)
    if used >= tenant.monthly_reply_limit:
        log.warning("Tenant %s hit its monthly reply limit (%s)", tenant.slug, tenant.monthly_reply_limit)
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, LIMIT_MESSAGE)

    # The conversation must start with the visitor (drop a leading widget greeting)
    # and end with the visitor's question.
    history = list(dropwhile(lambda m: m["role"] == "assistant", (m.model_dump() for m in body.messages)))
    if not history or history[-1]["role"] != "user":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The conversation must end with a visitor message")
    query = history[-1]["content"]

    # 3. Embed the question.
    t = time.perf_counter()
    try:
        [query_vector] = await get_embedder().embed([query])
    except EmbeddingConfigError as exc:
        log.error("Embeddings not configured: %s", exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, _detail(want_trace, UNAVAILABLE_MESSAGE, str(exc))) from exc
    except openai.OpenAIError as exc:
        log.exception("Embedding request failed")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, _detail(want_trace, UNAVAILABLE_MESSAGE, f"Embedding failed: {exc}")) from exc
    embed_ms = _ms(t)

    # 4. Search this tenant's chunks only.
    t = time.perf_counter()
    hits = await search_chunk_hits(session, tenant.id, query_vector)
    search_ms = _ms(t)

    # 5. Ask Claude.
    system_prompt = build_system_prompt(
        tenant.system_prompt, [h.content for h in hits], tools_enabled=settings.enable_tools
    )
    t = time.perf_counter()
    try:
        turn = await _run_llm(session, tenant, system_prompt, history, [h.content for h in hits])
    except anthropic.APIError as exc:
        log.exception("Claude request failed")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, _detail(want_trace, UNAVAILABLE_MESSAGE, f"Claude call failed: {exc}")) from exc
    llm_ms = _ms(t)

    # 6. Record usage (tokens summed across every Claude round trip this turn).
    await record_reply(
        session,
        tenant.id,
        settings.chat_model,
        turn.input_tokens,
        turn.output_tokens,
    )
    await session.commit()

    lead_captured = any(
        tc.name == "capture_lead" and tc.error is None for s in turn.steps for tc in s.tool_calls
    )
    log.info(
        "chat tenant=%s steps=%d in=%d out=%d lead=%s",
        tenant.slug,
        len(turn.steps),
        turn.input_tokens,
        turn.output_tokens,
        lead_captured,
    )

    response: dict = {"reply": turn.text, "lead_captured": lead_captured}
    if turn.cards:  # the key is omitted entirely when there are none
        response["cards"] = turn.cards
    if want_trace:
        response["trace"] = _build_trace(
            tenant=tenant,
            query=query,
            hits=hits,
            system_prompt=system_prompt,
            history=history,
            turn=turn,
            replies_used=used + 1,
            timings={
                "embed_question": embed_ms,
                "vector_search": search_ms,
                "llm_total": llm_ms,
                "total": _ms(started),
            },
        )
    return ChatResponse(**response)
