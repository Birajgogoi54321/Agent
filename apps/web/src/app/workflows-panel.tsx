"use client";

import { useCallback, useEffect, useState } from "react";
import {
  addEdge,
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Agent,
  api,
  Workflow,
  WorkflowExecution,
  WorkflowExecutionEvent,
  WorkflowNode,
  WorkflowEdge,
} from "@/lib/api";

const palette: { type: WorkflowNode["type"]; label: string }[] = [
  { type: "trigger", label: "Start trigger" },
  { type: "agent", label: "Agent" },
  { type: "condition", label: "Condition" },
  { type: "api", label: "API action" },
  { type: "approval", label: "Approval" },
  { type: "delay", label: "Delay" },
];

function WorkflowStudio() {
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [name, setName] = useState("SEO content workflow");
  const [description, setDescription] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([
    { id: "trigger-1", type: "default", position: { x: 40, y: 150 }, data: { label: "Start trigger", kind: "trigger" } },
  ]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [executions, setExecutions] = useState<WorkflowExecution[]>([]);
  const [selectedExecution, setSelectedExecution] = useState<number | null>(null);
  const [events, setEvents] = useState<WorkflowExecutionEvent[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const reload = useCallback(async () => {
    const [savedWorkflows, savedAgents] = await Promise.all([api.workflows(), api.agents()]);
    setWorkflows(savedWorkflows);
    setAgents(savedAgents);
  }, []);

  useEffect(() => {
    void reload().catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not load workflows."));
  }, [reload]);

  useEffect(() => {
    if (selectedExecution === null) return;
    let active = true;
    const load = async () => {
      try {
        const nextEvents = await api.workflowExecutionEvents(selectedExecution);
        if (active) setEvents(nextEvents);
      } catch (reason) {
        if (active) setError(reason instanceof Error ? reason.message : "Could not load execution events.");
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 2500);
    return () => { active = false; window.clearInterval(timer); };
  }, [selectedExecution]);

  const onConnect = useCallback(
    (connection: Connection) => setEdges((current) => addEdge({ ...connection, id: `edge-${Date.now()}` }, current)),
    [setEdges],
  );

  function addNode(type: WorkflowNode["type"]) {
    const id = `${type}-${Date.now()}`;
    setNodes((current) => [
      ...current,
      {
        id,
        type: "default",
        position: { x: 220 + current.length * 35, y: 90 + current.length * 55 },
        data: {
          label: palette.find((item) => item.type === type)?.label ?? type,
          kind: type,
          agentId: type === "agent" && agents[0] ? agents[0].id : undefined,
          prompt: type === "agent" ? "Execute this workflow step." : undefined,
          seconds: type === "delay" ? 60 : undefined,
          url: type === "api" ? "" : undefined,
          method: type === "api" ? "POST" : undefined,
        },
      },
    ]);
  }

  async function saveWorkflow() {
    setBusy(true);
    setError("");
    setNotice("");
    const graphNodes: WorkflowNode[] = nodes.map((node) => ({
      id: node.id,
      type: (node.data.kind as WorkflowNode["type"]) ?? "trigger",
      position: node.position,
      data: node.data,
    }));
    const graphEdges: WorkflowEdge[] = edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      sourceHandle: edge.sourceHandle ?? null,
      label: typeof edge.label === "string" ? edge.label : null,
      data: edge.data ?? {},
    }));
    try {
      const saved = selected
        ? await api.updateWorkflow(selected, { name, description, enabled, nodes: graphNodes, edges: graphEdges })
        : await api.createWorkflow({ name, description, enabled, nodes: graphNodes, edges: graphEdges });
      setSelected(saved.id);
      setNotice(`Workflow saved as version ${saved.current_version}.`);
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save workflow.");
    } finally {
      setBusy(false);
    }
  }

  async function loadWorkflow(workflow: Workflow) {
    setSelected(workflow.id);
    setName(workflow.name);
    setDescription(workflow.description);
    setEnabled(workflow.enabled);
    try {
      const versions = await api.workflowVersions(workflow.id);
      const latest = versions[0];
      if (latest) {
        setNodes(latest.graph_json.nodes.map((node) => ({
          id: node.id,
          type: "default",
          position: node.position,
          data: { ...node.data, kind: node.type, label: node.data.label ?? node.type },
        })));
        setEdges(latest.graph_json.edges.map((edge) => ({
          id: edge.id,
          source: edge.source,
          target: edge.target,
          sourceHandle: edge.sourceHandle ?? undefined,
          label: edge.label ?? undefined,
          data: edge.data,
        })));
      }
      setExecutions(await api.workflowExecutions(workflow.id));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load workflow.");
    }
  }

  async function executeWorkflow() {
    if (selected === null) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const execution = await api.executeWorkflow(selected, {});
      setExecutions((current) => [execution, ...current]);
      setSelectedExecution(execution.id);
      setNotice("Workflow execution queued on the durable broker.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not queue workflow.");
    } finally {
      setBusy(false);
    }
  }

  async function resumeExecution() {
    if (selectedExecution === null) return;
    setBusy(true);
    setError("");
    try {
      await api.resumeWorkflowExecution(selectedExecution);
      setNotice("Waiting workflow resumed.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not resume workflow.");
    } finally {
      setBusy(false);
    }
  }

  async function deleteWorkflow() {
    if (selected === null) return;
    if (!window.confirm("Delete this workflow and its stored versions/executions?")) return;
    setBusy(true);
    setError("");
    try {
      await api.deleteWorkflow(selected);
      setSelected(null);
      setNotice("Workflow deleted.");
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not delete workflow.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="dashboard management-page">
      <div className="welcome-row">
        <div><p className="eyebrow">VISUAL EXECUTION GRAPH</p><h1>Workflow Studio<span className="greeting-dot">.</span></h1><p className="welcome-copy">Design validated, versioned backend workflows with real execution events.</p></div>
        <span className="phase-badge"><span /> PHASE 05 <b>WORKFLOWS</b></span>
      </div>
      {error && <div className="form-error management-message" role="alert">{error}</div>}
      {notice && <div className="success-message management-message" role="status">{notice}</div>}
      <div className="workflow-layout">
        <aside className="panel workflow-library">
          <div className="panel-heading"><div><h2>Workflows</h2><p>{workflows.length} saved</p></div><span className="panel-icon">⌁</span></div>
          <button className="secondary-button workflow-new" onClick={() => { setSelected(null); setName("New workflow"); setDescription(""); setNodes([{ id: `trigger-${Date.now()}`, type: "default", position: { x: 50, y: 150 }, data: { label: "Start trigger", kind: "trigger" } }]); setEdges([]); }}>New workflow</button>
          <div className="workflow-list">
            {workflows.map((workflow) => <button className={selected === workflow.id ? "selected" : ""} key={workflow.id} onClick={() => void loadWorkflow(workflow)}><strong>{workflow.name}</strong><small>v{workflow.current_version} · {workflow.enabled ? "enabled" : "disabled"}</small></button>)}
          </div>
          <div className="workflow-palette">
            <p>Node palette</p>
            {palette.map((item) => <button key={item.type} onClick={() => addNode(item.type)}><span>+</span>{item.label}</button>)}
          </div>
        </aside>
        <section className="panel workflow-canvas">
          <div className="workflow-toolbar">
            <input aria-label="Workflow name" value={name} onChange={(event) => setName(event.target.value)} />
            <label className="provider-enable"><input type="checkbox" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />Enabled</label>
            <button className="primary-button provider-save" disabled={busy} onClick={() => void saveWorkflow()}>Save version</button>
            <button className="secondary-button" disabled={selected === null || busy} onClick={() => void executeWorkflow()}>Execute</button>
            {selected !== null && <button className="danger-button" disabled={busy} onClick={() => void deleteWorkflow()}>Delete</button>}
          </div>
          <div className="workflow-flow">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              fitView
            >
              <Background />
              <Controls />
              <MiniMap />
            </ReactFlow>
          </div>
        </section>
        <aside className="panel workflow-runs">
          <div className="panel-heading"><div><h2>Executions</h2><p>Persisted Celery-backed runs</p></div><span className="panel-icon">◷</span></div>
          {selected === null ? <p className="empty-audit">Save a workflow first.</p> : (
            <>
              <div className="run-list">
                {executions.map((execution) => <button type="button" key={execution.id} onClick={() => setSelectedExecution(execution.id)}><strong>Run #{execution.id}</strong><span className={`task-status ${execution.status.toLowerCase()}`}>{execution.status}</span></button>)}
              </div>
              {selectedExecution !== null && <button className="secondary-button workflow-resume" onClick={() => void resumeExecution()} disabled={busy}>Approve/resume waiting</button>}
              <div className="execution-events">
                {events.map((event) => <article key={event.id}><strong>{event.status}</strong><p>{event.message}</p><small>{event.node_id ?? "workflow"} · {new Date(event.created_at).toLocaleTimeString()}</small></article>)}
              </div>
            </>
          )}
        </aside>
      </div>
    </div>
  );
}

export function WorkflowsPanel() {
  return <ReactFlowProvider><WorkflowStudio /></ReactFlowProvider>;
}
