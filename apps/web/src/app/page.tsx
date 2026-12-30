"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiRequestError, User } from "@/lib/api";
import { ProvidersPanel } from "@/app/providers-panel";
import { SettingsPanel } from "@/app/settings-panel";
import { AgentsPanel } from "@/app/agents-panel";
import { WorkflowsPanel } from "@/app/workflows-panel";
import { SeoPanel } from "@/app/seo-panel";
import { ContentPanel } from "@/app/content-panel";
import { ImageStudioPanel } from "@/app/image-studio-panel";
import { WordPressPanel } from "@/app/wordpress-panel";

const navigation = [
  { label: "Overview", icon: "◫", section: "overview", available: true },
  { label: "Command Center", icon: "⌘", section: "command", available: false },
  { label: "Virtual Office", icon: "▦", section: "office", available: false },
  { label: "Agents", icon: "✳", section: "agents", available: true },
  { label: "Workflows", icon: "⌁", section: "workflows", available: true },
  { label: "SEO Intelligence", icon: "⌕", section: "seo", available: true },
  { label: "Content Studio", icon: "▤", section: "content", available: true },
  { label: "Image Studio", icon: "◉", section: "images", available: true },
  { label: "WordPress", icon: "W", section: "wordpress", available: true },
  { label: "Analytics", icon: "▥", section: "analytics", available: false },
  { label: "Provider Integrations", icon: "◈", section: "providers", available: true },
  { label: "System Settings", icon: "⚙", section: "settings", available: true },
];

type WorkspaceSection = "overview" | "providers" | "settings" | "agents" | "workflows" | "seo" | "content" | "images" | "wordpress";

const metrics = [
  { label: "Total agents", icon: "✳" },
  { label: "Active agents", icon: "◉" },
  { label: "Running tasks", icon: "⌁" },
  { label: "Published content", icon: "▤" },
];

