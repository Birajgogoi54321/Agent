"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import Image from "next/image";
import {
  api,
  ImageGenerationJob,
  MediaAsset,
  ImageProvider,
  ImageProviderOption,
} from "@/lib/api";

const activeStatuses = new Set(["Queued", "Generating"]);

const categories = [
  ["featured_image", "Featured image"],
  ["article_illustration", "Article illustration"],
  ["infographic", "Infographic"],
  ["social_graphic", "Social graphic"],
  ["thumbnail", "Thumbnail"],
  ["promotional", "Promotional"],
] as const;

export function ImageStudioPanel() {
  const [assets, setAssets] = useState<MediaAsset[]>([]);
  const [jobs, setJobs] = useState<ImageGenerationJob[]>([]);
  const [imageProviders, setImageProviders] = useState<ImageProviderOption[]>([]);
  const [imageProvider, setImageProvider] = useState<ImageProvider>("openai");
  const [cloudflareConnection, setCloudflareConnection] = useState<"untested" | "connected" | "failed">("untested");
  const [prompt, setPrompt] = useState("");
  const [category, setCategory] = useState<string>("featured_image");
  const [model, setModel] = useState("gpt-image-2.6-flare");
  const [size, setSize] = useState("1536x1024");
  const [quality, setQuality] = useState("medium");
  const [altText, setAltText] = useState("");
  const [altDrafts, setAltDrafts] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const reload = useCallback(async () => {
    const [savedAssets, savedJobs] = await Promise.all([
      api.mediaAssets(),
      api.imageGenerations(),
    ]);
    setAssets(savedAssets);
    setJobs(savedJobs);
  }, []);

  useEffect(() => {
    void Promise.all([api.imageProviders(), reload()])
      .then(([providers]) => {
        setImageProviders(providers);
        const openAI = providers.find((provider) => provider.provider === "openai");
        const cloudflare = providers.find((provider) => provider.provider === "cloudflare");
        if (!openAI?.configured && cloudflare?.configured) {
          setImageProvider("cloudflare");
          setModel("@cf/black-forest-labs/flux-1-schnell");
          setSize("1024x1024");
        }
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load Image Studio.");
      });
  }, [reload]);

  useEffect(() => {
    if (!jobs.some((job) => activeStatuses.has(job.status))) return;
    const timer = window.setInterval(() => {
      void reload().catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not refresh image job status.");
      });
    }, 2500);
    return () => window.clearInterval(timer);
  }, [jobs, reload]);

  useEffect(() => {
    setAltDrafts((current) => Object.fromEntries(assets.map((asset) => [
      asset.id,
      current[asset.id] ?? asset.alt_text ?? "",
    ])));
  }, [assets]);

  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const job = await api.generateImage({
        prompt,
        provider: imageProvider,
        category,
        model_id: model,
        size,
        quality,
        alt_text: altText.trim() || null,
      });
      setJobs((current) => [job, ...current.filter((item) => item.id !== job.id)]);
      setNotice("Image generation queued. The worker will report a real provider result or error.");
      setPrompt("");
      setAltText("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not queue image generation.");
    } finally {
      setBusy(false);
    }
  }

  async function saveAltText(assetId: number) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.updateMediaAltText(assetId, altDrafts[assetId]?.trim() || null);
      await reload();
      setNotice("Alt text saved.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save alt text.");
    } finally {
      setBusy(false);
    }
  }

  async function regenerate(asset: MediaAsset) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const job = await api.generateImage({
        prompt: asset.prompt,
        provider: asset.provider,
        category: asset.category,
        model_id: asset.model_id,
        size: asset.provider === "cloudflare" ? "1024x1024" : `${asset.width}x${asset.height}`,
        quality: "medium",
        alt_text: asset.alt_text,
      });
      setJobs((current) => [job, ...current.filter((item) => item.id !== job.id)]);
      setNotice("A new image generation was queued; the existing asset was not overwritten.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not queue image regeneration.");
    } finally {
      setBusy(false);
    }
  }

  async function testCloudflare() {
    setBusy(true);
    setError("");
    setNotice("");
    setCloudflareConnection("untested");
    try {
      await api.testCloudflareImageProvider();
      setCloudflareConnection("connected");
      setNotice("Cloudflare Workers AI model catalog connection verified.");
    } catch (reason) {
      setCloudflareConnection("failed");
      setError(reason instanceof Error ? reason.message : "Cloudflare connection test failed.");
    } finally {
      setBusy(false);
    }
  }

  function changeProvider(nextProvider: ImageProvider) {
    setImageProvider(nextProvider);
    setCloudflareConnection("untested");
    if (nextProvider === "cloudflare") {
      setModel("@cf/black-forest-labs/flux-1-schnell");
      setSize("1024x1024");
    } else {
      setModel("gpt-image-2.6-flare");
      setSize("1536x1024");
    }
  }

  const selectedProvider = imageProviders.find((item) => item.provider === imageProvider);
  const cloudflareConfigured = Boolean(imageProviders.find((item) => item.provider === "cloudflare")?.configured);
  const canGenerate = Boolean(selectedProvider?.configured);

  return (
    <div className="dashboard management-page image-studio">
      <div className="welcome-row">
        <div>
          <p className="eyebrow">PHASE 08 · CREATIVE</p>
          <h1>Image Studio<span className="greeting-dot">.</span></h1>
          <p className="welcome-copy">Generate, review, and store real image assets in your private Appwrite media bucket.</p>
        </div>
        <span className="phase-badge"><span /> PROVIDER <b>{canGenerate ? "CONFIGURED" : "SETUP REQUIRED"}</b></span>
      </div>

      {error && <div className="form-error management-message" role="alert">{error}</div>}
      {notice && <div className="success-message management-message" role="status">{notice}</div>}

      <section className="panel image-generation-panel">
        <div className="panel-heading">
          <div><h2>Create an image</h2><p>{imageProvider === "cloudflare" ? "Cloudflare Workers AI · FLUX.1 schnell" : "OpenAI Images API"} · one image per job · at most two active jobs per workspace</p></div>
          <span className={`provider-state ${canGenerate ? "configured" : ""}`}>{canGenerate ? `${selectedProvider?.display_name} configured` : `${selectedProvider?.display_name ?? "Provider"} setup required`}</span>
        </div>
        {!canGenerate && (
          <p className="image-provider-notice">
            {imageProvider === "cloudflare"
              ? "Configure CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in the backend environment, then restart the API and worker."
              : "Add and enable an OpenAI API key in Provider Integrations. Image API billing and model access are separate from consumer subscriptions."}
          </p>
        )}
        {imageProvider === "cloudflare" && (
          <div className="image-cloudflare-controls">
            <p className="image-provider-notice">Cloudflare FLUX.1 schnell returns its native square image size. Inference settings map to 2, 4, or 8 model steps.</p>
            <button
              type="button"
              className="secondary-button"
              onClick={() => void testCloudflare()}
              disabled={busy || !cloudflareConfigured}
            >
              {cloudflareConnection === "connected" ? "Connection verified" : "Test Cloudflare connection"}
            </button>
          </div>
        )}
        <form className="image-generation-form" onSubmit={(event) => void generate(event)}>
          <label htmlFor="image-prompt">Image prompt</label>
          <textarea
            id="image-prompt"
            required
            minLength={12}
            maxLength={imageProvider === "cloudflare" ? 2048 : 3000}
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder="Describe the subject, composition, lighting, palette, and intended use."
          />
          <div className="image-options-grid">
            <label>Image provider
              <select value={imageProvider} onChange={(event) => changeProvider(event.target.value as ImageProvider)}>
                {imageProviders.map((option) => (
                  <option value={option.provider} key={option.provider}>{option.display_name}{option.configured ? "" : " · not configured"}</option>
                ))}
              </select>
            </label>
            <label>Asset type
              <select value={category} onChange={(event) => setCategory(event.target.value)}>
                {categories.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
              </select>
            </label>
            <label>Image model
              <select value={model} onChange={(event) => setModel(event.target.value)}>
                {selectedProvider?.model_ids.map((modelId) => (
                  <option value={modelId} key={modelId}>
                    {imageProvider === "cloudflare" ? "FLUX.1 schnell" : modelId === "gpt-image-2.6-flare" ? "GPT Image Flare · faster" : "GPT Image Sunburst · detail"}
                  </option>
                ))}
              </select>
            </label>
            <label>Aspect ratio
              <select value={size} onChange={(event) => setSize(event.target.value)} disabled={imageProvider === "cloudflare"}>
                {imageProvider === "cloudflare"
                  ? <option value="1024x1024">Square · native model size</option>
                  : <>
                      <option value="1536x1024">Landscape · 3:2</option>
                      <option value="1024x1024">Square · 1:1</option>
                      <option value="1024x1536">Portrait · 2:3</option>
                    </>}
              </select>
            </label>
            <label>{imageProvider === "cloudflare" ? "Inference steps" : "Quality"}
              <select value={quality} onChange={(event) => setQuality(event.target.value)}>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
            </label>
          </div>
          <label htmlFor="image-alt-text">Alt text <span className="field-note">Optional; review the visual and enter an accurate description.</span></label>
          <input
            id="image-alt-text"
            maxLength={500}
            value={altText}
            onChange={(event) => setAltText(event.target.value)}
            placeholder="Describe the visible image for screen-reader users"
          />
          <div className="image-form-footer">
            <p>Generated assets are WebP-optimized and saved privately. Provider or storage failures remain visible in job status.</p>
            <button className="primary-button provider-save" disabled={busy || !canGenerate || prompt.trim().length < 12}>
              {busy ? "Working…" : "Generate image"}
            </button>
          </div>
        </form>
      </section>

      {jobs.length > 0 && (
        <section className="panel image-jobs-panel">
          <div className="panel-heading"><div><h2>Recent generations</h2><p>Execution status is persisted by the backend worker.</p></div></div>
          <div className="image-jobs-list">
            {jobs.slice(0, 8).map((job) => (
              <article className="image-job-row" key={job.id}>
                <div><strong>{job.prompt}</strong><span>{job.model_id} · {job.size} · {job.quality}</span></div>
                <span className={`image-job-status ${job.status.toLowerCase()}`}>{job.status}</span>
                {job.error_message && <p className="image-job-error">{job.error_message}</p>}
              </article>
            ))}
          </div>
        </section>
      )}

      <section className="image-library-section">
        <div className="section-title"><div><h2>Media library</h2><p>{assets.length} generated asset{assets.length === 1 ? "" : "s"} · stored in Appwrite Cloud</p></div></div>
        {assets.length === 0 ? (
          <div className="panel image-empty-state"><strong>No generated images yet</strong><p>Successful provider responses appear here. Failed calls never create placeholder images.</p></div>
        ) : (
          <div className="image-asset-grid">
            {assets.map((asset) => (
              <article className="panel image-asset-card" key={asset.id}>
                <Image
                  src={api.imageFileUrl(asset.id)}
                  alt={asset.alt_text || ""}
                  width={asset.width}
                  height={asset.height}
                  crossOrigin="use-credentials"
                  unoptimized
                  className={`image-asset-image${asset.width === asset.height ? " square" : ""}`}
                />
                <div className="image-asset-meta">
                  <strong>{asset.name}</strong>
                  <span>{asset.width}×{asset.height} · {(asset.size_bytes / 1024).toFixed(0)} KB · {asset.category.replaceAll("_", " ")}</span>
                  <span>{asset.attribution}</span>
                </div>
                <label htmlFor={`alt-text-${asset.id}`}>Alt text</label>
                <input
                  id={`alt-text-${asset.id}`}
                  maxLength={500}
                  value={altDrafts[asset.id] ?? ""}
                  onChange={(event) => setAltDrafts((current) => ({ ...current, [asset.id]: event.target.value }))}
                />
                <div className="provider-actions">
                  <button className="secondary-button" onClick={() => void saveAltText(asset.id)} disabled={busy}>Save alt text</button>
                  <button className="secondary-button" onClick={() => void regenerate(asset)} disabled={busy}>Regenerate</button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
