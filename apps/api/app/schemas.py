from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, model_validator


class CredentialsInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class UserOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    email: str
    created_at: datetime


class SettingsInput(BaseModel):
    theme: Literal["dark", "light"]
    time_zone: str = Field(min_length=1, max_length=64)
    locale: str = Field(min_length=2, max_length=16, pattern=r"^[a-zA-Z0-9-]+$")


class SettingsOutput(SettingsInput):
    updated_at: datetime


class ProviderConfigInput(BaseModel):
    api_key: SecretStr | None = Field(default=None, max_length=4096)
    enabled: bool | None = None
    default_model: str | None = Field(default=None, max_length=200)
    fallback_provider: Literal["anthropic", "gemini", "openai", "groq", "openrouter", "mistral"] | None = None


class ProviderConfigOutput(BaseModel):
    provider: str
    enabled: bool
    default_model: str | None
    credential_configured: bool
    masked_credential: str | None
    connection_status: Literal["untested", "connected", "failed", "disabled"]
    model_discovery_available: bool
    connection_status_detail: Literal["untested", "connected", "failed", "disabled"]
    last_validated_at: datetime | None
    last_error: str | None
    fallback_provider: str | None


class AuditLogOutput(BaseModel):
    id: int
    action: str
    resource_id: str | None
    created_at: datetime


class AIModelOutput(BaseModel):
    provider: str
    model_id: str
    display_name: str | None
    context_window: int | None
    supports_tools: bool | None
    supports_structured_output: bool | None
    discovered_at: datetime


class AgentInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    department: str = Field(min_length=1, max_length=80)
    role: str = Field(min_length=1, max_length=80)
    system_instructions: str = Field(min_length=1, max_length=20_000)
    provider: Literal["anthropic", "gemini", "openai", "groq", "openrouter", "mistral"] | None = None
    model_id: str | None = Field(default=None, max_length=200)
    max_execution_seconds: int = Field(default=120, ge=1, le=900)
    max_tokens: int = Field(default=4096, ge=1, le=128_000)
    max_concurrency: int = Field(default=1, ge=1, le=16)
    max_spend_usd: float = Field(default=0.0, ge=0.0, le=10_000.0)
    template: Literal[
        "research",
        "coding",
        "content_writer",
        "seo_specialist",
        "image_designer",
        "data_analyst",
        "wordpress_publisher",
        "business_assistant",
    ] | None = None
    allowed_tools: list[str] = Field(default_factory=list, max_length=50)
    permission_profile: Literal["read_only", "draft_only", "publish_with_approval"] = "read_only"
    memory_enabled: bool = False
    max_depth: int = Field(default=1, ge=1, le=3)


class AgentOutput(AgentInput):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    status: str
    created_at: datetime
    updated_at: datetime


class AgentTaskInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=100_000)


class AgentTaskOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    agent_id: int
    organization_id: int
    title: str
    prompt: str
    status: str
    provider: str | None
    model_id: str | None
    result_text: str | None
    error_type: str | None
    error_message: str | None
    input_tokens: int | None
    output_tokens: int | None
    estimated_cost_usd: float | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class MemoryInput(BaseModel):
    category: Literal["user", "website", "agent", "project", "research", "task"]
    scope_id: str | None = Field(default=None, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=50_000)
    source: str | None = Field(default=None, max_length=500)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    expires_at: datetime | None = None


class MemoryOutput(MemoryInput):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    agent_id: int | None
    created_at: datetime
    updated_at: datetime


class OrchestratorRunInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=100_000)
    agent_ids: list[int] = Field(min_length=1, max_length=8)
    max_depth: int = Field(default=1, ge=1, le=3)
    max_steps: int = Field(default=8, ge=1, le=16)
    max_concurrency: int = Field(default=1, ge=1, le=8)
    max_tokens: int = Field(default=32768, ge=256, le=128_000)
    max_spend_usd: float = Field(default=1.0, ge=0.0, le=100.0)
    max_retries: int = Field(default=1, ge=0, le=3)


class OrchestratorStepOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    agent_id: int
    task_id: int | None
    sequence: int
    depth: int
    title: str
    prompt: str
    depends_on: list[int]
    status: str
    result_text: str | None
    error_message: str | None
    retry_count: int
    completed_at: datetime | None


class OrchestratorRunOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    title: str
    prompt: str
    status: str
    max_depth: int
    max_steps: int
    max_concurrency: int
    max_tokens: int
    max_spend_usd: float
    result_text: str | None
    error_type: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class WorkflowNodeInput(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    type: Literal["trigger", "agent", "condition", "api", "approval", "delay"]
    position: dict[str, float]
    data: dict = Field(default_factory=dict)


class WorkflowEdgeInput(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    source: str = Field(min_length=1, max_length=128)
    target: str = Field(min_length=1, max_length=128)
    sourceHandle: str | None = None
    label: str | None = None
    data: dict = Field(default_factory=dict)


class WorkflowInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=160)
    description: str = Field(default="", max_length=500)
    enabled: bool = True
    nodes: list[WorkflowNodeInput] = Field(default_factory=list, max_length=100)
    edges: list[WorkflowEdgeInput] = Field(default_factory=list, max_length=200)


class WorkflowOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    description: str
    enabled: bool
    current_version: int
    created_at: datetime
    updated_at: datetime


class WorkflowVersionOutput(BaseModel):
    id: int
    workflow_id: int
    organization_id: int
    version: int
    graph_json: dict
    created_at: datetime


class WorkflowExecutionInput(BaseModel):
    payload: dict = Field(default_factory=dict, max_length=100_000)


class WorkflowExecutionOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    workflow_id: int
    workflow_version_id: int
    trigger_payload: dict
    status: str
    celery_task_id: str | None
    result_json: dict | None
    error_type: str | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class WorkflowExecutionEventOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    execution_id: int
    node_id: str | None
    status: str
    message: str
    payload_json: dict | None
    created_at: datetime


class SeoWebsiteInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    domain: str = Field(min_length=3, max_length=253)
    niche: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, max_length=8)
    language: str = Field(default="en", max_length=16)
    target_audience: str | None = Field(default=None, max_length=20_000)


class SeoWebsiteOutput(SeoWebsiteInput):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class ResearchSourceInput(BaseModel):
    website_id: int | None = None
    title: str = Field(min_length=1, max_length=500)
    url: str = Field(min_length=8, max_length=2048)
    source_type: Literal["rss", "manual", "industry", "news", "api"]
    published_at: datetime | None = None
    excerpt: str | None = Field(default=None, max_length=20_000)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    verified: bool = False


class ResearchSourceOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    website_id: int | None
    title: str
    canonical_url: str
    source_type: str
    published_at: datetime | None
    retrieved_at: datetime
    excerpt: str | None
    confidence: float
    verified: bool


class RssIngestInput(BaseModel):
    website_id: int | None = None
    url: str = Field(min_length=8, max_length=2048)
    limit: int = Field(default=20, ge=1, le=100)


class KeywordInput(BaseModel):
    website_id: int | None = None
    keyword: str = Field(min_length=1, max_length=300)
    country: str = Field(default="US", min_length=2, max_length=8)
    language: str = Field(default="en", min_length=2, max_length=16)
    search_intent: Literal["informational", "commercial", "transactional", "navigational"] | None = None


class KeywordObservationInput(BaseModel):
    source_id: int | None = None
    observed_at: datetime | None = None
    search_volume: int | None = Field(default=None, ge=0)
    difficulty: float | None = Field(default=None, ge=0.0, le=100.0)
    cpc: float | None = Field(default=None, ge=0.0)
    competition: float | None = Field(default=None, ge=0.0, le=1.0)
    trend_direction: Literal["up", "down", "flat", "unknown"] | None = None
    serp_json: dict | None = None
    search_intent: Literal["informational", "commercial", "transactional", "navigational"] | None = None


class KeywordRecordOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    website_id: int | None
    keyword: str
    country: str
    language: str
    search_intent: str | None
    cluster_id: str | None
    is_long_tail: bool
    opportunity_score: float | None = None
    opportunity_inputs: dict = Field(default_factory=dict)
    latest_observation: dict | None = None


class KeywordObservationOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    keyword_id: int
    source_id: int | None
    observed_at: datetime
    search_volume: int | None
    difficulty: float | None
    cpc: float | None
    competition: float | None
    trend_direction: str | None
    serp_json: dict | None
    search_intent: str | None


class KeywordGapInput(BaseModel):
    website_id: int
    competitor_keywords: list[str] = Field(default_factory=list, max_length=1000)


class SeoNicheReportInput(BaseModel):
    website_id: int | None = None
    niche: str = Field(min_length=1, max_length=200)
    evidence: list[str] = Field(default_factory=list, max_length=100)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class SeoTrendObservationInput(BaseModel):
    website_id: int | None = None
    topic: str = Field(min_length=1, max_length=300)
    observation_type: Literal["verified", "prediction", "question", "seasonal"]
    direction: Literal["up", "down", "flat", "unknown"] | None = None
    evidence: dict = Field(default_factory=dict)
    source_id: int | None = None
    observed_at: datetime | None = None


class AppwriteStatusOutput(BaseModel):
    configured: bool
    project_id: str
    endpoint: str
    database_id: str
    bucket_id: str
    database_ready: bool
    bucket_ready: bool
    detail: str


class AppwriteProfileSyncInput(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)


class ImageGenerationInput(BaseModel):
    prompt: str = Field(min_length=12, max_length=3000)
    provider: Literal["openai", "cloudflare"] = "openai"
    category: Literal[
        "featured_image",
        "article_illustration",
        "infographic",
        "social_graphic",
        "thumbnail",
        "promotional",
    ]
    model_id: Literal[
        "gpt-image-2.6-flare",
        "gpt-image-2.6-sunburst",
        "@cf/black-forest-labs/flux-1-schnell",
    ] = "gpt-image-2.6-flare"
    size: Literal["1024x1024", "1536x1024", "1024x1536"] = "1536x1024"
    quality: Literal["low", "medium", "high"] = "medium"
    alt_text: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_provider_model(self):
        cloudflare_model = "@cf/black-forest-labs/flux-1-schnell"
        if self.provider == "cloudflare":
            if self.model_id != cloudflare_model:
                raise ValueError("Cloudflare Workers AI requires the configured FLUX.1 schnell model.")
            if self.size != "1024x1024":
                raise ValueError("Cloudflare FLUX.1 schnell uses its native square image size.")
            if len(self.prompt) > 2048:
                raise ValueError("Cloudflare image prompts must be 2048 characters or fewer.")
        elif self.model_id == cloudflare_model:
            raise ValueError("Select Cloudflare as the provider for the FLUX.1 schnell model.")
        return self


