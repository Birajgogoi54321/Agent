from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.core.database import get_db
from app.model_router import ModelRoutingError, route_model
from app.models import Agent, AgentTask, ProviderConfig
from app.providers_adapters import ProviderAdapterError, create_adapter
from app.schemas import AgentInput, AgentOutput, AgentTaskInput, AgentTaskOutput
from app.security import CredentialEncryptionUnavailable, decrypt_credential

router = APIRouter(prefix="/api/agents", tags=["agents"])


def agent_output(agent: Agent) -> AgentOutput:
    return AgentOutput(
        id=agent.id,
        organization_id=agent.organization_id,
        name=agent.name,
        description=agent.description,
        department=agent.department,
        role=agent.role,
        system_instructions=agent.system_instructions,
        provider=agent.provider,
        model_id=agent.model_id,
        max_execution_seconds=agent.max_execution_seconds,
        max_tokens=agent.max_tokens,
        max_concurrency=agent.max_concurrency,
        max_spend_usd=agent.max_spend_usd,
        template=agent.template,
        allowed_tools=[item for item in agent.allowed_tools.split(",") if item],
        permission_profile=agent.permission_profile,
        memory_enabled=agent.memory_enabled,
        max_depth=agent.max_depth,
        status=agent.status,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
    )


def task_output(task: AgentTask) -> AgentTaskOutput:
    return AgentTaskOutput.model_validate(task)


