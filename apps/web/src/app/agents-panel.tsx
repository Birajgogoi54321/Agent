"use client";

import { FormEvent, useEffect, useState } from "react";
import { Agent, AgentTask, api, AIModel, MemoryRecord, OrchestratorRun, OrchestratorStep, ProviderName } from "@/lib/api";

type AgentDraft = Omit<Agent, "id" | "organization_id" | "status" | "created_at" | "updated_at">;

const blank: AgentDraft = {
  name: "",
  description: "",
  department: "Management",
  role: "Business Assistant",
  system_instructions: "",
  provider: null,
  model_id: null,
  max_execution_seconds: 120,
  max_tokens: 4096,
  max_concurrency: 1,
  max_spend_usd: 0,
  template: null,
  allowed_tools: [],
  permission_profile: "read_only",
  memory_enabled: false,
  max_depth: 1,
};

export function AgentsPanel() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [models, setModels] = useState<AIModel[]>([]);
  const [draft, setDraft] = useState<AgentDraft>(blank);
  const [selected, setSelected] = useState<number | null>(null);
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [taskTitle, setTaskTitle] = useState("");
  const [taskPrompt, setTaskPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [memory, setMemory] = useState<MemoryRecord[]>([]);
  const [runs, setRuns] = useState<OrchestratorRun[]>([]);
  const [runSteps, setRunSteps] = useState<OrchestratorStep[]>([]);
  const [runTitle, setRunTitle] = useState("");
  const [runPrompt, setRunPrompt] = useState("");
  const [memoryTitle, setMemoryTitle] = useState("");
  const [memoryContent, setMemoryContent] = useState("");

  async function reload() {
    const [savedAgents, discovered, savedMemory, savedRuns] = await Promise.all([
      api.agents(),
      api.providerModels(),
      api.memory(),
      api.orchestratorRuns(),
    ]);
    setAgents(savedAgents);
    setModels(discovered);
    setMemory(savedMemory);
    setRuns(savedRuns);
  }

  useEffect(() => {
    void reload().catch((reason: unknown) => {
      setError(reason instanceof Error ? reason.message : "Could not load agents.");
    });
  }, []);

  useEffect(() => {
    if (selected === null) return;
    void api.agentTasks(selected)
      .then(setTasks)
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not load task history."));
  }, [selected]);

  async function createAgent(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const created = await api.createAgent(draft);
      setAgents((current) => [created, ...current]);
      setSelected(created.id);
      setDraft(blank);
      setNotice(`${created.name} created.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create agent.");
    } finally {
      setBusy(false);
    }
  }

  async function executeTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selected === null) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const task = await api.executeAgentTask(selected, taskTitle, taskPrompt);
      setTasks((current) => [task, ...current]);
      setTaskTitle("");
      setTaskPrompt("");
      setNotice(task.status === "Completed"
        ? `Task completed with ${task.provider}/${task.model_id}.`
        : "Task failed; inspect the execution result.");
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not execute task.");
      if (selected !== null) {
        try { setTasks(await api.agentTasks(selected)); } catch {}
      }
    } finally {
      setBusy(false);
    }
  }

  async function createMemory(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selected === null) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.createMemory({
        category: "task",
        scope_id: null,
        title: memoryTitle,
        content: memoryContent,
        source: "User entered",
        confidence: 1,
      }, selected);
      setMemory(await api.memory());
      setMemoryTitle("");
      setMemoryContent("");
      setNotice("Structured memory saved.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save memory.");
    } finally {
      setBusy(false);
    }
  }

  async function startRun(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selected === null) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const run = await api.createOrchestratorRun({
        title: runTitle,
        prompt: runPrompt,
        agent_ids: [selected],
        max_depth: 1,
        max_steps: 1,
        max_concurrency: 1,
        max_tokens: 4096,
        max_spend_usd: 1,
        max_retries: 1,
      });
      setRuns((current) => [run, ...current]);
      setRunSteps(await api.orchestratorSteps(run.id));
      setRunTitle("");
      setRunPrompt("");
      setNotice(`Orchestrator run ${run.status.toLowerCase()}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start orchestrator run.");
      setRuns(await api.orchestratorRuns());
    } finally {
      setBusy(false);
    }
  }

  const catalogForProvider = models.filter((model) => model.provider === draft.provider);

  return (
    <div className="dashboard management-page">
      <div className="welcome-row">
        <div><p className="eyebrow">BOUNDED MODEL EXECUTION</p><h1>Agent management<span className="greeting-dot">.</span></h1><p className="welcome-copy">Create persisted agents and execute real, tenant-scoped provider calls.</p></div>
        <span className="phase-badge"><span /> PHASE 04 <b>ORCHESTRATOR</b></span>
      </div>
      {error && <div className="form-error management-message" role="alert">{error}</div>}
      {notice && <div className="success-message management-message" role="status">{notice}</div>}
      <div className="agent-layout">
        <form className="panel agent-builder" onSubmit={(event) => void createAgent(event)}>
          <div className="panel-heading"><div><h2>Create agent</h2><p>Exact provider/model selection only</p></div><span className="panel-icon">✳</span></div>
          <label htmlFor="agent-name">Name</label>
          <input id="agent-name" required value={draft.name} onChange={(event) => setDraft((current) => ({ ...current, name: event.target.value }))} />
          <label htmlFor="agent-role">Department</label>
          <select id="agent-role" value={draft.department} onChange={(event) => setDraft((current) => ({ ...current, department: event.target.value }))}>
            <option>Management</option><option>Research</option><option>SEO</option><option>Content</option><option>Creative</option><option>Development</option><option>Publishing</option><option>Analytics</option>
          </select>
          <label htmlFor="agent-role-name">Role</label>
          <input id="agent-role-name" value={draft.role} onChange={(event) => setDraft((current) => ({ ...current, role: event.target.value }))} />
          <label htmlFor="agent-template">Reusable template</label>
          <select id="agent-template" value={draft.template ?? ""} onChange={(event) => setDraft((current) => ({ ...current, template: event.target.value || null }))}>
            <option value="">Custom agent</option>
            <option value="research">Research Agent</option>
            <option value="coding">Coding Agent</option>
            <option value="content_writer">Content Writer</option>
            <option value="seo_specialist">SEO Specialist</option>
            <option value="image_designer">Image Designer</option>
            <option value="data_analyst">Data Analyst</option>
            <option value="wordpress_publisher">WordPress Publisher</option>
            <option value="business_assistant">Business Assistant</option>
          </select>
          <label htmlFor="agent-instructions">System instructions</label>
          <textarea id="agent-instructions" required value={draft.system_instructions} onChange={(event) => setDraft((current) => ({ ...current, system_instructions: event.target.value }))} />
          <label htmlFor="agent-provider">Provider</label>
          <select
            id="agent-provider"
            value={draft.provider ?? ""}
            onChange={(event) => setDraft((current) => ({
              ...current,
              provider: event.target.value ? event.target.value as ProviderName : null,
              model_id: null,
            }))}
          >
            <option value="">Select a provider</option>
            {["anthropic", "gemini", "openai", "groq", "openrouter", "mistral"].map((provider) => <option value={provider} key={provider}>{provider}</option>)}
          </select>
          <label htmlFor="agent-model">Verified model</label>
          <select
            id="agent-model"
            value={draft.model_id ?? ""}
            disabled={!draft.provider}
            onChange={(event) => setDraft((current) => ({ ...current, model_id: event.target.value || null }))}
          >
            <option value="">Select discovered model</option>
            {catalogForProvider.map((model) => <option value={model.model_id} key={model.model_id}>{model.display_name ?? model.model_id}</option>)}
          </select>
          <div className="agent-limit-grid">
            <label>Max seconds<input type="number" min={1} max={900} value={draft.max_execution_seconds} onChange={(event) => setDraft((current) => ({ ...current, max_execution_seconds: Number(event.target.value) }))} /></label>
            <label>Max tokens<input type="number" min={1} max={128000} value={draft.max_tokens} onChange={(event) => setDraft((current) => ({ ...current, max_tokens: Number(event.target.value) }))} /></label>
            <label>Concurrency<input type="number" min={1} max={16} value={draft.max_concurrency} onChange={(event) => setDraft((current) => ({ ...current, max_concurrency: Number(event.target.value) }))} /></label>
          </div>
          <label htmlFor="agent-permission">Permission profile</label>
          <select id="agent-permission" value={draft.permission_profile} onChange={(event) => setDraft((current) => ({ ...current, permission_profile: event.target.value as "read_only" | "draft_only" | "publish_with_approval" }))}>
            <option value="read_only">Read only</option>
            <option value="draft_only">Draft only</option>
            <option value="publish_with_approval">Publish with approval</option>
          </select>
          <label className="provider-enable"><input type="checkbox" checked={draft.memory_enabled} onChange={(event) => setDraft((current) => ({ ...current, memory_enabled: event.target.checked }))} />Enable structured memory</label>
          <button className="primary-button provider-save" disabled={busy}>Create agent</button>
        </form>
        <section className="panel agent-list">
          <div className="panel-heading"><div><h2>Agents</h2><p>{agents.length} persisted agent{agents.length === 1 ? "" : "s"}</p></div><span className="panel-icon">◉</span></div>
          {agents.length === 0 ? <p className="empty-audit">No agents created.</p> : (
            <div className="agent-items">
              {agents.map((agent) => (
                <button className={`agent-row ${selected === agent.id ? "selected" : ""}`} key={agent.id} onClick={() => setSelected(agent.id)}>
                  <span className="agent-avatar">{agent.name.slice(0, 1).toUpperCase()}</span><span><strong>{agent.name}</strong><small>{agent.department} · {agent.status}</small></span><b>{agent.provider && agent.model_id ? `${agent.provider}/${agent.model_id}` : "Not routed"}</b>
                </button>
              ))}
            </div>
          )}
        </section>
        <section className="panel agent-task-panel">
          <div className="panel-heading"><div><h2>Execute task</h2><p>Direct provider execution with persisted history</p></div><span className="panel-icon">⌁</span></div>
          {selected === null ? <p className="empty-audit">Select an agent first.</p> : (
            <form onSubmit={(event) => void executeTask(event)}>
              <label htmlFor="task-title">Title</label><input id="task-title" required value={taskTitle} onChange={(event) => setTaskTitle(event.target.value)} />
              <label htmlFor="task-prompt">Prompt</label><textarea id="task-prompt" required value={taskPrompt} onChange={(event) => setTaskPrompt(event.target.value)} />
              <button className="primary-button provider-save" disabled={busy}>Run task</button>
            </form>
          )}
        </section>
        <section className="panel agent-history">
          <div className="panel-heading"><div><h2>Execution history</h2><p>Real provider results and failures</p></div><span className="panel-icon">◷</span></div>
          {tasks.length === 0 ? <p className="empty-audit">No task executions yet.</p> : (
            <div className="task-list">
              {tasks.map((task) => (
                <article className="task-row" key={task.id}><div><strong>{task.title}</strong><span className={`task-status ${task.status.toLowerCase()}`}>{task.status}</span></div><p>{task.status === "Completed" ? task.result_text : task.error_message ?? "Execution in progress or waiting."}</p><small>{task.provider && task.model_id ? `${task.provider}/${task.model_id} · ` : ""}{task.input_tokens ?? "—"} in / {task.output_tokens ?? "—"} out</small></article>
              ))}
            </div>
          )}
        </section>
        <section className="panel agent-memory-panel">
          <div className="panel-heading"><div><h2>Structured memory</h2><p>Tenant-isolated records for the selected agent</p></div><span className="panel-icon">◈</span></div>
          {selected === null ? <p className="empty-audit">Select an agent first.</p> : (
            <form onSubmit={(event) => void createMemory(event)}>
              <label htmlFor="memory-title">Title</label><input id="memory-title" required value={memoryTitle} onChange={(event) => setMemoryTitle(event.target.value)} />
              <label htmlFor="memory-content">Content</label><textarea id="memory-content" required value={memoryContent} onChange={(event) => setMemoryContent(event.target.value)} />
              <button className="primary-button provider-save" disabled={busy}>Save memory</button>
            </form>
          )}
          {memory.length > 0 && <div className="memory-list">{memory.slice(0, 8).map((item) => <article key={item.id}><strong>{item.title}</strong><p>{item.content}</p><small>{item.category} · confidence {item.confidence}</small></article>)}</div>}
        </section>
        <section className="panel orchestrator-panel">
          <div className="panel-heading"><div><h2>Bounded orchestrator</h2><p>Sequential assignment with persisted steps</p></div><span className="panel-icon">⌁</span></div>
          {selected === null ? <p className="empty-audit">Select an agent first.</p> : (
            <form onSubmit={(event) => void startRun(event)}>
              <label htmlFor="run-title">Run title</label><input id="run-title" required value={runTitle} onChange={(event) => setRunTitle(event.target.value)} />
              <label htmlFor="run-prompt">Request</label><textarea id="run-prompt" required value={runPrompt} onChange={(event) => setRunPrompt(event.target.value)} />
              <button className="primary-button provider-save" disabled={busy}>Run orchestrator</button>
            </form>
          )}
          {runs.length > 0 && <div className="run-list">{runs.slice(0, 6).map((run) => <button type="button" key={run.id} onClick={() => void api.orchestratorSteps(run.id).then(setRunSteps).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not load steps."))}><strong>{run.title}</strong><span className={`task-status ${run.status.toLowerCase()}`}>{run.status}</span></button>)}</div>}
          {runSteps.length > 0 && <div className="step-list">{runSteps.map((step) => <article key={step.id}><strong>{step.sequence}. {step.title}</strong><p>{step.status === "Completed" ? step.result_text : step.error_message ?? "Queued or working."}</p></article>)}</div>}
        </section>
      </div>
    </div>
  );
}
