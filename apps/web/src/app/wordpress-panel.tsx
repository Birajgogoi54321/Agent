"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  ContentArticleSummary,
  SeoWebsite,
  WordPressConnection,
  WordPressPublishingJob,
  api,
} from "@/lib/api";

const activeStatuses = new Set(["Queued", "Publishing"]);

export function WordPressPanel() {
  const [websites, setWebsites] = useState<SeoWebsite[]>([]);
  const [connections, setConnections] = useState<WordPressConnection[]>([]);
  const [articles, setArticles] = useState<ContentArticleSummary[]>([]);
  const [jobs, setJobs] = useState<WordPressPublishingJob[]>([]);
  const [websiteId, setWebsiteId] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [username, setUsername] = useState("");
  const [applicationPassword, setApplicationPassword] = useState("");
  const [articleId, setArticleId] = useState("");
  const [mode, setMode] = useState<"draft" | "schedule">("draft");
  const [scheduledAt, setScheduledAt] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const selectedWebsite = websites.find((website) => String(website.id) === websiteId) ?? null;
  const connection = connections.find((item) => String(item.website_id) === websiteId) ?? null;
  const approvedArticles = useMemo(
    () => articles.filter((article) => article.status === "Approved"),
    [articles],
  );

  const reloadConnections = useCallback(async () => {
    setConnections(await api.wordpressSites());
  }, []);

  const reloadSiteData = useCallback(async (selectedId: string) => {
    if (!selectedId) {
      setArticles([]);
      setJobs([]);
      return;
    }
    const [savedArticles, savedJobs] = await Promise.all([
      api.contentArticles(Number(selectedId)),
      api.wordpressPublishingJobs(Number(selectedId)),
    ]);
    setArticles(savedArticles);
    setJobs(savedJobs);
  }, []);

  useEffect(() => {
    void Promise.all([api.seoWebsites(), api.wordpressSites()])
      .then(([savedWebsites, savedConnections]) => {
        setWebsites(savedWebsites);
        setConnections(savedConnections);
        if (savedWebsites.length > 0) setWebsiteId(String(savedWebsites[0].id));
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load WordPress sites.");
      });
  }, []);

  useEffect(() => {
    setError("");
    setArticleId("");
    void reloadSiteData(websiteId).catch((reason: unknown) => {
      setError(reason instanceof Error ? reason.message : "Could not load articles and publishing jobs.");
    });
    const selected = websites.find((website) => String(website.id) === websiteId);
    if (selected) setBaseUrl((current) => current || `https://${selected.domain}`);
  }, [websiteId, websites, reloadSiteData]);

  useEffect(() => {
    if (!jobs.some((job) => activeStatuses.has(job.status))) return;
    const timer = window.setInterval(() => {
      void reloadSiteData(websiteId).catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not refresh WordPress job status.");
      });
    }, 2500);
    return () => window.clearInterval(timer);
  }, [jobs, websiteId, reloadSiteData]);

  async function saveConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedWebsite) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const saved = await api.configureWordPressSite(selectedWebsite.id, {
        base_url: baseUrl.trim(),
        username: username.trim(),
        application_password: applicationPassword,
      });
      setConnections((current) => [
        saved,
        ...current.filter((item) => item.website_id !== saved.website_id),
      ]);
      setUsername(saved.username);
      setApplicationPassword("");
      setNotice("Encrypted connection saved. Test it before scheduling or drafting content.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save WordPress connection.");
    } finally {
      setBusy(false);
    }
  }

  async function testConnection() {
    if (!selectedWebsite) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const tested = await api.testWordPressSite(selectedWebsite.id);
      setConnections((current) => [
        tested,
        ...current.filter((item) => item.website_id !== tested.website_id),
      ]);
      setNotice(`Connected to ${tested.website_name} as ${tested.username}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "WordPress connection test failed.");
      try {
        await reloadConnections();
      } catch (refreshReason) {
        setError(
          `${reason instanceof Error ? reason.message : "WordPress connection test failed."} ${
            refreshReason instanceof Error ? refreshReason.message : "Connection status could not be refreshed."
          }`,
        );
      }
    } finally {
      setBusy(false);
    }
  }

  async function disconnect() {
    if (!selectedWebsite || !window.confirm("Remove the saved WordPress credentials? This does not change or delete any WordPress content.")) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.disconnectWordPressSite(selectedWebsite.id);
      setConnections((current) => current.filter((item) => item.website_id !== selectedWebsite.id));
      setApplicationPassword("");
      setNotice("Saved credentials removed. WordPress content was not changed.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not remove WordPress credentials.");
    } finally {
      setBusy(false);
    }
  }

  async function queueArticle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!articleId) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const job = await api.publishToWordPress(Number(articleId), {
        mode,
        scheduled_at: mode === "schedule" ? new Date(scheduledAt).toISOString() : null,
      });
      setJobs((current) => [job, ...current.filter((item) => item.id !== job.id)]);
      setNotice(mode === "draft"
        ? "Approved article queued as a WordPress draft. It will not be published."
        : "Approved article queued for the selected WordPress publishing time.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not queue WordPress publishing.");
    } finally {
      setBusy(false);
    }
  }

  async function retryJob(jobId: number) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const job = await api.publishToWordPressRetry(jobId);
      setJobs((current) => [job, ...current.filter((item) => item.id !== job.id)]);
      setNotice("Publication retry queued. The existing WordPress post will not be overwritten.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not retry WordPress publishing.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="dashboard management-page wordpress-studio">
      <div className="welcome-row">
        <div>
          <p className="eyebrow">PHASE 09 · PUBLISHING</p>
          <h1>WordPress Manager<span className="greeting-dot">.</span></h1>
          <p className="welcome-copy">Connect an existing SEO website, verify its REST API, and explicitly queue approved content.</p>
        </div>
        <span className="phase-badge"><span /> PUBLISHING <b>{connection?.connection_status.toUpperCase() ?? "NOT CONNECTED"}</b></span>
      </div>

      {error && <div className="form-error management-message" role="alert">{error}</div>}
      {notice && <div className="success-message management-message" role="status">{notice}</div>}

      {websites.length === 0 ? (
        <div className="panel wordpress-empty-state">
          <strong>Add a website before connecting WordPress</strong>
          <p>Configure your website in SEO Intelligence first. Its domain scopes this WordPress connection.</p>
        </div>
      ) : (
        <>
          <section className="panel wordpress-connect-panel">
            <div className="panel-heading">
              <div><h2>Site connection</h2><p>Uses a WordPress Application Password over HTTPS; credentials stay encrypted on the backend.</p></div>
              {connection && <span className={`provider-state ${connection.connection_status === "connected" ? "configured" : ""}`}>{connection.connection_status}</span>}
            </div>
            {connection?.last_error && <div className="form-error management-message" role="alert">{connection.last_error}</div>}
            <label className="wordpress-site-select" htmlFor="wordpress-website">SEO website
              <select id="wordpress-website" value={websiteId} onChange={(event) => {
                setWebsiteId(event.target.value);
                const website = websites.find((item) => String(item.id) === event.target.value);
                setBaseUrl(website ? `https://${website.domain}` : "");
                const saved = connections.find((item) => String(item.website_id) === event.target.value);
                setUsername(saved?.username ?? "");
              }}>
                {websites.map((website) => <option value={website.id} key={website.id}>{website.name} · {website.domain}</option>)}
              </select>
            </label>
            {selectedWebsite && (
              <>
                <form className="wordpress-connection-form" onSubmit={(event) => void saveConnection(event)}>
                  <label>WordPress URL
                    <input type="url" required value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder={`https://${selectedWebsite.domain}`} />
                  </label>
                  <label>WordPress username
                    <input required autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} />
                  </label>
                  <label>Application Password
                    <input
                      type="password"
                      required={!connection}
                      autoComplete="new-password"
                      value={applicationPassword}
                      onChange={(event) => setApplicationPassword(event.target.value)}
                      placeholder={connection?.credential_configured ? "Enter a new password to rotate it" : "Create one in WordPress user profile"}
                    />
                  </label>
                  <div className="wordpress-connection-actions">
                    <p>Use a dedicated WordPress account with only the permissions needed to create and schedule posts. Redirects and non-public destinations are blocked.</p>
                    <button className="primary-button provider-save" disabled={busy || !applicationPassword}>{busy ? "Saving…" : connection ? "Update credentials" : "Save connection"}</button>
                  </div>
                </form>
                {connection && (
                  <div className="provider-actions">
                    <button className="secondary-button" disabled={busy} onClick={() => void testConnection()}>Test REST API connection</button>
                    <button className="secondary-button" disabled={busy} onClick={() => void disconnect()}>Disconnect</button>
                    {connection.last_validated_at && <span className="wordpress-last-tested">Last tested {new Date(connection.last_validated_at).toLocaleString()}</span>}
                  </div>
                )}
              </>
            )}
          </section>

          <section className="panel wordpress-publish-panel">
            <div className="panel-heading"><div><h2>Publish an approved article</h2><p>Each article is linked to one immutable publishing job; existing WordPress posts are never updated or deleted.</p></div></div>
            {!connection || connection.connection_status !== "connected" ? (
              <p className="wordpress-callout">Save and test the selected site connection before queuing content.</p>
            ) : approvedArticles.length === 0 ? (
              <p className="wordpress-callout">No approved articles are available for this website. Complete content review and fact checks in Content Studio first.</p>
            ) : (
              <form className="wordpress-publish-form" onSubmit={(event) => void queueArticle(event)}>
                <label>Approved article
                  <select required value={articleId} onChange={(event) => setArticleId(event.target.value)}>
                    <option value="">Select an approved article</option>
                    {approvedArticles.map((article) => <option key={article.id} value={article.id}>{article.title} · #{article.id}</option>)}
                  </select>
                </label>
                <label>WordPress action
                  <select value={mode} onChange={(event) => setMode(event.target.value as "draft" | "schedule")}>
                    <option value="draft">Create draft (not public)</option>
                    <option value="schedule">Schedule for later</option>
                  </select>
                </label>
                {mode === "schedule" && (
                  <label>Publish date and time
                    <input type="datetime-local" required value={scheduledAt} onChange={(event) => setScheduledAt(event.target.value)} />
                  </label>
                )}
                <div className="wordpress-publish-footer">
                  <p>Only explicitly approved, quality-passed articles with verified fact checks are accepted. Scheduling asks WordPress to use its future post status.</p>
                  <button className="primary-button provider-save" disabled={busy || !articleId || (mode === "schedule" && !scheduledAt)}>
                    {busy ? "Queueing…" : mode === "draft" ? "Create WordPress draft" : "Schedule in WordPress"}
                  </button>
                </div>
              </form>
            )}
          </section>

          <section className="wordpress-jobs-section">
            <div className="section-title"><div><h2>Publishing history</h2><p>{jobs.length} job{jobs.length === 1 ? "" : "s"} for this website</p></div></div>
            {jobs.length === 0 ? (
              <div className="panel wordpress-empty-state"><strong>No publishing jobs yet</strong><p>Jobs appear here after you explicitly queue an approved article.</p></div>
            ) : (
              <div className="wordpress-jobs-list">
                {jobs.map((job) => (
                  <article className="panel wordpress-job-card" key={job.id}>
                    <div className="wordpress-job-main">
                      <strong>{articles.find((item) => item.id === job.article_id)?.title ?? `Article #${job.article_id}`}</strong>
                      <span>{job.mode === "draft" ? "Draft" : `Scheduled · ${job.scheduled_at ? new Date(job.scheduled_at).toLocaleString() : "time unavailable"}`}</span>
                    </div>
                    <span className={`image-job-status ${job.status.toLowerCase()}`}>{job.status}</span>
                    {job.error_message && <p className="image-job-error">{job.error_message}</p>}
                    {job.wordpress_post_url && <a className="wordpress-post-link" href={job.wordpress_post_url} target="_blank" rel="noreferrer">Open WordPress post ↗</a>}
                    {job.status === "Failed" && <button className="secondary-button wordpress-retry" disabled={busy} onClick={() => void retryJob(job.id)}>Retry safely</button>}
                  </article>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
