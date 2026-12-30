import json
import re
from datetime import UTC, datetime
from typing import Literal

from celery.exceptions import CeleryError
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.celery_app import celery_app
from app.core.database import get_db
from app.models import (
    Agent,
    Workflow,
    WorkflowExecution,
    WorkflowExecutionEvent,
    WorkflowVersion,
)
from app.schemas import (
    WorkflowExecutionInput,
    WorkflowExecutionOutput,
    WorkflowExecutionEventOutput,
    WorkflowInput,
    WorkflowOutput,
    WorkflowVersionOutput,
)

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


def workflow_output(record: Workflow) -> WorkflowOutput:
    return WorkflowOutput.model_validate(record)


def json_object(value: str | None) -> dict:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def execution_output(record: WorkflowExecution) -> WorkflowExecutionOutput:
    return WorkflowExecutionOutput(
        id=record.id,
        organization_id=record.organization_id,
        workflow_id=record.workflow_id,
        workflow_version_id=record.workflow_version_id,
        trigger_payload=json_object(record.trigger_payload),
        status=record.status,
        celery_task_id=record.celery_task_id,
        result_json=json_object(record.result_json),
        error_type=record.error_type,
        error_message=record.error_message,
        started_at=record.started_at,
        completed_at=record.completed_at,
        created_at=record.created_at,
    )


def validate_graph(
    db: Session,
    organization_id: int,
    nodes: list,
    edges: list,
) -> dict:
    if not nodes:
        raise HTTPException(status_code=422, detail="Workflow must contain at least one node")
    ids = [node.id for node in nodes]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="Workflow node IDs must be unique")
    node_by_id = {node.id: node for node in nodes}
    triggers = [node for node in nodes if node.type == "trigger"]
    if len(triggers) != 1:
        raise HTTPException(status_code=422, detail="Workflow must contain exactly one trigger node")

    for edge in edges:
        if edge.source not in node_by_id or edge.target not in node_by_id:
            raise HTTPException(status_code=422, detail="Workflow edge references an unknown node")
        if edge.source == edge.target:
            raise HTTPException(status_code=422, detail="Workflow edges cannot create self-loops")

    adjacency = {node_id: [] for node_id in ids}
    indegree = {node_id: 0 for node_id in ids}
    for edge in edges:
        adjacency[edge.source].append(edge.target)
        indegree[edge.target] += 1

    ready = [node_id for node_id, count in indegree.items() if count == 0]
    visited = 0
    while ready:
        node_id = ready.pop()
        visited += 1
        for target in adjacency[node_id]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    if visited != len(ids):
        raise HTTPException(status_code=422, detail="Workflow contains a dependency cycle")

    if not adjacency[triggers[0].id]:
        raise HTTPException(status_code=422, detail="Trigger must connect to at least one workflow node")

    for node in nodes:
        if node.type == "agent":
            agent_id = node.data.get("agentId")
            if not isinstance(agent_id, int):
                raise HTTPException(status_code=422, detail=f"Agent node '{node.id}' requires an agentId")
            agent = db.scalar(
                select(Agent).where(
                    Agent.id == agent_id,
                    Agent.organization_id == organization_id,
                )
            )
            if agent is None:
                raise HTTPException(status_code=422, detail=f"Agent node '{node.id}' references an unknown agent")
            if agent.status == "Paused":
                raise HTTPException(status_code=422, detail=f"Agent '{agent.name}' is paused")
        if node.type == "delay":
            seconds = node.data.get("seconds")
            if not isinstance(seconds, int) or not 1 <= seconds <= 3600:
                raise HTTPException(status_code=422, detail=f"Delay node '{node.id}' requires 1-3600 seconds")
        if node.type == "api":
            url = node.data.get("url")
            method = str(node.data.get("method", "POST")).upper()
            if not isinstance(url, str) or not url.startswith(("https://", "http://")):
                raise HTTPException(status_code=422, detail=f"API node '{node.id}' requires a valid http(s) URL")
            if method not in {"GET", "POST"}:
                raise HTTPException(status_code=422, detail=f"API node '{node.id}' supports only GET or POST")

    trigger = triggers[0]
    reachable = {trigger.id}
    frontier = [trigger.id]
    while frontier:
        node_id = frontier.pop()
        for target in adjacency[node_id]:
            if target not in reachable:
                reachable.add(target)
                frontier.append(target)
    if len(reachable) != len(ids):
        raise HTTPException(status_code=422, detail="Workflow contains unreachable nodes")
    return {"validated": True}


