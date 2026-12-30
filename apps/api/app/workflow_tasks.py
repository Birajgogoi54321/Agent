import ipaddress
import json
import socket
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import httpx
from celery.exceptions import Retry

from app.celery_app import celery_app
from app.core.database import SessionLocal
from app.models import (
    Agent,
    AgentTask,
    ProviderConfig,
    WorkflowExecution,
    WorkflowExecutionEvent,
)
from app.model_router import ModelRoutingError, route_model
from app.providers_adapters import ProviderAdapterError, create_adapter
from app.security import CredentialEncryptionUnavailable, decrypt_credential
from sqlalchemy import select


def add_event(db, execution, status, message, node_id=None, payload=None):
    db.add(
        WorkflowExecutionEvent(
            organization_id=execution.organization_id,
            execution_id=execution.id,
            node_id=node_id,
            status=status,
            message=message[:1000],
            payload_json=json.dumps(payload) if payload is not None else None,
        )
    )


def public_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        return False
    for family, _, _, _, sockaddr in addresses:
        address = sockaddr[0]
        try:
            ip = ipaddress.ip_address(address)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
        except ValueError:
            return False
    return True


def topological_nodes(graph):
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    node_by_id = {node["id"]: node for node in nodes if isinstance(node, dict)}
    adjacency = {node_id: [] for node_id in node_by_id}
    indegree = {node_id: 0 for node_id in node_by_id}
    for edge in edges:
        source = edge.get("source")
        target = edge.get("target")
        if source in adjacency and target in indegree:
            adjacency[source].append(edge)
            indegree[target] += 1
    ready = [node_id for node_id, count in indegree.items() if count == 0]
    ordered = []
    while ready:
        node_id = ready.pop(0)
        ordered.append(node_by_id[node_id])
        for edge in adjacency[node_id]:
            target = edge["target"]
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    if len(ordered) != len(node_by_id):
        raise RuntimeError("Workflow dependency cycle")
    return ordered, adjacency


