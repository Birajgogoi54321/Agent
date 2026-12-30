const apiUrl = "";

export type User = {
  id: number;
  organization_id: number;
  email: string;
  created_at: string;
};

export type WorkspaceSettings = {
  theme: "dark" | "light";
  time_zone: string;
  locale: string;
  updated_at: string;
};

export type ProviderName = "anthropic" | "gemini" | "openai" | "groq" | "openrouter" | "mistral";

export type ProviderConfig = {
  provider: ProviderName;
  enabled: boolean;
  default_model: string | null;
  credential_configured: boolean;
  masked_credential: string | null;
  connection_status: "untested" | "connected" | "failed" | "disabled";
  model_discovery_available: boolean;
  connection_status_detail: "untested" | "connected" | "failed" | "disabled";
  last_validated_at: string | null;
  last_error: string | null;
  fallback_provider: ProviderName | null;
};

export type AIModel = {
  provider: ProviderName;
  model_id: string;
  display_name: string | null;
  context_window: number | null;
  supports_tools: boolean | null;
  supports_structured_output: boolean | null;
  discovered_at: string;
};

export type Agent = {
  id: number;
  organization_id: number;
  name: string;
  description: string;
  department: string;
  role: string;
  system_instructions: string;
  provider: ProviderName | null;
  model_id: string | null;
  status: string;
  max_execution_seconds: number;
  max_tokens: number;
  max_concurrency: number;
  max_spend_usd: number;
  template: string | null;
  allowed_tools: string[];
  permission_profile: "read_only" | "draft_only" | "publish_with_approval";
  memory_enabled: boolean;
  max_depth: number;
  created_at: string;
  updated_at: string;
};

export type AgentTask = {
  id: number;
  agent_id: number;
  organization_id: number;
  title: string;
  prompt: string;
  status: string;
  provider: ProviderName | null;
  model_id: string | null;
  result_text: string | null;
  error_type: string | null;
  error_message: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  estimated_cost_usd: number | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
};

export type MemoryRecord = {
  id: number;
  organization_id: number;
  agent_id: number | null;
  category: "user" | "website" | "agent" | "project" | "research" | "task";
  scope_id: string | null;
  title: string;
  content: string;
  source: string | null;
  confidence: number;
  expires_at: string | null;
  created_at: string;
  updated_at: string;
};

export type OrchestratorRun = {
  id: number;
  organization_id: number;
  title: string;
  prompt: string;
  status: string;
  max_depth: number;
  max_steps: number;
  max_concurrency: number;
  max_tokens: number;
  max_spend_usd: number;
  result_text: string | null;
  error_type: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
};

export type OrchestratorStep = {
  id: number;
  agent_id: number;
  task_id: number | null;
  sequence: number;
  depth: number;
  title: string;
  prompt: string;
  depends_on: number[];
  status: string;
  result_text: string | null;
  error_message: string | null;
  retry_count: number;
  completed_at: string | null;
};

export type WorkflowNode = {
  id: string;
  type: "trigger" | "agent" | "condition" | "api" | "approval" | "delay";
  position: { x: number; y: number };
  data: Record<string, unknown>;
};

export type WorkflowEdge = {
  id: string;
  source: string;
  target: string;
  sourceHandle?: string | null;
  label?: string | null;
  data?: Record<string, unknown>;
};

export type Workflow = {
  id: number;
  name: string;
  slug: string;
  description: string;
  enabled: boolean;
  current_version: number;
  created_at: string;
  updated_at: string;
};

export type WorkflowVersion = {
  id: number;
  workflow_id: number;
  organization_id: number;
  version: number;
  graph_json: { nodes: WorkflowNode[]; edges: WorkflowEdge[] };
  created_at: string;
};

export type WorkflowExecution = {
  id: number;
  organization_id: number;
  workflow_id: number;
  workflow_version_id: number;
  trigger_payload: Record<string, unknown>;
  status: string;
  celery_task_id: string | null;
  result_json: Record<string, unknown> | null;
  error_type: string | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
};

export type WorkflowExecutionEvent = {
  id: number;
  organization_id: number;
  execution_id: number;
  node_id: string | null;
  status: string;
  message: string;
  payload_json: Record<string, unknown> | null;
  created_at: string;
};

export type AppwriteStatus = {
  configured: boolean;
  project_id: string;
  endpoint: string;
  database_id: string;
  bucket_id: string;
  database_ready: boolean;
  bucket_ready: boolean;
  detail: string;
};

