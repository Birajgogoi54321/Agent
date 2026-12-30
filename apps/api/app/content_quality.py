import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class GeneratedFactClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: str = Field(min_length=10, max_length=2000)
    source_id: int | None = None


class GeneratedArticle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=300)
    seo_title: str = Field(min_length=3, max_length=120)
    meta_description: str = Field(min_length=20, max_length=320)
    outline: list[str] = Field(min_length=3, max_length=20)
    body_markdown: str = Field(min_length=200, max_length=100_000)
    fact_claims: list[GeneratedFactClaim] = Field(min_length=1, max_length=100)


def parse_generated_article(
    raw: str,
    allowed_source_ids: set[int],
    allowed_source_urls: set[str] | None = None,
) -> GeneratedArticle:
    candidate = raw.strip()
    if candidate.startswith("```"):
        candidate = re.sub(r"\A```(?:json)?\s*|\s*```\Z", "", candidate, flags=re.IGNORECASE)
    try:
        article = GeneratedArticle.model_validate(json.loads(candidate))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ValueError("The selected model returned an invalid content package") from exc
    if any(
        claim.source_id is not None and claim.source_id not in allowed_source_ids
        for claim in article.fact_claims
    ):
        raise ValueError("The selected model referenced a research source outside this article")
    linked_urls = re.findall(r"\]\((https?://[^)\s]+)\)", article.body_markdown, re.IGNORECASE)
    if any(url not in (allowed_source_urls or set()) for url in linked_urls):
        raise ValueError("The selected model linked to a URL outside this article's research sources")
    return article


def run_quality_checks(
    *,
    title: str,
    seo_title: str,
    meta_description: str,
    outline: list[str],
    body_markdown: str,
    target_word_count: int,
    keyword: str | None,
    source_count: int,
) -> dict[str, Any]:
    words = re.findall(r"\b[\w'-]+\b", body_markdown)
    h2_count = len(re.findall(r"(?m)^##\s+\S", body_markdown))
    lower_body = body_markdown.casefold()
    checks = [
        {
            "id": "minimum_word_count",
            "label": "Minimum article length",
            "severity": "blocking",
            "passed": len(words) >= max(300, int(target_word_count * 0.6)),
            "detail": f"{len(words)} words; target {target_word_count}, minimum {max(300, int(target_word_count * 0.6))}.",
        },
        {
            "id": "heading_structure",
            "label": "Structured article headings",
            "severity": "blocking",
            "passed": len(outline) >= 3 and h2_count >= 3,
            "detail": f"{len(outline)} outline sections and {h2_count} level-two headings.",
        },
        {
            "id": "title_present",
            "label": "Article title",
            "severity": "blocking",
            "passed": bool(title.strip()),
            "detail": f"{len(title)} characters.",
        },
        {
            "id": "seo_title_length",
            "label": "SEO title length",
            "severity": "warning",
            "passed": 30 <= len(seo_title.strip()) <= 60,
            "detail": f"{len(seo_title)} characters; recommended 30-60.",
        },
        {
            "id": "meta_description_length",
            "label": "Meta description length",
            "severity": "warning",
            "passed": 120 <= len(meta_description.strip()) <= 160,
            "detail": f"{len(meta_description)} characters; recommended 120-160.",
        },
        {
            "id": "keyword_in_content",
            "label": "Primary keyword coverage",
            "severity": "warning",
            "passed": bool(keyword and keyword.casefold() in lower_body),
            "detail": "Keyword appears in the article." if keyword and keyword.casefold() in lower_body else "Keyword coverage is not confirmed.",
        },
        {
            "id": "research_sources",
            "label": "Attached research sources",
            "severity": "blocking",
            "passed": source_count > 0,
            "detail": f"{source_count} source(s) attached.",
        },
    ]
    blocking_checks = [check for check in checks if check["severity"] == "blocking"]
    passed = all(check["passed"] for check in blocking_checks)
    return {
        "passed": passed,
        "score": round(sum(check["passed"] for check in checks) / len(checks) * 100, 1),
        "word_count": len(words),
        "target_word_count": target_word_count,
        "checked_items": checks,
    }
