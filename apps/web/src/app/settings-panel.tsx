"use client";

import { FormEvent, useEffect, useState } from "react";
import { api, WorkspaceSettings } from "@/lib/api";
import { AppwriteCloudPanel } from "@/app/appwrite-cloud-panel";

const defaultSettings: Pick<WorkspaceSettings, "theme" | "time_zone" | "locale"> = {
  theme: "dark",
  time_zone: "UTC",
  locale: "en",
};

export function SettingsPanel({
  onThemeChange,
}: {
  onThemeChange: (theme: "dark" | "light") => void;
}) {
  const [settings, setSettings] = useState(defaultSettings);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    void api.settings()
      .then((saved) => {
        setSettings(saved);
        onThemeChange(saved.theme);
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load workspace settings.");
      })
      .finally(() => setLoading(false));
  }, [onThemeChange]);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const saved = await api.updateSettings(settings);
      setSettings(saved);
      onThemeChange(saved.theme);
      setNotice("Settings saved.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save settings.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <div className="dashboard"><p className="loading-copy">Loading workspace settings…</p></div>;

  return (
    <div className="dashboard management-page">
      <div className="welcome-row">
        <div>
          <p className="eyebrow">YOUR WORKSPACE</p>
          <h1>System settings<span className="greeting-dot">.</span></h1>
          <p className="welcome-copy">Personalize your workspace preferences.</p>
        </div>
        <span className="phase-badge"><span /> PHASE 02 <b>PREFERENCES</b></span>
      </div>
      {error && <div className="form-error management-message" role="alert">{error}</div>}
      {notice && <div className="success-message management-message" role="status">{notice}</div>}
      <form className="panel settings-form" onSubmit={(event) => void save(event)}>
        <div className="panel-heading"><div><h2>Appearance and locale</h2><p>Preferences are saved to your authenticated account.</p></div><span className="panel-icon">⚙</span></div>
        <div className="settings-fields">
          <label htmlFor="theme">Color theme</label>
          <select
            id="theme"
            value={settings.theme}
            onChange={(event) => setSettings((current) => ({
              ...current,
              theme: event.target.value === "light" ? "light" : "dark",
            }))}
          >
            <option value="dark">Dark</option>
            <option value="light">Light</option>
          </select>
          <label htmlFor="time-zone">Time zone</label>
          <input
            id="time-zone"
            value={settings.time_zone}
            onChange={(event) => setSettings((current) => ({ ...current, time_zone: event.target.value }))}
            placeholder="UTC or America/Chicago"
            maxLength={64}
          />
          <label htmlFor="locale">Locale</label>
          <input
            id="locale"
            value={settings.locale}
            onChange={(event) => setSettings((current) => ({ ...current, locale: event.target.value }))}
            placeholder="en"
            maxLength={16}
          />
        </div>
        <div className="settings-submit-row"><p>Use an IANA time zone such as <code>America/Chicago</code>.</p><button className="primary-button provider-save" disabled={busy}>{busy ? "Saving…" : "Save preferences"}</button></div>
      </form>
      <AppwriteCloudPanel />
    </div>
  );
}