@router.get("", response_model=list[WorkflowOutput])
def list_workflows(
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[WorkflowOutput]:
    rows = db.scalars(
        select(Workflow)
        .where(Workflow.organization_id == user.organization_id)
        .order_by(Workflow.updated_at.desc())
    ).all()
    return [workflow_output(row) for row in rows]


@router.post(
    "",
    response_model=WorkflowOutput,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_same_origin)],
)
def create_workflow(
    payload: WorkflowInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> WorkflowOutput:
    slug = payload.slug or re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-")
    if not slug:
        raise HTTPException(status_code=422, detail="Workflow name must produce a valid slug")
    validate_graph(db, user.organization_id, payload.nodes, payload.edges)
    workflow = Workflow(
        organization_id=user.organization_id,
        name=payload.name,
        slug=slug,
        description=payload.description,
        enabled=payload.enabled,
        current_version=1,
    )
    db.add(workflow)
    db.flush()
    graph = {"nodes": [node.model_dump(by_alias=True) for node in payload.nodes],
             "edges": [edge.model_dump(by_alias=True) for edge in payload.edges]}
    db.add(
        WorkflowVersion(
            organization_id=user.organization_id,
            workflow_id=workflow.id,
            version=1,
            graph_json=json.dumps(graph),
        )
    )
    db.commit()
    db.refresh(workflow)
    return workflow_output(workflow)


@router.put(
    "/{workflow_id}",
    response_model=WorkflowOutput,
    dependencies=[Depends(require_same_origin)],
)
def update_workflow(
    workflow_id: int,
    payload: WorkflowInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> WorkflowOutput:
    workflow = db.scalar(
        select(Workflow).where(
            Workflow.id == workflow_id,
            Workflow.organization_id == user.organization_id,
        )
    )
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    validate_graph(db, user.organization_id, payload.nodes, payload.edges)
    slug = payload.slug or workflow.slug
    existing = db.scalar(
        select(Workflow.id).where(
            Workflow.organization_id == user.organization_id,
            Workflow.slug == slug,
            Workflow.id != workflow.id,
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="A workflow with this slug already exists")

    workflow.name = payload.name
    workflow.slug = slug
    workflow.description = payload.description
    workflow.enabled = payload.enabled
    workflow.current_version += 1
    graph = {"nodes": [node.model_dump(by_alias=True) for node in payload.nodes],
             "edges": [edge.model_dump(by_alias=True) for edge in payload.edges]}
    db.add(
        WorkflowVersion(
            organization_id=user.organization_id,
            workflow_id=workflow.id,
            version=workflow.current_version,
            graph_json=json.dumps(graph),
        )
    )
    db.commit()
    db.refresh(workflow)
    return workflow_output(workflow)


@router.get("/{workflow_id}/versions", response_model=list[WorkflowVersionOutput])
def list_versions(
    workflow_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[WorkflowVersionOutput]:
    versions = db.scalars(
        select(WorkflowVersion)
        .where(
            WorkflowVersion.workflow_id == workflow_id,
            WorkflowVersion.organization_id == user.organization_id,
        )
        .order_by(WorkflowVersion.version.desc())
    ).all()
    return [
        WorkflowVersionOutput(
            id=row.id,
            workflow_id=row.workflow_id,
            organization_id=row.organization_id,
            version=row.version,
            graph_json=json_object(row.graph_json),
            created_at=row.created_at,
        )
        for row in versions
    ]


@router.delete(
    "/{workflow_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_same_origin)],
)
def delete_workflow(
    workflow_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    workflow = db.scalar(
        select(Workflow).where(
            Workflow.id == workflow_id,
            Workflow.organization_id == user.organization_id,
        )
    )
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    db.delete(workflow)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{workflow_id}/executions",
    response_model=WorkflowExecutionOutput,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_same_origin)],
)
def execute_workflow(
    workflow_id: int,
    payload: WorkflowExecutionInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> WorkflowExecutionOutput:
    workflow = db.scalar(
        select(Workflow).where(
            Workflow.id == workflow_id,
            Workflow.organization_id == user.organization_id,
        )
    )
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if not workflow.enabled:
        raise HTTPException(status_code=409, detail="Workflow is disabled")
    version = db.scalar(
        select(WorkflowVersion).where(
            WorkflowVersion.workflow_id == workflow.id,
            WorkflowVersion.version == workflow.current_version,
            WorkflowVersion.organization_id == user.organization_id,
        )
    )
    if version is None:
        raise HTTPException(status_code=409, detail="Workflow has no executable version")

    execution = WorkflowExecution(
        organization_id=user.organization_id,
        workflow_id=workflow.id,
        workflow_version_id=version.id,
        trigger_payload=json.dumps(payload.payload),
        status="Queued",
    )
    db.add(execution)
    db.flush()
    db.add(
        WorkflowExecutionEvent(
            organization_id=user.organization_id,
            execution_id=execution.id,
            node_id=None,
            status="Queued",
            message="Workflow execution queued",
            payload_json=json.dumps({"workflowVersion": version.version}),
        )
    )
    db.commit()

    try:
        task = celery_app.send_task(
            "app.workflow_tasks.execute_workflow",
            args=[execution.id],
            task_id=f"workflow-{execution.id}",
        )
        execution.celery_task_id = task.id
        db.commit()
        db.refresh(execution)
    except CeleryError as exc:
        execution.status = "Failed"
        execution.error_type = "broker_unavailable"
        execution.error_message = "Durable workflow queue is unavailable"
        execution.completed_at = datetime.now(UTC)
        db.add(
            WorkflowExecutionEvent(
                organization_id=user.organization_id,
                execution_id=execution.id,
                node_id=None,
                status="Failed",
                message="Workflow execution could not be queued",
            )
        )
        db.commit()
        db.refresh(execution)
        raise HTTPException(status_code=503, detail="Durable workflow queue is unavailable") from exc
    return execution_output(execution)


@router.get("/{workflow_id}/executions", response_model=list[WorkflowExecutionOutput])
def list_executions(
    workflow_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[WorkflowExecutionOutput]:
    rows = db.scalars(
        select(WorkflowExecution)
        .where(
            WorkflowExecution.workflow_id == workflow_id,
            WorkflowExecution.organization_id == user.organization_id,
        )
        .order_by(WorkflowExecution.created_at.desc())
        .limit(100)
    ).all()
    return [execution_output(row) for row in rows]


@router.get("/executions/{execution_id}", response_model=WorkflowExecutionOutput)
def get_execution(
    execution_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> WorkflowExecutionOutput:
    row = db.scalar(
        select(WorkflowExecution).where(
            WorkflowExecution.id == execution_id,
            WorkflowExecution.organization_id == user.organization_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow execution not found")
    return execution_output(row)


@router.get("/executions/{execution_id}/events", response_model=list[WorkflowExecutionEventOutput])
def list_execution_events(
    execution_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[WorkflowExecutionEventOutput]:
    row = db.scalar(
        select(WorkflowExecution).where(
            WorkflowExecution.id == execution_id,
            WorkflowExecution.organization_id == user.organization_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow execution not found")
    events = db.scalars(
        select(WorkflowExecutionEvent)
        .where(
            WorkflowExecutionEvent.execution_id == execution_id,
            WorkflowExecutionEvent.organization_id == user.organization_id,
        )
        .order_by(WorkflowExecutionEvent.created_at)
    ).all()
    return [
        WorkflowExecutionEventOutput(
            id=event.id,
            organization_id=event.organization_id,
            execution_id=event.execution_id,
            node_id=event.node_id,
            status=event.status,
            message=event.message,
            payload_json=json_object(event.payload_json),
            created_at=event.created_at,
        )
        for event in events
    ]


@router.post(
    "/executions/{execution_id}/resume",
    response_model=WorkflowExecutionOutput,
    dependencies=[Depends(require_same_origin)],
)
def resume_execution(
    execution_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> WorkflowExecutionOutput:
    row = db.scalar(
        select(WorkflowExecution).where(
            WorkflowExecution.id == execution_id,
            WorkflowExecution.organization_id == user.organization_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow execution not found")
    if row.status != "Waiting":
        raise HTTPException(status_code=409, detail="Only waiting executions can be resumed")
    row.status = "Queued"
    waiting = db.scalars(
        select(WorkflowExecutionEvent).where(
            WorkflowExecutionEvent.execution_id == row.id,
            WorkflowExecutionEvent.status == "Waiting",
        )
    ).all()
    for event in waiting:
        db.add(
            WorkflowExecutionEvent(
                organization_id=row.organization_id,
                execution_id=row.id,
                node_id=event.node_id,
                status="Queued",
                message="Approval granted",
                payload_json=json.dumps({"approved": True}),
            )
        )
    db.add(
        WorkflowExecutionEvent(
            organization_id=user.organization_id,
            execution_id=row.id,
            node_id=None,
            status="Queued",
            message="Waiting workflow execution approved for resume",
        )
    )
    db.commit()
    try:
        task = celery_app.send_task(
            "app.workflow_tasks.execute_workflow",
            args=[row.id],
            task_id=f"workflow-{row.id}-resume",
        )
        row.celery_task_id = task.id
        db.commit()
        db.refresh(row)
    except CeleryError as exc:
        raise HTTPException(status_code=503, detail="Durable workflow queue is unavailable") from exc
    return execution_output(row)