@router.get("", response_model=list[AgentOutput])
def list_agents(
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[AgentOutput]:
    agents = db.scalars(
        select(Agent)
        .where(Agent.organization_id == user.organization_id)
        .order_by(Agent.created_at.desc())
    ).all()
    return [agent_output(agent) for agent in agents]


@router.post(
    "",
    response_model=AgentOutput,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_same_origin)],
)
def create_agent(
    payload: AgentInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> AgentOutput:
    agent = Agent(
        organization_id=user.organization_id,
        name=payload.name,
        description=payload.description,
        department=payload.department,
        role=payload.role,
        system_instructions=payload.system_instructions,
        provider=payload.provider,
        model_id=payload.model_id,
        max_execution_seconds=payload.max_execution_seconds,
        max_tokens=payload.max_tokens,
        max_concurrency=payload.max_concurrency,
        max_spend_usd=payload.max_spend_usd,
        template=payload.template,
        allowed_tools=",".join(payload.allowed_tools),
        permission_profile=payload.permission_profile,
        memory_enabled=payload.memory_enabled,
        max_depth=payload.max_depth,
        status="Idle",
    )
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent_output(agent)


@router.get("/{agent_id}", response_model=AgentOutput)
def get_agent(
    agent_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> AgentOutput:
    agent = db.scalar(
        select(Agent).where(
            Agent.id == agent_id,
            Agent.organization_id == user.organization_id,
        )
    )
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent_output(agent)


@router.put(
    "/{agent_id}",
    response_model=AgentOutput,
    dependencies=[Depends(require_same_origin)],
)
def update_agent(
    agent_id: int,
    payload: AgentInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> AgentOutput:
    agent = db.scalar(
        select(Agent).where(
            Agent.id == agent_id,
            Agent.organization_id == user.organization_id,
        )
    )
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    for field in payload.model_fields_set:
        value = getattr(payload, field)
        if field == "allowed_tools":
            value = ",".join(value)
        setattr(agent, field, value)
    db.commit()
    db.refresh(agent)
    return agent_output(agent)


@router.delete(
    "/{agent_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_same_origin)],
)
def delete_agent(
    agent_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    agent = db.scalar(
        select(Agent).where(
            Agent.id == agent_id,
            Agent.organization_id == user.organization_id,
        )
    )
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    db.delete(agent)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{agent_id}/pause", response_model=AgentOutput)
def pause_agent(
    agent_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> AgentOutput:
    agent = db.scalar(
        select(Agent).where(Agent.id == agent_id, Agent.organization_id == user.organization_id)
    )
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    agent.status = "Paused"
    db.commit()
    db.refresh(agent)
    return agent_output(agent)


@router.post("/{agent_id}/resume", response_model=AgentOutput)
def resume_agent(
    agent_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> AgentOutput:
    agent = db.scalar(
        select(Agent).where(Agent.id == agent_id, Agent.organization_id == user.organization_id)
    )
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    agent.status = "Idle"
    db.commit()
    db.refresh(agent)
    return agent_output(agent)


@router.post(
    "/{agent_id}/tasks",
    response_model=AgentTaskOutput,
    dependencies=[Depends(require_same_origin)],
)
def execute_agent_task(
    agent_id: int,
    payload: AgentTaskInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> AgentTaskOutput:
    agent = db.scalar(
        select(Agent).where(Agent.id == agent_id, Agent.organization_id == user.organization_id)
    )
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    if agent.status == "Paused":
        raise HTTPException(status_code=409, detail="Agent is paused")

    active_count = len(
        db.scalars(
            select(AgentTask).where(
                AgentTask.agent_id == agent.id,
                AgentTask.status.in_(["Planning", "Thinking", "Working"]),
            )
        ).all()
    )
    if active_count >= agent.max_concurrency:
        raise HTTPException(status_code=429, detail="Agent concurrency limit reached")

    task = AgentTask(
        organization_id=user.organization_id,
        agent_id=agent.id,
        title=payload.title,
        prompt=payload.prompt,
        status="Planning",
    )
    db.add(task)
    agent.status = "Planning"
    db.commit()
    db.refresh(task)

    try:
        routing = route_model(db, organization_id=user.organization_id, agent=agent)
        provider_config = db.scalar(
            select(ProviderConfig).where(
                ProviderConfig.organization_id == user.organization_id,
                ProviderConfig.provider == routing.provider,
            )
        )
        if provider_config is None or provider_config.credential_ciphertext is None:
            raise ProviderAdapterError("provider_disabled", "The routed provider has no credential")
        api_key = decrypt_credential(provider_config.credential_ciphertext)
        task.status = "Working"
        task.provider = routing.provider
        task.model_id = routing.model_id
        task.started_at = datetime.now(UTC)
        agent.status = "Working"
        db.commit()

        adapter = create_adapter(routing.provider, api_key)
        adapter.timeout_seconds = min(float(agent.max_execution_seconds), 900.0)
        completion = adapter.complete(
            routing.model_id,
            agent.system_instructions,
            payload.prompt,
            agent.max_tokens,
        )
        task.result_text = completion.text
        task.input_tokens = completion.input_tokens
        task.output_tokens = completion.output_tokens
        task.estimated_cost_usd = completion.estimated_cost_usd
        task.status = "Completed"
        task.completed_at = datetime.now(UTC)
        agent.status = "Completed"
        db.commit()
        db.refresh(task)
        return task_output(task)
    except ModelRoutingError as exc:
        task.status = "Failed"
        task.error_type = exc.kind
        task.error_message = str(exc)
        task.completed_at = datetime.now(UTC)
        agent.status = "Failed"
        db.commit()
        db.refresh(task)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ProviderAdapterError, CredentialEncryptionUnavailable) as exc:
        kind = getattr(exc, "kind", "credential_error")
        message = str(exc)
        task.status = "Failed"
        task.error_type = kind
        task.error_message = message
        task.completed_at = datetime.now(UTC)
        agent.status = "Failed"
        db.commit()
        db.refresh(task)
        status_code = 502
        if kind == "invalid_key":
            status_code = 401
        elif kind == "rate_limited":
            status_code = 429
        raise HTTPException(status_code=status_code, detail=message) from exc


@router.get("/{agent_id}/tasks", response_model=list[AgentTaskOutput])
def list_agent_tasks(
    agent_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[AgentTaskOutput]:
    agent = db.scalar(
        select(Agent).where(Agent.id == agent_id, Agent.organization_id == user.organization_id)
    )
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    tasks = db.scalars(
        select(AgentTask)
        .where(AgentTask.agent_id == agent.id)
        .order_by(AgentTask.created_at.desc())
        .limit(100)
    ).all()
    return [task_output(task) for task in tasks]
