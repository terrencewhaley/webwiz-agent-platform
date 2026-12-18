"""Request/response models for the public chat endpoint, including the debug trace.

The `trace` models deliberately have no defaults: every field is always filled in,
so the shape is predictable for the /dev console.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    # The pre-filled example for /docs "Try it out" (see the Swagger placeholder trap).
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "tenant_slug": "acme-dental",
                    "messages": [{"role": "user", "content": "Are you open on Saturday?"}],
                }
            ]
        }
    )

    tenant_slug: str = Field(min_length=2, max_length=100)
    messages: list[ChatMessage] = Field(
        min_length=1,
        max_length=30,
        description="The whole conversation so far, oldest first. Must end with a visitor message.",
    )


# --- Debug trace (only returned when DEBUG=true AND a valid X-Admin-Key is sent) ---


class TraceTenant(BaseModel):
    id: str
    slug: str
    business_name: str


class TraceChunk(BaseModel):
    rank: int
    chunk_id: str
    source_id: str
    source_title: str
    chunk_index: int
    similarity: float
    content: str


class TraceRetrieval(BaseModel):
    query: str
    embedding_backend: str
    embedding_model: str
    k: int
    chunks: list[TraceChunk]


class TracePrompt(BaseModel):
    model: str
    system_prompt: str
    messages: list[dict[str, str]]


class TraceToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any] | None
    error: str | None


class TraceLLMCall(BaseModel):
    step: int
    stop_reason: str | None
    duration_ms: int
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    tool_calls: list[TraceToolCall]


class TraceMessageUsage(BaseModel):
    input_tokens: int
    output_tokens: int
    cost_usd: float | None


class TraceTenantMonth(BaseModel):
    replies_used: int
    reply_limit: int


class TracePricing(BaseModel):
    model: str
    input_per_million_usd: float | None
    output_per_million_usd: float | None
    note: str


class TraceUsage(BaseModel):
    this_message: TraceMessageUsage
    tenant_month: TraceTenantMonth
    pricing: TracePricing


class TraceTimings(BaseModel):
    embed_question: int
    vector_search: int
    llm_total: int
    total: int


class ChatTrace(BaseModel):
    request_id: str
    tenant: TraceTenant
    retrieval: TraceRetrieval
    prompt: TracePrompt
    llm_calls: list[TraceLLMCall]
    usage: TraceUsage
    timings_ms: TraceTimings


class ChatResponse(BaseModel):
    reply: str
    lead_captured: bool
    # Only present in debug mode. When absent the key is omitted entirely, so the
    # production response is exactly {"reply": ..., "lead_captured": ...}.
    trace: ChatTrace | None = None
