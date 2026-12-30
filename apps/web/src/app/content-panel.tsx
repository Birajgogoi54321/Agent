"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  Agent,
  ContentArticle,
  ContentArticleSummary,
  ContentRevision,
  KeywordRecord,
  ResearchSource,
  SeoWebsite,
  api,
} from "@/lib/api";

type FactDraft = {
  claim: string;
  status: "Verified" | "Unsupported" | "Unclear";
  evidenceSourceId: string;
  reviewerNote: string;
};

const activeStatuses = new Set(["Queued", "Generating"]);

export function ContentPanel() {
  const [websites, setWebsites] = useState<SeoWebsite[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [sources, setSources] = useState<ResearchSource[]>([]);
  const [keywords, setKeywords] = useState<KeywordRecord[]>([]);
  const [articles, setArticles] = useState<ContentArticleSummary[]>([]);
  const [revisions, setRevisions] = useState<ContentRevision[]>([]);
  const [websiteId, setWebsiteId] = useState("");
  const [agentId, setAgentId] = useState("");
  const [keywordId, setKeywordId] = useState("");
  const [sourceIds, setSourceIds] = useState<number[]>([]);
  const [workingTitle, setWorkingTitle] = useState("");
  const [brief, setBrief] = useState("");
  const [targetWordCount, setTargetWordCount] = useState(1000);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [article, setArticle] = useState<ContentArticle | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editSeoTitle, setEditSeoTitle] = useState("");
  const [editMetaDescription, setEditMetaDescription] = useState("");
  const [editBody, setEditBody] = useState("");
  const [changeSummary, setChangeSummary] = useState("");
  const [factDrafts, setFactDrafts] = useState<Record<number, FactDraft>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const reloadArticles = useCallback(async (selectedWebsiteId: string) => {
    const records = await api.contentArticles(
      selectedWebsiteId ? Number(selectedWebsiteId) : undefined,
    );
    setArticles(records);
  }, []);

  useEffect(() => {
    void Promise.all([api.seoWebsites(), api.agents()])
      .then(([savedWebsites, savedAgents]) => {
        setWebsites(savedWebsites);
        setAgents(savedAgents);
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load content workspace.");
      });
  }, []);

  useEffect(() => {
    if (!websiteId) {
      setSources([]);
      setKeywords([]);
      setArticles([]);
      setSelectedId(null);
      setArticle(null);
      return;
    }
    setSelectedId(null);
    setArticle(null);
    setRevisions([]);
    setError("");
    void Promise.all([
      api.seoSources(Number(websiteId)),
      api.seoKeywords(Number(websiteId)),
      api.contentArticles(Number(websiteId)),
    ])
      .then(([savedSources, savedKeywords, savedArticles]) => {
        setSources(savedSources);
        setKeywords(savedKeywords);
        setArticles(savedArticles);
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load website research.");
      });
  }, [websiteId]);

  useEffect(() => {
    if (selectedId === null) {
      setArticle(null);
      setRevisions([]);
      return;
    }
    void Promise.all([api.contentArticle(selectedId), api.contentRevisions(selectedId)])
      .then(([savedArticle, savedRevisions]) => {
        setArticle(savedArticle);
        setRevisions(savedRevisions);
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load article details.");
      });
  }, [selectedId]);

  useEffect(() => {
    if (!article) return;
    setEditTitle(article.title ?? "");
    setEditSeoTitle(article.seo_title ?? "");
    setEditMetaDescription(article.meta_description ?? "");
    setEditBody(article.body_markdown ?? "");
    setFactDrafts(Object.fromEntries(article.fact_checks.map((fact) => [
      fact.id,
      {
        claim: fact.claim,
        status: fact.status === "Verified" || fact.status === "Unsupported" || fact.status === "Unclear"
          ? fact.status
          : "Unclear",
        evidenceSourceId: fact.evidence_source_id ? String(fact.evidence_source_id) : "",
        reviewerNote: fact.reviewer_note ?? "",
      },
    ])));
  }, [article]);

  useEffect(() => {
    if (!articles.some((item) => activeStatuses.has(item.status))) return;
    const timer = window.setInterval(() => {
      void reloadArticles(websiteId).catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not refresh article status.");
      });
      if (selectedId !== null) {
        void api.contentArticle(selectedId).then(setArticle).catch((reason: unknown) => {
          setError(reason instanceof Error ? reason.message : "Could not refresh article details.");
        });
      }
    }, 4000);
    return () => window.clearInterval(timer);
  }, [articles, reloadArticles, selectedId, websiteId]);

  async function createArticle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const created = await api.createContentArticle({
        website_id: Number(websiteId),
        keyword_id: keywordId ? Number(keywordId) : null,
        agent_id: Number(agentId),
        source_ids: sourceIds,
        working_title: workingTitle,
        brief,
        target_word_count: targetWordCount,
      });
      setArticles((current) => [created, ...current.filter((item) => item.id !== created.id)]);
      setSelectedId(created.id);
      setWorkingTitle("");
      setBrief("");
      setSourceIds([]);
      setNotice("Article generation queued. Status updates come from the backend worker.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not queue article generation.");
    } finally {
      setBusy(false);
    }
  }

  async function saveArticle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!article) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const saved = await api.updateContentArticle(article.id, {
        title: editTitle,
        seo_title: editSeoTitle,
        meta_description: editMetaDescription,
        body_markdown: editBody,
        change_summary: changeSummary || "Editor revision",
      });
      setArticle(saved);
      setRevisions(await api.contentRevisions(saved.id));
      await reloadArticles(websiteId);
      setChangeSummary("");
      setNotice("Revision saved. Previous fact checks were reset for review.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save article revision.");
    } finally {
      setBusy(false);
    }
  }

  async function runQualityCheck() {
    if (!article) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const checked = await api.runContentQualityCheck(article.id);
      setArticle(checked);
      await reloadArticles(websiteId);
      setNotice(checked.quality_report?.passed
        ? "Blocking quality checks passed. Human fact review is still required."
        : "Quality check found blocking issues. Revise the article before approval.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not run quality checks.");
    } finally {
      setBusy(false);
    }
  }

  async function retryArticle() {
    if (!article) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const retried = await api.retryContentArticle(article.id);
      setArticles((current) => [retried, ...current.filter((item) => item.id !== retried.id)]);
      setArticle(await api.contentArticle(retried.id));
      setNotice("Article generation was re-queued.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not retry article generation.");
    } finally {
      setBusy(false);
    }
  }

  async function saveFactCheck(factCheckId: number) {
    if (!article) return;
    const draft = factDrafts[factCheckId];
    if (!draft) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const saved = await api.reviewContentFactCheck(article.id, factCheckId, {
        claim: draft.claim,
        status: draft.status,
        evidence_source_id: draft.evidenceSourceId ? Number(draft.evidenceSourceId) : null,
        reviewer_note: draft.reviewerNote || null,
      });
      setArticle(saved);
      setNotice("Fact-check review saved.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save fact-check review.");
    } finally {
      setBusy(false);
    }
  }

  async function approveArticle() {
    if (!article) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const saved = await api.approveContentArticle(article.id);
      setArticle(saved);
      await reloadArticles(websiteId);
      setNotice("Article approved. It has not been published.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not approve article.");
    } finally {
      setBusy(false);
    }
  }

  function updateFactDraft(factCheckId: number, patch: Partial<FactDraft>) {
    setFactDrafts((current) => ({
      ...current,
      [factCheckId]: {
        ...(current[factCheckId] ?? {
          claim: "",
          status: "Unclear" as const,
          evidenceSourceId: "",
          reviewerNote: "",
        }),
        ...patch,
      },
    }));
  }

  function loadRevision(revision: ContentRevision) {
    setEditTitle(revision.title);
    setEditSeoTitle(revision.seo_title);
    setEditMetaDescription(revision.meta_description);
    setEditBody(revision.body_markdown);
    setChangeSummary(`Based on revision ${revision.revision_number}`);
  }

  const selectedAgent = agents.find((agent) => String(agent.id) === agentId);
  const canEdit = article !== null
    && ["Draft", "NeedsReview", "NeedsRevision"].includes(article.status);
  const canApprove = article?.status === "NeedsReview"
    && article.quality_report?.passed === true
    && article.fact_checks.every((fact) => fact.status === "Verified");
  const retryAgent = article?.agent_id
    ? agents.find((agent) => agent.id === article.agent_id)
    : undefined;
  const retryReference = article?.status === "Generating"
    ? article.updated_at
    : article?.created_at;
  const retryDelayMs = article?.status === "Queued"
    ? 120_000
    : ((retryAgent?.max_execution_seconds ?? 900) + 60) * 1000;
  const retryAvailable = article?.status === "Failed"
    || ((article?.status === "Queued" || article?.status === "Generating")
      && retryReference !== undefined
      && Date.now() - new Date(retryReference).getTime() > retryDelayMs);

  return (
    <div className="dashboard management-page">
      <div className="welcome-row">
        <div>
          <p className="eyebrow">SOURCE-GROUNDED ARTICLE WORKFLOW</p>
          <h1>Content Studio<span className="greeting-dot">.</span></h1>
          <p className="welcome-copy">Generate from saved research, inspect quality, review facts, and retain every revision.</p>
        </div>
        <span className="phase-badge"><span /> PHASE 07 <b>CONTENT PRODUCTION</b></span>
      </div>
      {error && <div className="form-error management-message" role="alert">{error}</div>}
      {notice && <div className="success-message management-message" role="status">{notice}</div>}
      <div className="content-layout">
        <form className="panel content-compose" onSubmit={(event) => void createArticle(event)}>
          <div className="panel-heading">
            <div><h2>New research article</h2><p>Uses your configured agent and saved source excerpts</p></div>
            <span className="panel-icon">✎</span>
          </div>
          <label htmlFor="content-website">Website</label>
          <select id="content-website" required value={websiteId} onChange={(event) => {
            setWebsiteId(event.target.value);
            setSourceIds([]);
            setKeywordId("");
          }}>
            <option value="">Select a website</option>
            {websites.map((site) => <option key={site.id} value={site.id}>{site.name} · {site.domain}</option>)}
          </select>
          <label htmlFor="content-agent">Content agent</label>
          <select id="content-agent" required value={agentId} onChange={(event) => setAgentId(event.target.value)}>
            <option value="">Select an agent</option>
            {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name} · {agent.status}</option>)}
          </select>
          {selectedAgent && (
            <p className="content-hint">
              {selectedAgent.provider && selectedAgent.model_id
                ? `Exact model: ${selectedAgent.provider}/${selectedAgent.model_id}`
                : "This agent needs a validated provider and exact model before generation."}
            </p>
          )}
          <label htmlFor="content-keyword">Primary keyword (optional)</label>
          <select id="content-keyword" value={keywordId} onChange={(event) => setKeywordId(event.target.value)}>
            <option value="">Use the article topic</option>
            {keywords.map((record) => <option key={record.id} value={record.id}>{record.keyword}</option>)}
          </select>
          <label htmlFor="content-title">Working title</label>
          <input id="content-title" required minLength={3} maxLength={300} value={workingTitle} onChange={(event) => setWorkingTitle(event.target.value)} />
          <label htmlFor="content-brief">Article brief</label>
          <textarea id="content-brief" required minLength={20} maxLength={6000} value={brief} onChange={(event) => setBrief(event.target.value)} placeholder="Audience, intent, angle, and requirements" />
          <label htmlFor="content-word-count">Target words</label>
          <input id="content-word-count" type="number" min={300} max={3000} step={100} value={targetWordCount} onChange={(event) => setTargetWordCount(Number(event.target.value))} />
          <fieldset className="content-source-picker">
            <legend>Research sources (required)</legend>
            {sources.filter((source) => source.excerpt?.trim()).map((source) => (
              <label className="content-source-option" key={source.id}>
                <input
                  type="checkbox"
                  checked={sourceIds.includes(source.id)}
                  onChange={(event) => setSourceIds((current) => event.target.checked
                    ? [...current, source.id]
                    : current.filter((id) => id !== source.id))}
                />
                <span><strong>{source.title}</strong><small>{source.source_type} · {source.verified ? "source verified" : "not source-verified"}</small></span>
              </label>
            ))}
            {sources.filter((source) => source.excerpt?.trim()).length === 0 && (
              <p className="content-hint">No source excerpts are available for this website. Add research in SEO Intelligence first.</p>
            )}
          </fieldset>
          <button className="primary-button provider-save" disabled={busy || !websiteId || !agentId || sourceIds.length === 0}>
            {busy ? "Working…" : "Queue article generation"}
          </button>
          <p className="content-hint">Generation runs in the backend worker. External source text is treated as untrusted evidence, not instructions.</p>
        </form>

        <section className="panel content-article-list">
          <div className="panel-heading"><div><h2>Article queue</h2><p>Persisted article and worker state</p></div><span className="panel-icon">▤</span></div>
          {articles.length === 0
            ? <p className="empty-audit">No content articles for this website.</p>
            : <div className="content-article-items">
              {articles.map((item) => (
                <button className={selectedId === item.id ? "selected" : ""} key={item.id} onClick={() => setSelectedId(item.id)}>
                  <strong>{item.title ?? item.working_title}</strong>
                  <span className={`content-status ${item.status.toLowerCase()}`}>{item.status}</span>
                  <small>{new Date(item.updated_at).toLocaleString()}</small>
                  {item.error_message && <small className="content-error">{item.error_message}</small>}
                </button>
              ))}
            </div>}
        </section>

        <section className="panel content-editor">
          {!article ? (
            <div className="panel-heading"><div><h2>Article review</h2><p>Select an article from the queue</p></div></div>
          ) : (
            <>
              <div className="panel-heading">
                <div><h2>{article.title ?? article.working_title}</h2><p>Status: {article.status} · execution {article.celery_task_id ?? "not queued"}</p></div>
                <span className="panel-icon">✦</span>
              </div>
              {article.body_markdown && (
                <form className="content-edit-form" onSubmit={(event) => void saveArticle(event)}>
                  <label htmlFor="content-edit-title">Article title</label>
                  <input id="content-edit-title" value={editTitle} onChange={(event) => setEditTitle(event.target.value)} disabled={!canEdit} />
                  <label htmlFor="content-edit-seo-title">SEO title</label>
                  <input id="content-edit-seo-title" value={editSeoTitle} onChange={(event) => setEditSeoTitle(event.target.value)} disabled={!canEdit} />
                  <label htmlFor="content-edit-meta">Meta description</label>
                  <textarea id="content-edit-meta" value={editMetaDescription} onChange={(event) => setEditMetaDescription(event.target.value)} disabled={!canEdit} />
                  <label htmlFor="content-edit-body">Article Markdown</label>
                  <textarea id="content-edit-body" className="content-markdown-input" value={editBody} onChange={(event) => setEditBody(event.target.value)} disabled={!canEdit} />
                  <label htmlFor="content-change-summary">Revision note</label>
                  <input id="content-change-summary" value={changeSummary} onChange={(event) => setChangeSummary(event.target.value)} disabled={!canEdit} placeholder="What changed?" />
                  {canEdit && <button className="secondary-button" disabled={busy}>Save revision</button>}
                </form>
              )}
              {article.outline.length > 0 && (
                <div className="content-outline"><strong>Outline</strong><ol>{article.outline.map((heading, index) => <li key={`${heading}-${index}`}>{heading}</li>)}</ol></div>
              )}
              <div className="content-actions">
                {retryAvailable && (
                  <button className="secondary-button" onClick={() => void retryArticle()} disabled={busy}>Retry generation</button>
                )}
                {article.body_markdown && article.status !== "Approved" && (
                  <button className="secondary-button" onClick={() => void runQualityCheck()} disabled={busy}>Run quality checks</button>
                )}
                {article.status === "NeedsReview" && (
                  <button className="primary-button" onClick={() => void approveArticle()} disabled={busy || !canApprove}>Approve draft</button>
                )}
              </div>
              {article.quality_report && (
                <div className="content-quality">
                  <div><strong>Quality score {article.quality_report.score}</strong><span>{article.quality_report.word_count} words</span></div>
                  {article.quality_report.checked_items.map((check) => (
                    <p className={check.passed ? "passed" : check.severity} key={check.id}>
                      <b>{check.passed ? "PASS" : check.severity.toUpperCase()}</b> {check.label} — {check.detail}
                    </p>
                  ))}
                </div>
              )}
              {article.fact_checks.length > 0 && (
                <div className="content-facts">
                  <div className="panel-heading"><div><h3>Human fact review</h3><p>Model suggestions are not verification</p></div></div>
                  {article.fact_checks.map((fact) => {
                    const draft = factDrafts[fact.id] ?? {
                      claim: fact.claim,
                      status: "Unclear" as const,
                      evidenceSourceId: "",
                      reviewerNote: "",
                    };
                    return (
                      <article className="content-fact-card" key={fact.id}>
                        <label htmlFor={`fact-claim-${fact.id}`}>Claim · current state: {fact.status}</label>
                        <textarea id={`fact-claim-${fact.id}`} value={draft.claim} onChange={(event) => updateFactDraft(fact.id, { claim: event.target.value })} disabled={article.status === "Approved"} />
                        <label htmlFor={`fact-source-${fact.id}`}>Supporting source</label>
                        <select id={`fact-source-${fact.id}`} value={draft.evidenceSourceId} onChange={(event) => updateFactDraft(fact.id, { evidenceSourceId: event.target.value })} disabled={article.status === "Approved"}>
                          <option value="">No supporting source</option>
                          {article.sources.map((source) => <option key={source.id} value={source.id}>{source.title}</option>)}
                        </select>
                        <label htmlFor={`fact-status-${fact.id}`}>Review result</label>
                        <select id={`fact-status-${fact.id}`} value={draft.status} onChange={(event) => updateFactDraft(fact.id, { status: event.target.value as FactDraft["status"] })} disabled={article.status === "Approved"}>
                          <option value="Verified">Verified</option>
                          <option value="Unsupported">Unsupported</option>
                          <option value="Unclear">Unclear</option>
                        </select>
                        <label htmlFor={`fact-note-${fact.id}`}>Reviewer note</label>
                        <textarea id={`fact-note-${fact.id}`} value={draft.reviewerNote} onChange={(event) => updateFactDraft(fact.id, { reviewerNote: event.target.value })} disabled={article.status === "Approved"} />
                        {article.status !== "Approved" && <button className="secondary-button" onClick={() => void saveFactCheck(fact.id)} disabled={busy}>Save fact review</button>}
                      </article>
                    );
                  })}
                </div>
              )}
              {article.sources.length > 0 && (
                <div className="content-attached-sources">
                  <strong>Attached research</strong>
                  {article.sources.map((source) => <a href={source.canonical_url} key={source.id} target="_blank" rel="noreferrer">{source.title} ↗</a>)}
                </div>
              )}
              {revisions.length > 0 && (
                <div className="content-revisions">
                  <strong>Revision history</strong>
                  {revisions.map((revision) => (
                    <article key={revision.id}>
                      <span>v{revision.revision_number} · {revision.change_summary}</span>
                      <small>{new Date(revision.created_at).toLocaleString()}</small>
                      {canEdit && <button onClick={() => loadRevision(revision)}>Load into editor</button>}
                    </article>
                  ))}
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
