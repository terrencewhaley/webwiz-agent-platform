"""Request/response models for the public chat endpoint, including the debug trace.

The `trace` models deliberately have no defaults: every field is always filled in,
so the shape is predictable for the /dev console.
"""

from typing import Annotated, Any, Literal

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


# --- Answer cards (tap-to-answer controls the widget draws under a reply) ---------
#
# These mirror `AnswerCard` in frontend/src/widget/cards.ts field for field. The limits are
# enforced twice on purpose: here (what we send) and in the widget (what it will draw).

MAX_CARDS_PER_REPLY = 2
MAX_OPTIONS = 8
MAX_TIMES = 12
MAX_LABEL = 80
MAX_DETAIL = 160
MAX_PRICE = 20
MAX_QUANTITY = 20
MAX_DAY = 40
MAX_TIME = 20
MAX_URL = 2000


class ChoiceOptionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=MAX_LABEL)
    detail: str | None = Field(default=None, max_length=MAX_DETAIL)
    price: str | None = Field(default=None, max_length=MAX_PRICE)
    quantity: int | None = Field(default=None, ge=0, le=MAX_QUANTITY)  # starting count in quantity mode


class ChoicesCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["choices"] = "choices"
    options: list[ChoiceOptionOut] = Field(min_length=1, max_length=MAX_OPTIONS)
    quantity: bool = False  # True: the visitor sets how many of each, then presses Continue


class TimeSlotOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: str = Field(min_length=1, max_length=MAX_DAY)
    time: str = Field(min_length=1, max_length=MAX_TIME)


class TimesCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["times"] = "times"
    times: list[TimeSlotOut] = Field(min_length=1, max_length=MAX_TIMES)


class ContactCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["contact"] = "contact"


class LinkCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["link"] = "link"
    label: str = Field(min_length=1, max_length=MAX_LABEL)
    url: str = Field(min_length=9, max_length=MAX_URL, pattern=r"^https://")


AnswerCard = Annotated[ChoicesCard | TimesCard | ContactCard | LinkCard, Field(discriminator="type")]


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
    # Tap-to-answer cards for the widget. The key is left out entirely when there are none.
    cards: list[AnswerCard] | None = None
    # Only present in debug mode. When absent the key is omitted entirely, so the
    # production response is exactly {"reply": ..., "lead_captured": ...}.
    trace: ChatTrace | None = None
