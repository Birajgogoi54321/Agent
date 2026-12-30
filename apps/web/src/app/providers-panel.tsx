"use client";

import { FormEvent, useEffect, useState } from "react";
import {
  api,
  ProviderAuditEvent,
  ProviderConfig,
  ProviderName,
} from "@/lib/api";

const providers: { id: ProviderName; name: string; note: string }[] = [
  { id: "anthropic", name: "Anthropic Claude", note: "Claude API" },
  { id: "gemini", name: "Google Gemini", note: "Gemini API" },
  { id: "openai", name: "OpenAI", note: "OpenAI API" },
  { id: "groq", name: "Groq", note: "Groq API" },
  { id: "openrouter", name: "OpenRouter", note: "OpenRouter API" },
  { id: "mistral", name: "Mistral", note: "Mistral API" },
];

type Draft = { enabled: boolean; defaultModel: string };

export function ProvidersPanel({ onUpdated }: { onUpdated: () => void }) {
  const [records, setRecords] = useState<ProviderConfig[]>([]);
  const [drafts, setDrafts] = useState<Partial<Record<ProviderName, Draft>>>({});
  const [keys, setKeys] = useState<Partial<Record<ProviderName, string>>>({});
  const [audit, setAudit] = useState<ProviderAuditEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<ProviderName | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [discovered, setDiscovered] = useState<import("@/lib/api").AIModel[]>([]);

  useEffect(() => {
    void Promise.all([api.providers(), api.providerAudit(), api.providerModels()])
      .then(([saved, events, models]) => {
        setRecords(saved);
        setAudit(events);
        setDiscovered(models);
        setDrafts(
          Object.fromEntries(
            saved.map((record) => [
              record.provider,
              { enabled: record.enabled, defaultModel: record.default_model ?? "" },
            ]),
          ),
        );
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load provider settings.");
      })
      .finally(() => setLoading(false));
  }, []);

  function getDraft(provider: ProviderName): Draft {
    const saved = records.find((record) => record.provider === provider);
    return drafts[provider] ?? {
      enabled: saved?.enabled ?? false,
      defaultModel: saved?.default_model ?? "",
    };
  }

  function updateDraft(provider: ProviderName, patch: Partial<Draft>) {
    setDrafts((current) => ({ ...current, [provider]: { ...getDraft(provider), ...patch } }));
  }

  async function save(event: FormEvent<HTMLFormElement>, provider: ProviderName) {
    event.preventDefault();
    setBusy(provider);
    setError("");
    setNotice("");
    const draft = getDraft(provider);
    const key = keys[provider]?.trim();
    try {
      const saved = await api.configureProvider(provider, {
        enabled: draft.enabled,
        default_model: draft.defaultModel.trim() || null,
        ...(key ? { api_key: key } : {}),
      });
      setRecords((current) => [...current.filter((record) => record.provider !== provider), saved]);
      setKeys((current) => ({ ...current, [provider]: "" }));
      setNotice(`${providers.find((item) => item.id === provider)?.name} settings saved. Connection remains untested.`);
      onUpdated();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save provider settings.");
    } finally {
      setBusy(null);
    }
  }

  async function removeCredential(provider: ProviderName) {
    if (!window.confirm("Remove this stored API key? The provider will be disabled.")) return;
    setBusy(provider);
    setError("");
    setNotice("");
    try {
      await api.deleteProviderCredential(provider);
      setRecords((current) =>
        current.map((record) =>
          record.provider === provider
            ? {
                ...record,
                enabled: false,
                credential_configured: false,
                masked_credential: null,
                connection_status: "disabled",
                connection_status_detail: "disabled",
                last_error: null,
              }
            : record,
        ),
      );
      setDrafts((current) => ({ ...current, [provider]: { ...getDraft(provider), enabled: false } }));
      setNotice("Stored API key removed.");
      onUpdated();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not remove the stored API key.");
    } finally {
      setBusy(null);
    }
  }

  async function testConnection(provider: ProviderName) {
    setBusy(provider);
    setError("");
    setNotice("");
    try {
      const updated = await api.testProvider(provider);
      setRecords((current) => [...current.filter((record) => record.provider !== provider), updated]);
      const models = await api.providerModels();
      setDiscovered(models);
      setNotice(updated.connection_status_detail === "connected"
        ? "Live connection validated and model catalog discovered."
        : "Connection test failed; no credentials or provider response were exposed.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Provider connection test failed.");
      void api.providers().then((saved) => setRecords(saved)).catch(() => undefined);
    } finally {
      setBusy(null);
    }
  }

  async function disconnect(provider: ProviderName) {
    if (!window.confirm("Disconnect and delete this provider configuration and stored API key?")) return;
    setBusy(provider);
    setError("");
    setNotice("");
    try {
      await api.deleteProvider(provider);
      setRecords((current) => current.filter((record) => record.provider !== provider));
      setDrafts((current) => {
        const next = { ...current };
        delete next[provider];
        return next;
      });
      setKeys((current) => {
        const next = { ...current };
        delete next[provider];
        return next;
      });
      setNotice("Provider configuration and stored key deleted.");
      onUpdated();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not disconnect the provider.");
    } finally {
      setBusy(null);
    }
  }

  if (loading) return <div className="dashboard"><p className="loading-copy">Loading provider settings…</p></div>;

  return (
    <div className="dashboard management-page">
      <div className="welcome-row">
        <div>
          <p className="eyebrow">BACKEND-ONLY CREDENTIALS</p>
          <h1>Provider integrations<span className="greeting-dot">.</span></h1>
          <p className="welcome-copy">Store provider settings safely. Credentials are encrypted by the API and never returned to the browser.</p>
        </div>
        <span className="phase-badge"><span /> PHASE 03 <b>PROVIDER ADAPTERS</b></span>
      </div>
      <div className="setup-banner">
        <div className="banner-icon">◈</div>
        <div className="banner-copy">
          <strong>Configured does not mean connected</strong>
          <p>Keys are encrypted at rest. Live validation and model discovery remain unavailable until provider adapters are implemented in Phase 3.</p>
        </div>
        <span className="banner-tag">UNTESTED</span>
      </div>
      {error && <div className="form-error management-message" role="alert">{error}</div>}
      {notice && <div className="success-message management-message" role="status">{notice}</div>}
      <div className="provider-grid">
        {providers.map((provider) => {
          const record = records.find((item) => item.provider === provider.id);
          const draft = getDraft(provider.id);
          return (
            <form className="panel provider-card" key={provider.id} onSubmit={(event) => void save(event, provider.id)}>
              <div className="provider-heading">
                <div className="provider-logo">{provider.name.slice(0, 1)}</div>
                <div><h2>{provider.name}</h2><p>{provider.note}</p></div>
                <span className={`provider-state ${record?.enabled ? "configured" : ""}`}>
                  {record?.connection_status_detail === "connected"
                    ? "Connected"
                    : record?.connection_status_detail === "failed"
                      ? "Connection failed"
                      : record?.enabled
                        ? "Enabled · untested"
                        : record?.credential_configured
                          ? "Saved · disabled"
                          : "Not configured"}
                </span>
              </div>
              <label htmlFor={`${provider.id}-key`}>API key</label>
              <input
                id={`${provider.id}-key`}
                type="password"
                autoComplete="new-password"
                value={keys[provider.id] ?? ""}
                onChange={(event) => setKeys((current) => ({ ...current, [provider.id]: event.target.value }))}
                placeholder={record?.masked_credential ?? "Enter a key to store or rotate"}
              />
              <label htmlFor={`${provider.id}-model`}>Default model ID <span className="field-note">manual until discovery is available</span></label>
              <input
                id={`${provider.id}-model`}
                value={draft.defaultModel}
                onChange={(event) => updateDraft(provider.id, { defaultModel: event.target.value })}
                maxLength={200}
                placeholder="Optional"
              />
              <label htmlFor={`${provider.id}-fallback`}>Fallback provider</label>
              <select
                id={`${provider.id}-fallback`}
                value={record?.fallback_provider ?? ""}
                onChange={(event) => {
                  const fallback = event.target.value ? event.target.value as ProviderName : null;
                  void api.configureProviderFallback(provider.id, fallback)
                    .then((updated) => {
                      setRecords((current) => [...current.filter((item) => item.provider !== provider.id), updated]);
                      setNotice("Fallback provider updated.");
                    })
                    .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not save fallback."));
                }}
              >
                <option value="">No fallback</option>
                {providers.filter((item) => item.id !== provider.id).map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
              </select>
              <label className="provider-enable">
                <input
                  type="checkbox"
                  checked={draft.enabled}
                  onChange={(event) => updateDraft(provider.id, { enabled: event.target.checked })}
                />
                Enable for future tasks
              </label>
              <div className="provider-actions">
                <button className="primary-button provider-save" type="submit" disabled={busy === provider.id}>
                  {busy === provider.id ? "Saving…" : "Save settings"}
                </button>
                <button
                  className="secondary-button"
                  type="button"
                  disabled={!record?.credential_configured || busy === provider.id}
                  onClick={() => void testConnection(provider.id)}
                >
                  Test connection
                </button>
                <button
                  className="secondary-button"
                  type="button"
                  disabled={!record?.credential_configured || busy === provider.id}
                  onClick={() => void removeCredential(provider.id)}
                >
                  Remove key
                </button>
                {record && (
                  <button
                    className="danger-button"
                    type="button"
                    disabled={busy === provider.id}
                    onClick={() => void disconnect(provider.id)}
                  >
                    Disconnect
                  </button>
                )}
              </div>
            </form>
          );
        })}
      </div>
      <section className="panel provider-models">
        <div className="panel-heading"><div><h2>Discovered models</h2><p>Real catalog entries from successful connection tests</p></div><span className="panel-icon">◎</span></div>
        {discovered.length === 0 ? (
          <p className="empty-audit">No verified model catalog entries.</p>
        ) : (
          <div className="audit-list">
            {discovered.map((model) => (
              <div className="audit-row" key={`${model.provider}:${model.model_id}`}>
                <span>{model.provider}</span>
                <strong>{model.model_id}</strong>
                <time>{model.display_name ?? "Discovered model"}{model.context_window ? ` · ${model.context_window.toLocaleString()} context` : ""}</time>
              </div>
            ))}
          </div>
        )}
      </section>
      <section className="panel provider-audit">
        <div className="panel-heading"><div><h2>Recent provider changes</h2><p>Tenant-scoped audit events · latest 50</p></div><span className="panel-icon">◷</span></div>
        {audit.length === 0 ? (
          <p className="empty-audit">No provider changes recorded.</p>
        ) : (
          <div className="audit-list">
            {audit.map((entry) => (
              <div className="audit-row" key={entry.id}>
                <span>{entry.action.replaceAll(".", " ")}</span>
                <strong>{entry.resource_id}</strong>
                <time dateTime={entry.created_at}>{new Date(entry.created_at).toLocaleString()}</time>
              </div>
            ))}
          </div>
        )}
      </section>
      <p className="security-footnote">Keys are never shown again after saving. A masked suffix is shown only to help identify the stored credential.</p>
    </div>
  );
}