@celery_app.task(bind=True, name="app.workflow_tasks.execute_workflow", max_retries=360)
def execute_workflow(self, execution_id: int):
    with SessionLocal() as db:
        execution = db.get(WorkflowExecution, execution_id)
        if execution is None:
            return {"status": "failed", "error": "execution_not_found"}
        if execution.status in {"Completed", "Cancelled"}:
            return {"status": execution.status.lower()}

        from app.models import WorkflowVersion
        version = db.get(WorkflowVersion, execution.workflow_version_id)
        if version is None:
            execution.status = "Failed"
            execution.error_type = "missing_version"
            execution.error_message = "Workflow version is unavailable"
            execution.completed_at = datetime.now(UTC)
            add_event(db, execution, "Failed", "Workflow version is unavailable")
            db.commit()
            return {"status": "failed"}

        try:
            graph = json.loads(version.graph_json)
        except json.JSONDecodeError:
            execution.status = "Failed"
            execution.error_type = "invalid_graph"
            execution.error_message = "Stored workflow graph is invalid"
            execution.completed_at = datetime.now(UTC)
            add_event(db, execution, "Failed", "Stored workflow graph is invalid")
            db.commit()
            return {"status": "failed"}

        execution.status = "Running"
        execution.started_at = execution.started_at or datetime.now(UTC)
        db.commit()

        completed_events = db.scalars(
            select(WorkflowExecutionEvent).where(
                WorkflowExecutionEvent.execution_id == execution.id,
                WorkflowExecutionEvent.status == "Completed",
            )
        ).all()
        completed_node_ids = {event.node_id for event in completed_events if event.node_id}

        try:
            trigger_payload = json.loads(execution.trigger_payload)
        except json.JSONDecodeError:
            trigger_payload = {}
        context = dict(trigger_payload)
        ordered, adjacency = topological_nodes(graph)

        for node in ordered:
            node_id = node["id"]
            node_type = node.get("type")
            if node_id in completed_node_ids:
                continue

            if node_type == "trigger":
                add_event(db, execution, "Completed", "Trigger received", node_id, context)
                db.commit()
                continue

            if node_type == "approval":
                approval_events = db.scalars(
                    select(WorkflowExecutionEvent).where(
                        WorkflowExecutionEvent.execution_id == execution.id,
                        WorkflowExecutionEvent.node_id == node_id,
                        WorkflowExecutionEvent.status == "Queued",
                    )
                ).all()
                approved = any(
                    event.payload_json and json.loads(event.payload_json).get("approved") is True
                    for event in approval_events
                )
                if not approved:
                    execution.status = "Waiting"
                    add_event(
                        db,
                        execution,
                        "Waiting",
                        "Approval required",
                        node_id,
                        {"approvalRequired": True, "approved": False},
                    )
                    db.commit()
                    return {"status": "waiting"}
                add_event(db, execution, "Completed", "Approval granted", node_id)
                db.commit()
                continue

            if node_type == "delay":
                seconds = int(node.get("data", {}).get("seconds", 1))
                delay_events = db.scalars(
                    select(WorkflowExecutionEvent).where(
                        WorkflowExecutionEvent.execution_id == execution.id,
                        WorkflowExecutionEvent.node_id == node_id,
                        WorkflowExecutionEvent.status == "Waiting",
                    )
                    .order_by(WorkflowExecutionEvent.created_at.desc())
                    .limit(1)
                ).all()
                now = datetime.now(UTC)
                resume_at = None
                if delay_events:
                    try:
                        payload = json.loads(delay_events[0].payload_json or "{}")
                        resume_at = datetime.fromisoformat(payload["resumeAt"].replace("Z", "+00:00"))
                    except (KeyError, json.JSONDecodeError, ValueError):
                        resume_at = None
                if resume_at is None:
                    resume_at = now + timedelta(seconds=seconds)
                    execution.status = "Waiting"
                    add_event(
                        db,
                        execution,
                        "Waiting",
                        f"Delaying for {seconds} seconds",
                        node_id,
                        {"resumeAt": resume_at.isoformat()},
                    )
                    db.commit()
                    try:
                        raise self.retry(countdown=seconds)
                    except Retry:
                        raise
                if now < resume_at:
                    try:
                        raise self.retry(countdown=max(1, int((resume_at - now).total_seconds())))
                    except Retry:
                        raise
                add_event(db, execution, "Completed", "Delay completed", node_id)
                db.commit()
                continue

            if node_type == "condition":
                data = node.get("data", {})
                field = data.get("field")
                expected = data.get("value")
                operator = str(data.get("operator", "equals"))
                actual = context.get(field)
                if operator == "not_equals":
                    passed = actual != expected
                elif operator == "exists":
                    passed = field in context
                else:
                    passed = actual == expected
                context[f"condition:{node_id}"] = passed
                add_event(
                    db,
                    execution,
                    "Completed",
                    "Condition evaluated",
                    node_id,
                    {"passed": passed},
                )
                db.commit()
                continue

            if node_type == "api":
                data = node.get("data", {})
                url = data.get("url")
                method = str(data.get("method", "POST")).upper()
                if not public_url(url or ""):
                    execution.status = "Failed"
                    execution.error_type = "unsafe_api_url"
                    execution.error_message = "API action URL is not an allowed public HTTP(S) URL"
                    execution.completed_at = datetime.now(UTC)
                    add_event(db, execution, "Failed", execution.error_message, node_id)
                    db.commit()
                    return {"status": "failed"}
                try:
                    with httpx.Client(timeout=10.0) as client:
                        response = client.request(
                            method,
                            url,
                            headers={"Accept": "application/json"},
                            json=data.get("body") if method == "POST" else None,
                        )
                except httpx.HTTPError:
                    execution.status = "Failed"
                    execution.error_type = "api_action_failed"
                    execution.error_message = "API action could not reach the configured URL"
                    execution.completed_at = datetime.now(UTC)
                    add_event(db, execution, "Failed", execution.error_message, node_id)
                    db.commit()
                    return {"status": "failed"}
                if not response.is_success:
                    execution.status = "Failed"
                    execution.error_type = "api_action_failed"
                    execution.error_message = f"API action returned HTTP {response.status_code}"
                    execution.completed_at = datetime.now(UTC)
                    add_event(db, execution, "Failed", execution.error_message, node_id)
                    db.commit()
                    return {"status": "failed"}
                try:
                    result = response.json()
                except ValueError:
                    result = {"text": response.text[:1000]}
                context.update(result if isinstance(result, dict) else {"response": result})
                add_event(db, execution, "Completed", "API action completed", node_id, context)
                db.commit()
                continue

            if node_type == "agent":
                agent_id = node.get("data", {}).get("agentId")
                agent = db.scalar(
                    select(Agent).where(
                        Agent.id == agent_id,
                        Agent.organization_id == execution.organization_id,
                    )
                )
                if agent is None:
                    execution.status = "Failed"
                    execution.error_type = "agent_not_found"
                    execution.error_message = "Workflow agent is unavailable"
                    execution.completed_at = datetime.now(UTC)
                    add_event(db, execution, "Failed", execution.error_message, node_id)
                    db.commit()
                    return {"status": "failed"}
                if agent.status == "Paused":
                    execution.status = "Waiting"
                    add_event(db, execution, "Waiting", "Assigned agent is paused", node_id)
                    db.commit()
                    return {"status": "waiting"}
                try:
                    routing = route_model(db, organization_id=execution.organization_id, agent=agent)
                    provider = db.scalar(
                        select(ProviderConfig).where(
                            ProviderConfig.organization_id == execution.organization_id,
                            ProviderConfig.provider == routing.provider,
                        )
                    )
                    if provider is None or provider.credential_ciphertext is None:
                        raise ProviderAdapterError("provider_disabled", "The routed provider has no credential")
                    api_key = decrypt_credential(provider.credential_ciphertext)
                    prompt = node.get("data", {}).get("prompt") or "Execute the workflow step."
                    prompt = f"{prompt}\n\nWorkflow context:\n{json.dumps(context, ensure_ascii=False)}"
                    task = AgentTask(
                        organization_id=execution.organization_id,
                        agent_id=agent.id,
                        title=f"Workflow node {node_id}",
                        prompt=prompt,
                        status="Working",
                        provider=routing.provider,
                        model_id=routing.model_id,
                        started_at=datetime.now(UTC),
                    )
                    db.add(task)
                    db.flush()
                    adapter = create_adapter(routing.provider, api_key)
                    adapter.timeout_seconds = min(float(agent.max_execution_seconds), 900.0)
                    completion = adapter.complete(
                        routing.model_id,
                        agent.system_instructions,
                        prompt,
                        min(agent.max_tokens, 32768),
                    )
                    task.status = "Completed"
                    task.result_text = completion.text
                    task.input_tokens = completion.input_tokens
                    task.output_tokens = completion.output_tokens
                    task.estimated_cost_usd = completion.estimated_cost_usd
                    task.completed_at = datetime.now(UTC)
                    context[f"node:{node_id}"] = completion.text
                    agent.status = "Completed"
                    add_event(db, execution, "Completed", "Agent node completed", node_id, {"result": completion.text})
                    db.commit()
                except (ModelRoutingError, ProviderAdapterError, CredentialEncryptionUnavailable) as exc:
                    kind = getattr(exc, "kind", "execution_error")
                    execution.status = "Failed"
                    execution.error_type = kind
                    execution.error_message = str(exc)
                    execution.completed_at = datetime.now(UTC)
                    agent.status = "Failed"
                    add_event(db, execution, "Failed", str(exc), node_id)
                    db.commit()
                    return {"status": "failed", "error": kind}
                continue

            execution.status = "Failed"
            execution.error_type = "unsupported_node"
            execution.error_message = f"Unsupported workflow node type: {node_type}"
            execution.completed_at = datetime.now(UTC)
            add_event(db, execution, "Failed", execution.error_message, node_id)
            db.commit()
            return {"status": "failed"}

        execution.status = "Completed"
        execution.result_json = json.dumps(context)
        execution.completed_at = datetime.now(UTC)
        add_event(db, execution, "Completed", "Workflow execution completed")
        db.commit()
        return {"status": "completed"}