export default function Home() {
  const today = new Intl.DateTimeFormat("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  }).format(new Date()).toUpperCase();
  const [user, setUser] = useState<User | null>(null);
  const [booting, setBooting] = useState(true);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [lightTheme, setLightTheme] = useState(false);
  const [section, setSection] = useState<WorkspaceSection>("overview");
  const [providerCount, setProviderCount] = useState<number | null>(null);
  const [providerRefresh, setProviderRefresh] = useState(0);
  const applyTheme = useCallback((theme: "dark" | "light") => {
    setLightTheme(theme === "light");
    window.localStorage.setItem("agent-os-theme", theme);
  }, []);

  useEffect(() => {
    const savedTheme = window.localStorage.getItem("agent-os-theme");
    if (savedTheme === "light") setLightTheme(true);
    void Promise.all([
      api.health().then(() => setApiOnline(true)).catch(() => setApiOnline(false)),
      api.me().then(async (signedIn) => {
        setUser(signedIn);
        try {
          const preferences = await api.settings();
          applyTheme(preferences.theme);
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : "Could not load workspace preferences.");
        }
      }).catch((reason: unknown) => {
        if (!(reason instanceof ApiRequestError) || reason.status !== 401) {
          setError(reason instanceof Error ? reason.message : "Could not check the current session.");
        }
      }),
    ]).finally(() => setBooting(false));
  }, [applyTheme]);

  useEffect(() => {
    document.documentElement.dataset.theme = lightTheme ? "light" : "dark";
    window.localStorage.setItem("agent-os-theme", lightTheme ? "light" : "dark");
  }, [lightTheme]);

  useEffect(() => {
    if (!user) {
      setProviderCount(null);
      return;
    }
    void api.providers()
      .then((providers) =>
        setProviderCount(providers.filter((provider) => provider.credential_configured).length),
      )
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load provider status.");
      });
  }, [user, providerRefresh]);

  function toggleTheme() {
    const theme = lightTheme ? "dark" : "light";
    applyTheme(theme);
    if (user) {
      void api.settings()
        .then((current) => api.updateSettings({ ...current, theme }))
        .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not save theme preference."));
    }
  }

  async function submitAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const signedIn = authMode === "register"
        ? await api.register(email, password)
        : await api.login(email, password);
      setUser(signedIn);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    setBusy(true);
    setError("");
    try {
      await api.logout();
      setUser(null);
      setSection("overview");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not sign out.");
    } finally {
      setBusy(false);
    }
  }

  if (booting) return <main className="boot-screen"><span className="brand-mark">A</span><p>Connecting to AGENT OS</p></main>;

  if (!user) {
    return (
      <main className="auth-layout">
        <section className="auth-visual">
          <div className="auth-brand"><span className="brand-mark">A</span><span>AGENT OS</span></div>
          <div className="auth-headline">
            <p className="eyebrow">YOUR AI WORKFORCE, IN SYNC</p>
            <h1>Make room for<br /><span>what&apos;s next.</span></h1>
            <p>One secure workspace to coordinate agents, workflows, and the work that moves your business forward.</p>
          </div>
          <div className="orbital-art" aria-hidden="true"><div className="orbit orbit-one" /><div className="orbit orbit-two" /><div className="orb-core">A</div><i className="orbit-dot dot-one" /><i className="orbit-dot dot-two" /><i className="orbit-dot dot-three" /></div>
          <span className="visual-caption">DESIGNED FOR TEAMS THAT THINK AHEAD</span>
        </section>
        <section className="auth-panel">
          <button className="theme-toggle auth-theme" onClick={() => setLightTheme(!lightTheme)} aria-label="Toggle color theme">{lightTheme ? "☾" : "☼"}</button>
          <div className="auth-card">
            <p className="eyebrow">{authMode === "login" ? "WELCOME BACK" : "GET STARTED"}</p>
            <h2>{authMode === "login" ? "Sign in to your workspace" : "Create your workspace account"}</h2>
            <p className="auth-subtitle">Your command center for intelligent work.</p>
            {error && <div className="form-error" role="alert">{error}</div>}
            <form onSubmit={submitAuth}>
              <label htmlFor="email">Work email</label>
              <input id="email" type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@company.com" />
              <label htmlFor="password">Password</label>
              <input id="password" type="password" autoComplete={authMode === "login" ? "current-password" : "new-password"} minLength={12} maxLength={128} required value={password} onChange={(event) => setPassword(event.target.value)} placeholder="At least 12 characters" />
              <button className="primary-button auth-submit" disabled={busy || apiOnline === false}>{busy ? "Please wait…" : authMode === "login" ? "Sign in" : "Create account"}<span>↗</span></button>
            </form>
            <p className="auth-switch">{authMode === "login" ? "New to AGENT OS?" : "Already have an account?"}{" "}
              <button onClick={() => { setError(""); setAuthMode(authMode === "login" ? "register" : "login"); }}>{authMode === "login" ? "Create account" : "Sign in"}</button>
            </p>
            {apiOnline === false && <p className="api-warning">Backend unavailable. Start the API to authenticate.</p>}
            <p className="privacy-note"><span>◈</span> Credentials are sent directly to your configured backend.</p>
          </div>
        </section>
      </main>
    );
  }

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <a className="app-brand" href="#" aria-label="AGENT OS overview"><span className="brand-mark">A</span><span>AGENT <b>OS</b></span></a>
        <div className="workspace-picker"><div className="workspace-avatar">W</div><div><strong>Workspace</strong><small>Personal workspace</small></div><span className="chevron">⌄</span></div>
        <p className="nav-heading">WORKSPACE</p>
        <nav aria-label="Main navigation">
          {navigation.map((item) => (
            <button
              className={`nav-item ${section === item.section ? "selected" : ""} ${!item.available ? "nav-disabled" : ""}`}
              key={item.label}
              aria-current={section === item.section ? "page" : undefined}
              title={item.available ? undefined : "Planned for a later phase"}
              disabled={!item.available}
              onClick={() => {
                if (item.section === "overview" || item.section === "providers" || item.section === "settings" || item.section === "agents" || item.section === "workflows" || item.section === "seo" || item.section === "content" || item.section === "images" || item.section === "wordpress") {
                  setSection(item.section);
                }
              }}
            >
              <span className="nav-icon">{item.icon}</span><span>{item.label}</span>{!item.available && <span className="nav-lock">·</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="phase-card"><span className="phase-indicator" /><div><strong>Phase 09 · WordPress</strong><small>Approval-gated publishing</small></div></div>
          <div className="account-row"><div className="user-avatar">{user.email.slice(0, 1).toUpperCase()}</div><div className="account-copy"><strong>{user.email}</strong><small>Workspace owner</small></div><button className="signout-button" onClick={signOut} disabled={busy} title="Sign out" aria-label="Sign out">↗</button></div>
        </div>
      </aside>
      <section className="main-content">
        <header className="topbar"><div className="breadcrumb">Workspace <span>/</span> <b>{navigation.find((item) => item.section === section)?.label ?? "Overview"}</b></div><div className="topbar-actions"><div className={`connection-status ${apiOnline ? "online" : "offline"}`}><i />{apiOnline ? "API connected" : "API unavailable"}</div><button className="theme-toggle" onClick={toggleTheme} aria-label="Toggle color theme">{lightTheme ? "☾" : "☼"}</button></div></header>
        {section === "providers" ? (
          <ProvidersPanel onUpdated={() => setProviderRefresh((current) => current + 1)} />
        ) : section === "settings" ? (
          <SettingsPanel onThemeChange={applyTheme} />
        ) : section === "agents" ? (
          <AgentsPanel />
        ) : section === "workflows" ? (
          <WorkflowsPanel />
        ) : section === "seo" ? (
          <SeoPanel />
        ) : section === "content" ? (
          <ContentPanel />
        ) : section === "images" ? (
          <ImageStudioPanel />
        ) : section === "wordpress" ? (
          <WordPressPanel />
        ) : <div className="dashboard">
          <div className="welcome-row"><div><p className="eyebrow">{today}</p><h1>Good morning<span className="greeting-dot">.</span></h1><p className="welcome-copy">Your workspace is ready. Let&apos;s build your AI workforce.</p></div><div className="phase-badge"><span /> PHASE 09 <b>WORDPRESS</b></div></div>
          <div className="setup-banner"><div className="banner-icon">W</div><div className="banner-copy"><strong>Stage approved content in WordPress</strong><p>Connect an existing website, test its REST API, and explicitly create a draft or schedule a reviewed article.</p></div><button className="secondary-button" onClick={() => setSection("wordpress")}>Open WordPress Manager</button></div>
          <div className="section-title"><div><h2>Workspace overview</h2><p>Live operational data will appear as features are connected.</p></div><span className="live-label"><i /> LIVE CONNECTION</span></div>
          <div className="metric-grid">
            {metrics.map((metric) => <article className="metric-card" key={metric.label}><div className="metric-top"><span>{metric.label}</span><span className="metric-icon">{metric.icon}</span></div><div className="metric-value">—</div><div className="metric-foot"><span className="metric-pending">Not available yet</span><span className="metric-dash">···</span></div></article>)}
          </div>
          <div className="lower-grid">
            <article className="panel activity-panel"><div className="panel-heading"><div><h3>Activity stream</h3><p>Events from your workspace</p></div><span className="panel-icon">⌁</span></div><div className="empty-state"><div className="empty-visual"><span>◌</span><i /><i /><i /></div><strong>Nothing happening yet</strong><p>Real activity will show here when agents and workflows are set up.</p></div></article>
            <article className="panel system-panel"><div className="panel-heading"><div><h3>System status</h3><p>Connection health</p></div><span className="panel-icon">◈</span></div><div className="status-list"><div className="status-row"><span><i className={apiOnline ? "status-good" : "status-bad"} />Backend API</span><b>{apiOnline ? "Connected" : "Unavailable"}</b></div><div className="status-row"><span><i className="status-pending" />Database</span><b>Not checked</b></div><div className="status-row"><span><i className="status-pending" />Agent runtime</span><b>Not configured</b></div><div className="status-row"><span><i className="status-pending" />Provider credentials</span><b>{providerCount === null ? "Loading" : providerCount ? `${providerCount} saved · untested` : "None stored"}</b></div></div><div className="system-note"><span>ⓘ</span> Provider keys are stored encrypted; connection tests are not available yet.</div></article>
          </div>
          <footer className="dashboard-footer"><span>AGENT OS <b>0.2.0</b></span><span>Phase 2 · Workspace and providers</span></footer>
        </div>}
        {error && <div className="toast-error" role="alert">{error}</div>}
      </section>
    </main>
  );
}

