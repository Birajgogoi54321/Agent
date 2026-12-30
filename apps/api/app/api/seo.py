import ipaddress
import json
import socket
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.core.database import get_db
from app.models import (
    KeywordObservation,
    KeywordRecord,
    ResearchSource,
    SeoNicheReport,
    SeoWebsite,
    SeoTrendObservation,
)
from app.schemas import (
    KeywordInput,
    KeywordObservationInput,
    KeywordObservationOutput,
    KeywordRecordOutput,
    KeywordGapInput,
    ResearchSourceInput,
    ResearchSourceOutput,
    RssIngestInput,
    SeoWebsiteInput,
    SeoWebsiteOutput,
    SeoNicheReportInput,
    SeoTrendObservationInput,
)

router = APIRouter(prefix="/api/seo", tags=["seo"])


def public_http_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        return False
    if not addresses:
        return False
    for family, _, _, _, sockaddr in addresses:
        try:
            ip = ipaddress.ip_address(sockaddr[0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
        except ValueError:
            return False
    return True


def website_output(row: SeoWebsite) -> SeoWebsiteOutput:
    return SeoWebsiteOutput.model_validate(row)


@router.get("/websites", response_model=list[SeoWebsiteOutput])
def list_websites(
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[SeoWebsiteOutput]:
    rows = db.scalars(
        select(SeoWebsite)
        .where(SeoWebsite.organization_id == user.organization_id)
        .order_by(SeoWebsite.updated_at.desc())
    ).all()
    return [website_output(row) for row in rows]


@router.post(
    "/websites",
    response_model=SeoWebsiteOutput,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_same_origin)],
)
def create_website(
    payload: SeoWebsiteInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> SeoWebsiteOutput:
    domain = payload.domain.lower().strip().removeprefix("https://").removeprefix("http://").rstrip("/")
    existing = db.scalar(
        select(SeoWebsite.id).where(
            SeoWebsite.organization_id == user.organization_id,
            SeoWebsite.domain == domain,
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="This website domain is already configured")
    row = SeoWebsite(
        organization_id=user.organization_id,
        name=payload.name,
        domain=domain,
        niche=payload.niche,
        country=payload.country,
        language=payload.language,
        target_audience=payload.target_audience,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return website_output(row)


@router.get("/sources", response_model=list[ResearchSourceOutput])
def list_sources(
    website_id: int | None = None,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[ResearchSourceOutput]:
    statement = select(ResearchSource).where(ResearchSource.organization_id == user.organization_id)
    if website_id is not None:
        statement = statement.where(ResearchSource.website_id == website_id)
    rows = db.scalars(statement.order_by(ResearchSource.retrieved_at.desc()).limit(500)).all()
    return [ResearchSourceOutput.model_validate(row) for row in rows]


@router.post(
    "/sources",
    response_model=ResearchSourceOutput,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_same_origin)],
)
def create_source(
    payload: ResearchSourceInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> ResearchSourceOutput:
    if not public_http_url(payload.url):
        raise HTTPException(status_code=422, detail="Source URL must be a public HTTP(S) URL")
    if payload.website_id is not None:
        website = db.scalar(
            select(SeoWebsite).where(
                SeoWebsite.id == payload.website_id,
                SeoWebsite.organization_id == user.organization_id,
            )
        )
        if website is None:
            raise HTTPException(status_code=404, detail="Website not found")
    existing = db.scalar(
        select(ResearchSource).where(
            ResearchSource.organization_id == user.organization_id,
            ResearchSource.canonical_url == payload.url,
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="This source URL is already stored")
    row = ResearchSource(
        organization_id=user.organization_id,
        website_id=payload.website_id,
        title=payload.title,
        canonical_url=payload.url,
        source_type=payload.source_type,
        published_at=payload.published_at,
        excerpt=payload.excerpt,
        confidence=payload.confidence,
        verified=payload.verified,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return ResearchSourceOutput.model_validate(row)


@router.post(
    "/sources/rss",
    response_model=list[ResearchSourceOutput],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_same_origin)],
)
def ingest_rss(
    payload: RssIngestInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[ResearchSourceOutput]:
    if not public_http_url(payload.url):
        raise HTTPException(status_code=422, detail="RSS URL must be a public HTTP(S) URL")
    if payload.website_id is not None:
        website = db.scalar(
            select(SeoWebsite).where(
                SeoWebsite.id == payload.website_id,
                SeoWebsite.organization_id == user.organization_id,
            )
        )
        if website is None:
            raise HTTPException(status_code=404, detail="Website not found")
    try:
        with httpx.Client(timeout=15.0, follow_redirects=False) as client:
            response = client.get(payload.url, headers={"Accept": "application/rss+xml, application/xml, text/xml"})
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Could not retrieve the RSS source") from exc
    if not response.is_success:
        raise HTTPException(status_code=502, detail=f"RSS source returned HTTP {response.status_code}")
    try:
        root = ET.fromstring(response.content)
    except ET.ParseError as exc:
        raise HTTPException(status_code=422, detail="The URL did not return valid RSS or Atom XML") from exc

    entries = []
    for item in root.findall(".//item")[: payload.limit]:
        entries.append(item)
    if not entries:
        for item in root.findall(".//{http://www.w3.org/2005/Atom}entry")[: payload.limit]:
            entries.append(item)

    saved = []
    for item in entries:
        if item.tag.endswith("item"):
            title_node = item.find("title")
            link_node = item.find("link")
            description_node = item.find("description")
            date_node = item.find("pubDate")
        else:
            title_node = item.find("{http://www.w3.org/2005/Atom}title")
            link_node = item.find("{http://www.w3.org/2005/Atom}link")
            description_node = item.find("{http://www.w3.org/2005/Atom}summary")
            date_node = item.find("{http://www.w3.org/2005/Atom}published")
        title = (title_node.text or "").strip() if title_node is not None else ""
        link = ""
        if link_node is not None:
            link = (link_node.text or link_node.attrib.get("href") or "").strip()
        if not title or not link or not public_http_url(link):
            continue
        existing = db.scalar(
            select(ResearchSource).where(
                ResearchSource.organization_id == user.organization_id,
                ResearchSource.canonical_url == link,
            )
        )
        if existing:
            saved.append(existing)
            continue
        excerpt = (description_node.text or "").strip()[:20_000] if description_node is not None else None
        published_at = None
        if date_node is not None and date_node.text:
            try:
                from email.utils import parsedate_to_datetime
                published_at = parsedate_to_datetime(date_node.text)
                if published_at.tzinfo is None:
                    published_at = published_at.replace(tzinfo=UTC)
            except (TypeError, ValueError, OverflowError):
                published_at = None
        row = ResearchSource(
            organization_id=user.organization_id,
            website_id=payload.website_id,
            title=title,
            canonical_url=link,
            source_type="rss",
            published_at=published_at,
            excerpt=excerpt,
            confidence=0.7,
            verified=False,
        )
        db.add(row)
        db.flush()
        saved.append(row)
    db.commit()
    return [ResearchSourceOutput.model_validate(row) for row in saved]


def infer_search_intent(keyword: str) -> str:
    normalized = keyword.lower()
    if any(token in normalized for token in ("buy", "price", "coupon", "discount", "deal")):
        return "transactional"
    if any(token in normalized for token in ("best", "review", "compare", "vs ", " alternative")):
        return "commercial"
    if any(token in normalized for token in ("where", "near me", "login", "official")):
        return "navigational"
    return "informational"


def opportunity_score(observation: KeywordObservation | None) -> tuple[float | None, dict]:
    if observation is None:
        return None, {"status": "no_observation", "formula": "Requires search volume, difficulty, and competition"}
    inputs = {}
    components = []
    if observation.search_volume is not None:
        volume_component = min(observation.search_volume, 100_000) / 100_000 * 100
        inputs["search_volume"] = observation.search_volume
        components.append(("volume", 0.45, volume_component))
    if observation.difficulty is not None:
        difficulty_component = max(0.0, min(100.0, 100.0 - observation.difficulty))
        inputs["difficulty"] = observation.difficulty
        components.append(("difficulty_inverse", 0.35, difficulty_component))
    if observation.competition is not None:
        competition_component = max(0.0, min(1.0, 1.0 - observation.competition)) * 100
        inputs["competition"] = observation.competition
        components.append(("competition_inverse", 0.20, competition_component))
    if not components:
        return None, {"status": "insufficient_inputs", "formula": "45% volume, 35% inverse difficulty, 20% inverse competition"}
    total_weight = sum(weight for _, weight, _ in components)
    score = sum(weight * component for _, weight, component in components) / total_weight
    return round(score, 2), {
        "formula": "Reweighted documented inputs: 45% volume, 35% inverse difficulty, 20% inverse competition",
        "status": "calculated",
        "available_inputs": inputs,
        "missing_inputs": [name for name in ("search_volume", "difficulty", "competition") if name not in inputs],
    }


@router.post(
    "/keywords",
    response_model=KeywordRecordOutput,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_same_origin)],
)
def create_keyword(
    payload: KeywordInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> KeywordRecordOutput:
    if payload.website_id is not None:
        website = db.scalar(
            select(SeoWebsite).where(
                SeoWebsite.id == payload.website_id,
                SeoWebsite.organization_id == user.organization_id,
            )
        )
        if website is None:
            raise HTTPException(status_code=404, detail="Website not found")
    keyword = payload.keyword.strip().lower()
    if not keyword:
        raise HTTPException(status_code=422, detail="Keyword cannot be empty")
    existing = db.scalar(
        select(KeywordRecord).where(
            KeywordRecord.organization_id == user.organization_id,
            KeywordRecord.website_id == payload.website_id,
            KeywordRecord.keyword == keyword,
            KeywordRecord.country == payload.country,
            KeywordRecord.language == payload.language,
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="This keyword is already stored for this locale")
    record = KeywordRecord(
        organization_id=user.organization_id,
        website_id=payload.website_id,
        keyword=keyword,
        country=payload.country,
        language=payload.language,
        search_intent=payload.search_intent or infer_search_intent(keyword),
        is_long_tail=len(keyword.split()) >= 4,
    )
    db.add(record)
    db.flush()
    words = [word for word in keyword.split() if len(word) >= 3]
    record.cluster_id = "-".join(words[:3]) if words else "unclustered"
    db.commit()
    db.refresh(record)
    score, inputs = opportunity_score(None)
    return KeywordRecordOutput(
        id=record.id,
        organization_id=record.organization_id,
        website_id=record.website_id,
        keyword=record.keyword,
        country=record.country,
        language=record.language,
        search_intent=record.search_intent,
        cluster_id=record.cluster_id,
        is_long_tail=record.is_long_tail,
        opportunity_score=score,
        opportunity_inputs=inputs,
        latest_observation=None,
    )


@router.get("/keywords", response_model=list[KeywordRecordOutput])
def list_keywords(
    website_id: int | None = None,
    cluster_id: str | None = None,
    search_intent: str | None = None,
    country: str | None = None,
    language: str | None = None,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[KeywordRecordOutput]:
    statement = select(KeywordRecord).where(KeywordRecord.organization_id == user.organization_id)
    if website_id is not None:
        statement = statement.where(KeywordRecord.website_id == website_id)
    if cluster_id:
        statement = statement.where(KeywordRecord.cluster_id == cluster_id)
    if search_intent:
        statement = statement.where(KeywordRecord.search_intent == search_intent)
    if country:
        statement = statement.where(KeywordRecord.country == country)
    if language:
        statement = statement.where(KeywordRecord.language == language)
    rows = db.scalars(statement.order_by(KeywordRecord.updated_at.desc()).limit(500)).all()
    result = []
    for row in rows:
        observation = db.scalar(
            select(KeywordObservation)
            .where(
                KeywordObservation.organization_id == user.organization_id,
                KeywordObservation.keyword_id == row.id,
            )
            .order_by(KeywordObservation.observed_at.desc())
        )
        score, inputs = opportunity_score(observation)
        latest = None
        if observation:
            latest = {
                "observed_at": observation.observed_at,
                "search_volume": observation.search_volume,
                "difficulty": observation.difficulty,
                "cpc": observation.cpc,
                "competition": observation.competition,
                "trend_direction": observation.trend_direction,
                "serp_json": json.loads(observation.serp_json) if observation.serp_json else None,
                "search_intent": observation.search_intent,
            }
        result.append(
            KeywordRecordOutput(
                id=row.id,
                organization_id=row.organization_id,
                website_id=row.website_id,
                keyword=row.keyword,
                country=row.country,
                language=row.language,
                search_intent=row.search_intent,
                cluster_id=row.cluster_id,
                is_long_tail=row.is_long_tail,
                opportunity_score=score,
                opportunity_inputs=inputs,
                latest_observation=latest,
            )
        )
    return result


@router.post(
    "/keywords/{keyword_id}/observations",
    response_model=KeywordObservationOutput,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_same_origin)],
)
def create_observation(
    keyword_id: int,
    payload: KeywordObservationInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> KeywordObservationOutput:
    keyword = db.scalar(
        select(KeywordRecord).where(
            KeywordRecord.id == keyword_id,
            KeywordRecord.organization_id == user.organization_id,
        )
    )
    if keyword is None:
        raise HTTPException(status_code=404, detail="Keyword not found")
    if payload.source_id is not None:
        source = db.scalar(
            select(ResearchSource).where(
                ResearchSource.id == payload.source_id,
                ResearchSource.organization_id == user.organization_id,
            )
        )
        if source is None:
            raise HTTPException(status_code=404, detail="Research source not found")
    observation = KeywordObservation(
        organization_id=user.organization_id,
        keyword_id=keyword.id,
        source_id=payload.source_id,
        observed_at=payload.observed_at or datetime.now(UTC),
        search_volume=payload.search_volume,
        difficulty=payload.difficulty,
        cpc=payload.cpc,
        competition=payload.competition,
        trend_direction=payload.trend_direction,
        serp_json=json.dumps(payload.serp_json) if payload.serp_json is not None else None,
        search_intent=payload.search_intent or keyword.search_intent,
    )
    db.add(observation)
    db.commit()
    db.refresh(observation)
    return KeywordObservationOutput(
        id=observation.id,
        organization_id=observation.organization_id,
        keyword_id=observation.keyword_id,
        source_id=observation.source_id,
        observed_at=observation.observed_at,
        search_volume=observation.search_volume,
        difficulty=observation.difficulty,
        cpc=observation.cpc,
        competition=observation.competition,
        trend_direction=observation.trend_direction,
        serp_json=json.loads(observation.serp_json) if observation.serp_json else None,
        search_intent=observation.search_intent,
    )


@router.get("/clusters")
def keyword_clusters(
    website_id: int | None = None,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    statement = select(KeywordRecord).where(KeywordRecord.organization_id == user.organization_id)
    if website_id is not None:
        statement = statement.where(KeywordRecord.website_id == website_id)
    rows = db.scalars(statement.order_by(KeywordRecord.cluster_id, KeywordRecord.keyword)).all()
    clusters: dict[str, list[str]] = {}
    for row in rows:
        cluster = row.cluster_id or "unclustered"
        clusters.setdefault(cluster, []).append(row.keyword)
    return [
        {
            "cluster_id": cluster,
            "keyword_count": len(keywords),
            "keywords": keywords,
            "method": "Deterministic prefix cluster using the first three normalized words",
        }
        for cluster, keywords in sorted(clusters.items())
    ]


@router.post("/gap-analysis")
def keyword_gap_analysis(
    payload: KeywordGapInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    website = db.scalar(
        select(SeoWebsite).where(
            SeoWebsite.id == payload.website_id,
            SeoWebsite.organization_id == user.organization_id,
        )
    )
    if website is None:
        raise HTTPException(status_code=404, detail="Website not found")
    rows = db.scalars(
        select(KeywordRecord).where(
            KeywordRecord.organization_id == user.organization_id,
            KeywordRecord.website_id == payload.website_id,
        )
    ).all()
    owned = {row.keyword.strip().lower() for row in rows}
    competitor = {keyword.strip().lower() for keyword in payload.competitor_keywords if keyword.strip()}
    missing = sorted(competitor - owned)
    return {
        "website_id": payload.website_id,
        "owned_count": len(owned),
        "competitor_count": len(competitor),
        "gap_keywords": missing,
        "gap_count": len(missing),
        "method": "Set difference of explicitly supplied competitor keywords versus stored owned keywords",
        "observed_at": datetime.now(UTC),
    }


@router.post("/niches")
def create_niche_report(
    payload: SeoNicheReportInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    if payload.website_id is not None:
        website = db.scalar(
            select(SeoWebsite).where(
                SeoWebsite.id == payload.website_id,
                SeoWebsite.organization_id == user.organization_id,
            )
        )
        if website is None:
            raise HTTPException(status_code=404, detail="Website not found")
    report = SeoNicheReport(
        organization_id=user.organization_id,
        website_id=payload.website_id,
        niche=payload.niche,
        report_json=json.dumps({
            "niche": payload.niche,
            "audience": "Requires explicit user/source evidence",
            "demand": "Requires verified demand observations",
            "competition": "Requires competitor observations",
            "monetization": "Requires source-backed monetization evidence",
            "evidence": payload.evidence,
            "profitability_claim": "Not established",
        }),
        confidence=max(0.0, min(1.0, payload.confidence)),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return {
        "id": report.id,
        "niche": report.niche,
        "confidence": report.confidence,
        "evidence_timestamp": report.evidence_timestamp,
        "report": json.loads(report.report_json),
    }


@router.post("/trends")
def create_trend_observation(
    payload: SeoTrendObservationInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    if payload.website_id is not None:
        website = db.scalar(
            select(SeoWebsite).where(
                SeoWebsite.id == payload.website_id,
                SeoWebsite.organization_id == user.organization_id,
            )
        )
        if website is None:
            raise HTTPException(status_code=404, detail="Website not found")
    if payload.source_id is not None:
        source = db.scalar(
            select(ResearchSource).where(
                ResearchSource.id == payload.source_id,
                ResearchSource.organization_id == user.organization_id,
            )
        )
        if source is None:
            raise HTTPException(status_code=404, detail="Research source not found")
    row = SeoTrendObservation(
        organization_id=user.organization_id,
        website_id=payload.website_id,
        source_id=payload.source_id,
        topic=payload.topic,
        observation_type=payload.observation_type,
        direction=payload.direction,
        evidence_json=json.dumps(payload.evidence),
        observed_at=payload.observed_at or datetime.now(UTC),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "topic": row.topic,
        "observation_type": row.observation_type,
        "direction": row.direction,
        "evidence": json.loads(row.evidence_json),
        "observed_at": row.observed_at,
    }


@router.get("/trends")
def list_trend_observations(
    website_id: int | None = None,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    statement = select(SeoTrendObservation).where(
        SeoTrendObservation.organization_id == user.organization_id
    )
    if website_id is not None:
        statement = statement.where(SeoTrendObservation.website_id == website_id)
    rows = db.scalars(statement.order_by(SeoTrendObservation.observed_at.desc()).limit(500)).all()
    return [
        {
            "id": row.id,
            "topic": row.topic,
            "observation_type": row.observation_type,
            "direction": row.direction,
            "evidence": json.loads(row.evidence_json),
            "observed_at": row.observed_at,
            "source_id": row.source_id,
        }
        for row in rows
    ]
