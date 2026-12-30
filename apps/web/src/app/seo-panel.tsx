"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  api,
  KeywordRecord,
  ResearchSource,
  SeoWebsite,
} from "@/lib/api";

export function SeoPanel() {
  const [websites, setWebsites] = useState<SeoWebsite[]>([]);
  const [sources, setSources] = useState<ResearchSource[]>([]);
  const [keywords, setKeywords] = useState<KeywordRecord[]>([]);
  const [clusters, setClusters] = useState<Array<{ cluster_id: string; keyword_count: number; keywords: string[]; method: string }>>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [websiteName, setWebsiteName] = useState("");
  const [domain, setDomain] = useState("");
  const [niche, setNiche] = useState("");
  const [rssUrl, setRssUrl] = useState("");
  const [keyword, setKeyword] = useState("");
  const [competitors, setCompetitors] = useState("");
  const [gap, setGap] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const reload = useCallback(async (websiteId: number | null = null) => {
    const [savedWebsites, savedSources, savedKeywords, savedClusters] = await Promise.all([
      api.seoWebsites(),
      api.seoSources(websiteId ?? undefined),
      api.seoKeywords(websiteId ?? undefined),
      api.seoClusters(websiteId ?? undefined),
    ]);
    setWebsites(savedWebsites);
    setSources(savedSources);
    setKeywords(savedKeywords);
    setClusters(savedClusters);
  }, []);

  useEffect(() => {
    void reload(null).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not load SEO data."));
  }, [reload]);

  async function createWebsite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const saved = await api.createSeoWebsite({
        name: websiteName,
        domain,
        niche: niche || null,
        country: null,
        language: "en",
        target_audience: null,
      });
      setSelected(saved.id);
      setWebsiteName("");
      setDomain("");
      setNiche("");
      await reload(saved.id);
      setNotice("Website configuration saved.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save website.");
    } finally {
      setBusy(false);
    }
  }

  async function ingestRss(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.ingestRss({ website_id: selected, url: rssUrl, limit: 20 });
      await reload(selected);
      setRssUrl("");
      setNotice("RSS items fetched and stored with source timestamps.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not ingest RSS.");
    } finally {
      setBusy(false);
    }
  }

  async function addKeyword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.createSeoKeyword({
        website_id: selected,
        keyword,
        country: "US",
        language: "en",
        search_intent: null,
      });
      await reload(selected);
      setKeyword("");
      setNotice("Keyword stored. Metrics remain unknown until a real observation is supplied.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not add keyword.");
    } finally {
      setBusy(false);
    }
  }

  async function runGap(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selected === null) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await api.seoKeywordGap(
        selected,
        competitors.split(/[\n,]+/).map((item) => item.trim()).filter(Boolean),
      );
      setGap(result);
      setNotice("Keyword gap calculated from explicitly supplied competitor terms.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not calculate keyword gap.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="dashboard management-page">
      <div className="welcome-row">
        <div><p className="eyebrow">SOURCE-BACKED SEO DATA</p><h1>SEO Intelligence<span className="greeting-dot">.</span></h1><p className="welcome-copy">Manage websites, ingest real sources, and preserve historical keyword observations.</p></div>
        <span className="phase-badge"><span /> PHASE 06 <b>SEO INTELLIGENCE</b></span>
      </div>
      {error && <div className="form-error management-message" role="alert">{error}</div>}
      {notice && <div className="success-message management-message" role="status">{notice}</div>}
      <div className="seo-layout">
        <form className="panel seo-card" onSubmit={(event) => void createWebsite(event)}>
          <div className="panel-heading"><div><h2>Add website</h2><p>Tenant-isolated SEO configuration</p></div><span className="panel-icon">W</span></div>
          <label htmlFor="seo-name">Website name</label><input id="seo-name" required value={websiteName} onChange={(event) => setWebsiteName(event.target.value)} />
          <label htmlFor="seo-domain">Domain</label><input id="seo-domain" required value={domain} onChange={(event) => setDomain(event.target.value)} placeholder="example.com" />
          <label htmlFor="seo-niche">Niche</label><input id="seo-niche" value={niche} onChange={(event) => setNiche(event.target.value)} placeholder="Optional" />
          <button className="primary-button provider-save" disabled={busy}>Save website</button>
        </form>
        <section className="panel seo-card">
          <div className="panel-heading"><div><h2>Website and sources</h2><p>Select a website before adding data</p></div><span className="panel-icon">◉</span></div>
          <div className="seo-websites">
            {websites.map((site) => (
              <button className={selected === site.id ? "selected" : ""} key={site.id} onClick={() => void reload(site.id).then(() => setSelected(site.id))}>
                <strong>{site.name}</strong><small>{site.domain}</small>
              </button>
            ))}
          </div>
          {selected !== null && (
            <form onSubmit={(event) => void ingestRss(event)}>
              <label htmlFor="rss-url">Public RSS or Atom URL</label><input id="rss-url" required type="url" value={rssUrl} onChange={(event) => setRssUrl(event.target.value)} />
              <button className="secondary-button" disabled={busy}>Ingest live source items</button>
            </form>
          )}
          <div className="seo-source-list">
            {sources.slice(0, 12).map((source) => <article key={source.id}><strong>{source.title}</strong><p>{source.canonical_url}</p><small>{source.source_type} · {new Date(source.retrieved_at).toLocaleString()} · confidence {source.confidence}</small></article>)}
            {sources.length === 0 && <p className="empty-audit">No verified or retrieved sources.</p>}
          </div>
        </section>
        <section className="panel seo-card">
          <div className="panel-heading"><div><h2>Keyword database</h2><p>Locale-aware records and observations</p></div><span className="panel-icon">⌕</span></div>
          {selected === null ? <p className="empty-audit">Select a website first.</p> : (
            <form onSubmit={(event) => void addKeyword(event)}>
              <label htmlFor="seo-keyword">Keyword</label><input id="seo-keyword" required value={keyword} onChange={(event) => setKeyword(event.target.value)} />
              <button className="primary-button provider-save" disabled={busy}>Add keyword</button>
            </form>
          )}
          <div className="seo-keyword-table">
            {keywords.map((record) => (
              <article key={record.id}>
                <strong>{record.keyword}</strong>
                <span>{record.search_intent ?? "intent unknown"}</span>
                <b>{record.opportunity_score === null ? "score unavailable" : record.opportunity_score.toFixed(1)}</b>
                <small>{record.latest_observation ? "has observations" : "no source metrics"}</small>
              </article>
            ))}
            {keywords.length === 0 && <p className="empty-audit">No keywords stored.</p>}
          </div>
        </section>
        <section className="panel seo-card">
          <div className="panel-heading"><div><h2>Keyword clusters and gaps</h2><p>Deterministic calculations only</p></div><span className="panel-icon">◎</span></div>
          <div className="seo-clusters">
            {clusters.map((cluster) => <article key={cluster.cluster_id}><strong>{cluster.cluster_id}</strong><p>{cluster.keyword_count} keywords</p><small>{cluster.keywords.join(", ")}</small></article>)}
            {clusters.length === 0 && <p className="empty-audit">No keyword clusters.</p>}
          </div>
          {selected !== null && (
            <form onSubmit={(event) => void runGap(event)}>
              <label htmlFor="competitor-keywords">Competitor keywords, comma or line separated</label><textarea id="competitor-keywords" value={competitors} onChange={(event) => setCompetitors(event.target.value)} />
              <button className="secondary-button" disabled={busy}>Calculate gap</button>
            </form>
          )}
          {gap && <div className="seo-gap"><strong>{String(gap.gap_count)} gap keywords</strong><p>{Array.isArray(gap.gap_keywords) ? gap.gap_keywords.join(", ") : "No terms found"}</p></div>}
        </section>
      </div>
    </div>
  );
}
