"""Pure unit tests: chunking, sanitization, SSRF guard, HTML cleaning, embeddings."""

import math

import pytest

from app.embeddings import FakeEmbedder
from app.ingestion.chunking import chunk_text
from app.ingestion.extract import ExtractionError, html_to_text
from app.ingestion.url_fetch import UnsafeURLError, validate_public_url
from app.security import sanitize_filename


def test_chunking_sizes_and_overlap() -> None:
    words = [f"w{i}" for i in range(1000)]
    chunks = chunk_text(" ".join(words))
    split = [c.split() for c in chunks]

    assert all(len(c) <= 300 for c in split)  # 400 tokens ~= 300 words
    assert split[0][-37:] == split[1][:37]  # ~50-token overlap carried forward
    assert split[-1][-1] == "w999"  # nothing dropped at the end
    assert chunk_text("   ") == []
    assert chunk_text("short text") == ["short text"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\me\\Pricing 2027.pdf", "Pricing 2027.pdf"),
        ("..hidden.txt", "hidden.txt"),
        ("menu<script>.pdf", "menu_script_.pdf"),
        ("", "upload"),
        (None, "upload"),
    ],
)
def test_sanitize_filename(raw, expected) -> None:
    assert sanitize_filename(raw) == expected


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://localhost:8000/health",
        "http://169.254.169.254/latest/meta-data/",  # EC2 instance metadata
        "http://169.254.170.2/v2/credentials",  # ECS task credentials
        "http://10.0.0.5/",
        "http://[::1]/",
        "file:///etc/passwd",
        "ftp://example.com/",
        "http://user:pw@example.com/",
    ],
)
async def test_ssrf_guard_rejects_internal_urls(url) -> None:
    with pytest.raises(UnsafeURLError):
        await validate_public_url(url)


def test_html_to_text_strips_chrome() -> None:
    html = """<html><head><style>.x{}</style><script>evil()</script></head>
    <body><nav>Home | About</nav><main><h1>Hours</h1><p>Open 9-5   Mon-Fri.</p></main>
    <footer>(c) 2026</footer></body></html>"""
    text = html_to_text(html)
    assert "Open 9-5 Mon-Fri." in text and "Hours" in text
    assert "evil" not in text and "Home | About" not in text and "2026" not in text

    with pytest.raises(ExtractionError):
        html_to_text("<html><body><script>x()</script></body></html>")


async def test_fake_embedder_is_deterministic_unit_vectors() -> None:
    emb = FakeEmbedder(1536)
    a1, a2, b = await emb.embed(["hello", "hello", "world"])
    assert a1 == a2 and a1 != b
    assert len(a1) == 1536
    assert math.isclose(math.sqrt(sum(x * x for x in a1)), 1.0, rel_tol=1e-9)


def test_docs_prefill_examples_are_valid_and_have_no_fake_source_id() -> None:
    """The /docs 'Try it out' box pre-fills these. A bogus source_id there makes
    the server answer 'Source not found'; a bad origin makes it answer 422."""
    from app.chat_schemas import ChatRequest
    from app.schemas import RuleSourceIn, TenantUpsert, UrlSourceIn

    for model in (TenantUpsert, UrlSourceIn, RuleSourceIn, ChatRequest):
        examples = model.model_json_schema()["examples"]
        assert examples, f"{model.__name__} has no docs example"
        for example in examples:
            model.model_validate(example)  # the example must be accepted as-is
            assert "source_id" not in example


def test_openai_embedder_does_not_wait_ten_minutes_on_a_stalled_call() -> None:
    from app.embeddings import OPENAI_TIMEOUT_S, OpenAIEmbedder

    embedder = OpenAIEmbedder("sk-test-not-real", "text-embedding-3-small", 1536)
    assert embedder.client.timeout == OPENAI_TIMEOUT_S == 20.0
    assert embedder.client.max_retries == 0  # app/retry.py does the retrying