export type ImageProvider = "openai" | "cloudflare";

export type ImageProviderOption = {
  provider: ImageProvider;
  display_name: string;
  configured: boolean;
  model_ids: string[];
};

export type ImageGenerationJob = {
  id: number;
  provider: ImageProvider;
  model_id: string;
  prompt: string;
  category: string;
  size: string;
  quality: string;
  alt_text: string | null;
  status: string;
  error_type: string | null;
  error_message: string | null;
  asset_id: number | null;
  created_at: string;
  completed_at: string | null;
};

export type MediaAsset = {
  id: number;
  name: string;
  prompt: string;
  mime_type: string;
  size_bytes: number;
  width: number;
  height: number;
  category: string;
  alt_text: string | null;
  provider: ImageProvider;
  model_id: string;
  attribution: string;
  image_url: string;
  created_at: string;
};

export type SeoWebsite = {
  id: number;
  name: string;
  domain: string;
  niche: string | null;
  country: string | null;
  language: string;
  target_audience: string | null;
  created_at: string;
  updated_at: string;
};

export type ResearchSource = {
  id: number;
  organization_id: number;
  website_id: number | null;
  title: string;
  canonical_url: string;
  source_type: string;
  published_at: string | null;
  retrieved_at: string;
  excerpt: string | null;
  confidence: number;
  verified: boolean;
};

export type ContentArticleSummary = {
  id: number;
  organization_id: number;
  website_id: number;
  keyword_id: number | null;
  agent_id: number | null;
  agent_task_id: number | null;
  celery_task_id: string | null;
  working_title: string;
  brief: string;
  target_word_count: number;
  title: string | null;
  seo_title: string | null;
  meta_description: string | null;
  status: string;
  error_type: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
};

export type ContentSource = {
  id: number;
  title: string;
  canonical_url: string;
  source_type: string;
  verified: boolean;
  confidence: number;
};

export type ContentFactCheck = {
  id: number;
  claim: string;
  status: string;
  evidence_source_id: number | null;
  reviewer_note: string | null;
  reviewed_by_user_id: number | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
};

export type ContentArticle = ContentArticleSummary & {
  outline: string[];
  body_markdown: string | null;
  quality_report: {
    passed: boolean;
    score: number;
    word_count: number;
    target_word_count: number;
    checked_items: Array<{
      id: string;
      label: string;
      severity: "blocking" | "warning";
      passed: boolean;
      detail: string;
    }>;
  } | null;
  sources: ContentSource[];
  fact_checks: ContentFactCheck[];
};

export type ContentRevision = {
  id: number;
  article_id: number;
  revision_number: number;
  title: string;
  seo_title: string;
  meta_description: string;
  outline: string[];
  body_markdown: string;
  change_summary: string;
  created_by_user_id: number | null;
  created_at: string;
};

export type WordPressConnection = {
  website_id: number;
  website_name: string;
  domain: string;
  base_url: string;
  username: string;
  credential_configured: boolean;
  enabled: boolean;
  connection_status: "untested" | "connected" | "failed" | "disabled";
  last_error: string | null;
  last_validated_at: string | null;
};

export type WordPressPublishingJob = {
  id: number;
  website_id: number;
  article_id: number;
  mode: "draft" | "schedule";
  scheduled_at: string | null;
  status: "Queued" | "Publishing" | "Drafted" | "Scheduled" | "Published" | "Failed";
  wordpress_post_id: number | null;
  wordpress_post_url: string | null;
  error_type: string | null;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
};

export type KeywordRecord = {
  id: number;
  organization_id: number;
  website_id: number | null;
  keyword: string;
  country: string;
  language: string;
  search_intent: string | null;
  cluster_id: string | null;
  is_long_tail: boolean;
  opportunity_score: number | null;
  opportunity_inputs: Record<string, unknown>;
  latest_observation: Record<string, unknown> | null;
};

export type ProviderAuditEvent = {
  id: number;
  action: string;
  resource_id: string | null;
  created_at: string;
};

type ApiError = {
  detail?: string;
};