class ImageProviderOption(BaseModel):
    provider: Literal["openai", "cloudflare"]
    display_name: str
    configured: bool
    model_ids: list[str]


class CloudflareImageConnectionOutput(BaseModel):
    connected: bool
    model_id: str


class ImageGenerationJobOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    model_id: str
    prompt: str
    category: str
    size: str
    quality: str
    alt_text: str | None
    status: str
    error_type: str | None
    error_message: str | None
    asset_id: int | None
    created_at: datetime
    completed_at: datetime | None


class MediaAssetOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    prompt: str
    mime_type: str
    size_bytes: int
    width: int
    height: int
    category: str
    alt_text: str | None
    provider: str
    model_id: str
    attribution: str
    image_url: str
    created_at: datetime


class MediaAssetAltTextInput(BaseModel):
    alt_text: str | None = Field(default=None, max_length=500)


class WordPressConnectionInput(BaseModel):
    base_url: str = Field(min_length=8, max_length=2048)
    username: str = Field(min_length=1, max_length=255)
    application_password: SecretStr = Field(min_length=8, max_length=255)


class WordPressConnectionOutput(BaseModel):
    website_id: int
    website_name: str
    domain: str
    base_url: str
    username: str
    credential_configured: bool
    enabled: bool
    connection_status: Literal["untested", "connected", "failed", "disabled"]
    last_error: str | None
    last_validated_at: datetime | None


class WordPressPublishInput(BaseModel):
    mode: Literal["draft", "schedule"] = "draft"
    scheduled_at: datetime | None = None

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.mode == "schedule":
            if self.scheduled_at is None or self.scheduled_at.tzinfo is None:
                raise ValueError("Scheduled publishing requires a timezone-aware date and time")
            if self.scheduled_at <= datetime.now(self.scheduled_at.tzinfo):
                raise ValueError("Scheduled publishing time must be in the future")
        elif self.scheduled_at is not None:
            raise ValueError("Draft publishing cannot include a scheduled time")
        return self


class WordPressPublishingJobOutput(BaseModel):
    id: int
    website_id: int
    article_id: int
    mode: Literal["draft", "schedule"]
    scheduled_at: datetime | None
    status: Literal["Queued", "Publishing", "Drafted", "Scheduled", "Published", "Failed"]
    wordpress_post_id: int | None
    wordpress_post_url: str | None
    error_type: str | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class ContentArticleCreateInput(BaseModel):
    website_id: int
    keyword_id: int | None = None
    agent_id: int
    source_ids: list[int] = Field(min_length=1, max_length=8)
    working_title: str = Field(min_length=3, max_length=300)
    brief: str = Field(min_length=20, max_length=6000)
    target_word_count: int = Field(default=1000, ge=300, le=3000)


class ContentArticleUpdateInput(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=300)
    seo_title: str | None = Field(default=None, min_length=3, max_length=120)
    meta_description: str | None = Field(default=None, min_length=20, max_length=320)
    body_markdown: str | None = Field(default=None, min_length=1, max_length=100_000)
    change_summary: str = Field(min_length=1, max_length=500)


class ContentFactCheckUpdateInput(BaseModel):
    claim: str = Field(min_length=10, max_length=2000)
    status: Literal["Verified", "Unsupported", "Unclear"]
    evidence_source_id: int | None = None
    reviewer_note: str | None = Field(default=None, max_length=2000)


class ContentArticleSummaryOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    website_id: int
    keyword_id: int | None
    agent_id: int | None
    agent_task_id: int | None
    celery_task_id: str | None
    working_title: str
    brief: str
    target_word_count: int
    title: str | None
    seo_title: str | None
    meta_description: str | None
    status: str
    error_type: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class ContentSourceOutput(BaseModel):
    id: int
    title: str
    canonical_url: str
    source_type: str
    verified: bool
    confidence: float


class ContentFactCheckOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    claim: str
    status: str
    evidence_source_id: int | None
    reviewer_note: str | None
    reviewed_by_user_id: int | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ContentArticleOutput(ContentArticleSummaryOutput):
    outline: list[str]
    body_markdown: str | None
    quality_report: dict | None
    sources: list[ContentSourceOutput]
    fact_checks: list[ContentFactCheckOutput]


class ContentRevisionOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    article_id: int
    revision_number: int
    title: str
    seo_title: str
    meta_description: str
    outline: list[str]
    body_markdown: str
    change_summary: str
    created_by_user_id: int | None
    created_at: datetime