export class ApiRequestError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ApiRequestError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiUrl}${path}`, {
      ...init,
      credentials: "include",
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiRequestError("Could not reach the API. Check that the backend is running.", 0);
  }

  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as ApiError;
    throw new ApiRequestError(body.detail ?? "The request could not be completed.", response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  health: () => request<{ status: string }>("/api/health"),
  me: () => request<User>("/api/auth/me"),
  settings: () => request<WorkspaceSettings>("/api/settings"),
  updateSettings: (settings: Pick<WorkspaceSettings, "theme" | "time_zone" | "locale">) =>
    request<WorkspaceSettings>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(settings),
    }),
  providers: () => request<ProviderConfig[]>("/api/providers"),
  providerAudit: () => request<ProviderAuditEvent[]>("/api/providers/audit"),
  configureProvider: (
    provider: ProviderName,
    settings: { api_key?: string; enabled: boolean; default_model: string | null },
  ) =>
    request<ProviderConfig>(`/api/providers/${provider}`, {
      method: "PUT",
      body: JSON.stringify(settings),
    }),
  deleteProviderCredential: (provider: ProviderName) =>
    request<void>(`/api/providers/${provider}/credential`, { method: "DELETE" }),
  deleteProvider: (provider: ProviderName) =>
    request<void>(`/api/providers/${provider}`, { method: "DELETE" }),
  testProvider: (provider: ProviderName) =>
    request<ProviderConfig>(`/api/providers/${provider}/test`, { method: "POST" }),
  providerModels: () => request<AIModel[]>("/api/providers/models"),
  configureProviderFallback: (
    provider: ProviderName,
    fallbackProvider: ProviderName | null,
  ) =>
    request<ProviderConfig>(`/api/providers/${provider}`, {
      method: "PUT",
      body: JSON.stringify({ fallback_provider: fallbackProvider }),
    }),
  agents: () => request<Agent[]>("/api/agents"),
  createAgent: (agent: Omit<Agent, "id" | "organization_id" | "status" | "created_at" | "updated_at">) =>
    request<Agent>("/api/agents", { method: "POST", body: JSON.stringify(agent) }),
  executeAgentTask: (agentId: number, title: string, prompt: string) =>
    request<AgentTask>(`/api/agents/${agentId}/tasks`, {
      method: "POST",
      body: JSON.stringify({ title, prompt }),
    }),
  agentTasks: (agentId: number) =>
    request<AgentTask[]>(`/api/agents/${agentId}/tasks`),
  memory: (query?: { category?: string; scope_id?: string; search?: string; agent_id?: number }) => {
    const params = new URLSearchParams();
    if (query?.category) params.set("category", query.category);
    if (query?.scope_id) params.set("scope_id", query.scope_id);
    if (query?.search) params.set("query", query.search);
    if (query?.agent_id) params.set("agent_id", String(query.agent_id));
    return request<MemoryRecord[]>(`/api/memory${params.size ? `?${params.toString()}` : ""}`);
  },
  createMemory: (record: {
    category: MemoryRecord["category"];
    scope_id: string | null;
    title: string;
    content: string;
    source: string | null;
    confidence: number;
  }, agentId?: number) =>
    request<MemoryRecord>(`/api/memory${agentId ? `?agent_id=${agentId}` : ""}`, {
      method: "POST",
      body: JSON.stringify(record),
    }),
  deleteMemory: (memoryId: number) =>
    request<void>(`/api/memory/${memoryId}`, { method: "DELETE" }),
  orchestratorRuns: () =>
    request<OrchestratorRun[]>("/api/orchestrator/runs"),
  createOrchestratorRun: (input: {
    title: string;
    prompt: string;
    agent_ids: number[];
    max_depth: number;
    max_steps: number;
    max_concurrency: number;
    max_tokens: number;
    max_spend_usd: number;
    max_retries: number;
  }) =>
    request<OrchestratorRun>("/api/orchestrator/runs", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  orchestratorSteps: (runId: number) =>
    request<OrchestratorStep[]>(`/api/orchestrator/runs/${runId}/steps`),
  workflows: () =>
    request<Workflow[]>("/api/workflows"),
  createWorkflow: (input: {
    name: string;
    slug?: string;
    description: string;
    enabled: boolean;
    nodes: WorkflowNode[];
    edges: WorkflowEdge[];
  }) =>
    request<Workflow>("/api/workflows", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  updateWorkflow: (workflowId: number, input: {
    name: string;
    slug?: string;
    description: string;
    enabled: boolean;
    nodes: WorkflowNode[];
    edges: WorkflowEdge[];
  }) =>
    request<Workflow>(`/api/workflows/${workflowId}`, {
      method: "PUT",
      body: JSON.stringify(input),
    }),
  deleteWorkflow: (workflowId: number) =>
    request<void>(`/api/workflows/${workflowId}`, { method: "DELETE" }),
  workflowVersions: (workflowId: number) =>
    request<WorkflowVersion[]>(`/api/workflows/${workflowId}/versions`),
  executeWorkflow: (workflowId: number, payload: Record<string, unknown>) =>
    request<WorkflowExecution>(`/api/workflows/${workflowId}/executions`, {
      method: "POST",
      body: JSON.stringify({ payload }),
    }),
  workflowExecutions: (workflowId: number) =>
    request<WorkflowExecution[]>(`/api/workflows/${workflowId}/executions`),
  workflowExecutionEvents: (executionId: number) =>
    request<WorkflowExecutionEvent[]>(`/api/workflows/executions/${executionId}/events`),
  resumeWorkflowExecution: (executionId: number) =>
    request<WorkflowExecution>(`/api/workflows/executions/${executionId}/resume`, { method: "POST" }),
  seoWebsites: () =>
    request<SeoWebsite[]>("/api/seo/websites"),
  createSeoWebsite: (input: {
    name: string;
    domain: string;
    niche: string | null;
    country: string | null;
    language: string;
    target_audience: string | null;
  }) =>
    request<SeoWebsite>("/api/seo/websites", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  seoSources: (websiteId?: number) =>
    request<ResearchSource[]>(`/api/seo/sources${websiteId ? `?website_id=${websiteId}` : ""}`),
  createSeoSource: (input: {
    website_id: number | null;
    title: string;
    url: string;
    source_type: "rss" | "manual" | "industry" | "news" | "api";
    published_at: string | null;
    excerpt: string | null;
    confidence: number;
    verified: boolean;
  }) =>
    request<ResearchSource>("/api/seo/sources", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  ingestRss: (input: { website_id: number | null; url: string; limit: number }) =>
    request<ResearchSource[]>("/api/seo/sources/rss", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  seoKeywords: (websiteId?: number) => {
    const params = websiteId ? `?website_id=${websiteId}` : "";
    return request<KeywordRecord[]>(`/api/seo/keywords${params}`);
  },
  createSeoKeyword: (input: {
    website_id: number | null;
    keyword: string;
    country: string;
    language: string;
    search_intent: "informational" | "commercial" | "transactional" | "navigational" | null;
  }) =>
    request<KeywordRecord>("/api/seo/keywords", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  createKeywordObservation: (
    keywordId: number,
    input: {
      source_id: number | null;
      observed_at: string | null;
      search_volume: number | null;
      difficulty: number | null;
      cpc: number | null;
      competition: number | null;
      trend_direction: "up" | "down" | "flat" | "unknown" | null;
      serp_json: Record<string, unknown> | null;
      search_intent: "informational" | "commercial" | "transactional" | "navigational" | null;
    },
  ) =>
    request<Record<string, unknown>>(`/api/seo/keywords/${keywordId}/observations`, {
      method: "POST",
      body: JSON.stringify(input),
    }),
  seoClusters: (websiteId?: number) =>
    request<Array<{ cluster_id: string; keyword_count: number; keywords: string[]; method: string }>>(
      `/api/seo/clusters${websiteId ? `?website_id=${websiteId}` : ""}`,
    ),
  seoKeywordGap: (websiteId: number, competitorKeywords: string[]) =>
    request<Record<string, unknown>>("/api/seo/gap-analysis", {
      method: "POST",
      body: JSON.stringify({ website_id: websiteId, competitor_keywords: competitorKeywords }),
    }),
  seoTrends: (websiteId?: number) =>
    request<Array<Record<string, unknown>>>(`/api/seo/trends${websiteId ? `?website_id=${websiteId}` : ""}`),
  contentArticles: (websiteId?: number) =>
    request<ContentArticleSummary[]>(
      `/api/content/articles${websiteId ? `?website_id=${websiteId}` : ""}`,
    ),
  contentArticle: (articleId: number) =>
    request<ContentArticle>(`/api/content/articles/${articleId}`),
  createContentArticle: (input: {
    website_id: number;
    keyword_id: number | null;
    agent_id: number;
    source_ids: number[];
    working_title: string;
    brief: string;
    target_word_count: number;
  }) =>
    request<ContentArticleSummary>("/api/content/articles", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  retryContentArticle: (articleId: number) =>
    request<ContentArticleSummary>(`/api/content/articles/${articleId}/retry`, {
      method: "POST",
    }),
  updateContentArticle: (
    articleId: number,
    input: {
      title?: string;
      seo_title?: string;
      meta_description?: string;
      body_markdown?: string;
      change_summary: string;
    },
  ) =>
    request<ContentArticle>(`/api/content/articles/${articleId}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    }),
  contentRevisions: (articleId: number) =>
    request<ContentRevision[]>(`/api/content/articles/${articleId}/revisions`),
  runContentQualityCheck: (articleId: number) =>
    request<ContentArticle>(`/api/content/articles/${articleId}/quality-check`, {
      method: "POST",
    }),
  reviewContentFactCheck: (
    articleId: number,
    factCheckId: number,
    input: {
      claim: string;
      status: "Verified" | "Unsupported" | "Unclear";
      evidence_source_id: number | null;
      reviewer_note: string | null;
    },
  ) =>
    request<ContentArticle>(
      `/api/content/articles/${articleId}/fact-checks/${factCheckId}`,
      { method: "PUT", body: JSON.stringify(input) },
    ),
  approveContentArticle: (articleId: number) =>
    request<ContentArticle>(`/api/content/articles/${articleId}/approve`, {
      method: "POST",
    }),
  wordpressSites: () =>
    request<WordPressConnection[]>("/api/wordpress/sites"),
  configureWordPressSite: (
    websiteId: number,
    input: { base_url: string; username: string; application_password: string },
  ) =>
    request<WordPressConnection>(`/api/wordpress/sites/${websiteId}`, {
      method: "PUT",
      body: JSON.stringify(input),
    }),
  testWordPressSite: (websiteId: number) =>
    request<WordPressConnection>(`/api/wordpress/sites/${websiteId}/test`, {
      method: "POST",
    }),
  disconnectWordPressSite: (websiteId: number) =>
    request<void>(`/api/wordpress/sites/${websiteId}`, {
      method: "DELETE",
    }),
  publishToWordPress: (
    articleId: number,
    input: { mode: "draft" | "schedule"; scheduled_at: string | null },
  ) =>
    request<WordPressPublishingJob>(`/api/wordpress/articles/${articleId}/publish`, {
      method: "POST",
      body: JSON.stringify(input),
    }),
  wordpressPublishingJobs: (websiteId?: number) =>
    request<WordPressPublishingJob[]>(
      `/api/wordpress/publishing-jobs${websiteId ? `?website_id=${websiteId}` : ""}`,
    ),
  publishToWordPressRetry: (jobId: number) =>
    request<WordPressPublishingJob>(`/api/wordpress/publishing-jobs/${jobId}/retry`, {
      method: "POST",
    }),
  appwriteStatus: () =>
    request<AppwriteStatus>("/api/appwrite/status"),
  generateImage: (input: {
    prompt: string;
    provider: ImageProvider;
    category: string;
    model_id: string;
    size: string;
    quality: string;
    alt_text: string | null;
  }) =>
    request<ImageGenerationJob>("/api/images/generations", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  imageProviders: () => request<ImageProviderOption[]>("/api/images/providers"),
  testCloudflareImageProvider: () =>
    request<{ connected: boolean; model_id: string }>("/api/images/providers/cloudflare/test", {
      method: "POST",
    }),
  imageGenerations: () => request<ImageGenerationJob[]>("/api/images/generations"),
  mediaAssets: () => request<MediaAsset[]>("/api/images/assets"),
  updateMediaAltText: (assetId: number, altText: string | null) =>
    request<MediaAsset>(`/api/images/assets/${assetId}`, {
      method: "PATCH",
      body: JSON.stringify({ alt_text: altText }),
    }),
  imageFileUrl: (assetId: number) => `${apiUrl}/api/images/assets/${assetId}/file`,
  syncAppwriteProfile: (displayName?: string) =>
    request<{
      synced: boolean;
      appwrite_user_id: string;
      organization_id: string;
      email: string;
      display_name: string;
      jwt: string;
    }>(
      "/api/appwrite/profile-sync",
      {
        method: "POST",
        body: JSON.stringify({
          display_name: displayName,
        }),
      },
    ),
  login: (email: string, password: string) =>
    request<User>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  register: (email: string, password: string) =>
    request<User>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  logout: () =>
    request<void>("/api/auth/logout", {
      method: "POST",
    }),
};

