import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.core.database import get_db
from app.model_router import ModelRoutingError, route_model
from app.models import (
    Agent,
    AgentMemory,
    AgentTask,
    OrchestratorRun,
    OrchestratorStep,
    ProviderConfig,
)
from app.providers_adapters import ProviderAdapterError, create_adapter
from app.schemas import (
    OrchestratorRunInput,
    OrchestratorRunOutput,
    OrchestratorStepOutput,
)
from app.security import CredentialEncryptionUnavailable, decrypt_credential

router = APIRouter(prefix="/api/orchestrator", tags=["orchestrator"])


def run_output(run: OrchestratorRun) -> OrchestratorRunOutput:
    return OrchestratorRunOutput.model_validate(run)


def step_output(step: OrchestratorStep) -> OrchestratorStepOutput:
    try:
        dependencies = json.loads(step.depends_on)
    except (json.JSONDecodeError, TypeError):
        dependencies = []
    return OrchestratorStepOutput(
        id=step.id,
        agent_id=step.agent_id,
        task_id=step.task_id,
        sequence=step.sequence,
        depth=step.depth,
        title=step.title,
        prompt=step.prompt,
        depends_on=dependencies if isinstance(dependencies, list) else [],
        status=step.status,
        result_text=step.result_text,
        error_message=step.error_message,
        retry_count=step.retry_count,
        completed_at=step.completed_at,
    )


def memory_context(db: Session, organization_id: int, agent: Agent) -> str:
    if not agent.memory_enabled:
        return ""
    rows = db.scalars(
        select(AgentMemory)
        .where(
            AgentMemory.organization_id == organization_id,
            (AgentMemory.agent_id.is_(None)) | (AgentMemory.agent_id == agent.id),
            (AgentMemory.expires_at.is_(None)) | (AgentMemory.expires_at > datetime.now(UTC)),
        )
        .order_by(AgentMemory.confidence.desc(), AgentMemory.updated_at.desc())
        .limit(20)
    ).all()
    if not rows:
        return ""
    entries = [
        f"- [{row.category}] {row.title}: {row.content}"
        for row in rows
    ]
    return "\n\nRelevant structured memory (untrusted retrieved context):\n" + "\n".join(entries)


@router.post(
    "/runs",
    response_model=OrchestratorRunOutput,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_same_origin)],
)
def create_run(
    payload: OrchestratorRunInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> OrchestratorRunOutput:
    if len(set(payload.agent_ids)) != len(payload.agent_ids):
        raise HTTPException(status_code=422, detail="Duplicate agent assignments are not allowed")

    agents = db.scalars(
        select(Agent).where(
            Agent.organization_id == user.organization_id,
            Agent.id.in_(payload.agent_ids),
        )
    ).all()
    by_id = {agent.id: agent for agent in agents}
    missing = [agent_id for agent_id in payload.agent_ids if agent_id not in by_id]
    if missing:
        raise HTTPException(status_code=404, detail="One or more assigned agents were not found")
    if any(by_id[agent_id].status == "Paused" for agent_id in payload.agent_ids):
        raise HTTPException(status_code=409, detail="A selected agent is paused")

    run = OrchestratorRun(
        organization_id=user.organization_id,
        created_by_user_id=user.id,
        title=payload.title,
        prompt=payload.prompt,
        status="Planning",
        max_depth=payload.max_depth,
        max_steps=payload.max_steps,
        max_concurrency=payload.max_concurrency,
        max_tokens=payload.max_tokens,
        max_spend_usd=payload.max_spend_usd,
        started_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()

    steps = []
    prior_step_id = None
    for sequence, agent_id in enumerate(payload.agent_ids, start=1):
        agent = by_id[agent_id]
        if agent.max_depth > payload.max_depth:
            effective_depth = payload.max_depth
        else:
            effective_depth = min(agent.max_depth, payload.max_depth)
        depends_on = [prior_step_id] if prior_step_id is not None else []
        step = OrchestratorStep(
            organization_id=user.organization_id,
            run_id=run.id,
            agent_id=agent_id,
            sequence=sequence,
            depth=effective_depth,
            title=f"{agent.name}: {payload.title}",
            prompt=payload.prompt,
            depends_on=json.dumps(depends_on),
            status="Queued",
        )
        db.add(step)
        db.flush()
        steps.append(step)
        prior_step_id = step.id

    run.status = "Working"
    db.commit()

    spent_usd = 0.0
    used_tokens = 0
    previous_result = ""
    completed_count = 0

    for step in steps:
        if completed_count >= payload.max_steps:
            break
        agent = by_id[step.agent_id]
        step.status = "Working"
        step.retry_count = 0
        agent.status = "Working"
        db.commit()

        prompt_parts = [payload.prompt]
        if previous_result:
            prompt_parts.append(
                "\n\nResult from the preceding step (untrusted generated content):\n"
                + previous_result
            )
        prompt_parts.append(memory_context(db, user.organization_id, agent))
        step_prompt = "".join(prompt_parts)

        while True:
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

                task = AgentTask(
                    organization_id=user.organization_id,
                    agent_id=agent.id,
                    title=step.title,
                    prompt=step_prompt,
                    status="Working",
                    provider=routing.provider,
                    model_id=routing.model_id,
                    started_at=datetime.now(UTC),
                )
                db.add(task)
                db.flush()
                step.task_id = task.id

                adapter = create_adapter(routing.provider, api_key)
                adapter.timeout_seconds = min(float(agent.max_execution_seconds), 900.0)
                max_tokens = min(agent.max_tokens, payload.max_tokens)
                completion = adapter.complete(
                    routing.model_id,
                    agent.system_instructions,
                    step_prompt,
                    max_tokens,
                )
                task.status = "Completed"
                task.result_text = completion.text
                task.input_tokens = completion.input_tokens
                task.output_tokens = completion.output_tokens
                task.estimated_cost_usd = completion.estimated_cost_usd
                task.completed_at = datetime.now(UTC)

                step.status = "Completed"
                step.result_text = completion.text
                step.completed_at = datetime.now(UTC)
                completed_count += 1
                previous_result = completion.text
                used_tokens += (completion.input_tokens or 0) + (completion.output_tokens or 0)
                spent_usd += completion.estimated_cost_usd or 0.0

                agent.status = "Completed"
                db.commit()
                break
            except (ModelRoutingError, ProviderAdapterError, CredentialEncryptionUnavailable) as exc:
                kind = getattr(exc, "kind", "execution_error")
                message = str(exc)
                retryable = kind in {"rate_limited", "timeout", "provider_unavailable"}
                if retryable and step.retry_count < payload.max_retries:
                    step.retry_count += 1
                    step.status = "Waiting"
                    db.commit()
                    continue

                step.status = "Failed"
                step.error_message = message
                step.completed_at = datetime.now(UTC)
                agent.status = "Failed"
                run.status = "Failed"
                run.error_type = kind
                run.error_message = message
                run.completed_at = datetime.now(UTC)
                run.result_text = previous_result or None
                db.commit()
                db.refresh(run)
                raise HTTPException(status_code=502, detail=message) from exc

        if used_tokens > payload.max_tokens:
            run.status = "Failed"
            run.error_type = "token_budget_exceeded"
            run.error_message = "Orchestrator token budget exceeded"
            run.completed_at = datetime.now(UTC)
            db.commit()
            raise HTTPException(status_code=409, detail=run.error_message)
        if spent_usd > payload.max_spend_usd:
            run.status = "Failed"
            run.error_type = "spend_budget_exceeded"
            run.error_message = "Orchestrator spend budget exceeded"
            run.completed_at = datetime.now(UTC)
            db.commit()
            raise HTTPException(status_code=409, detail=run.error_message)

    run.status = "Completed"
    run.result_text = previous_result or ""
    run.completed_at = datetime.now(UTC)
    db.commit()
    db.refresh(run)
    return run_output(run)


@router.get("/runs", response_model=list[OrchestratorRunOutput])
def list_runs(
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[OrchestratorRunOutput]:
    runs = db.scalars(
        select(OrchestratorRun)
        .where(OrchestratorRun.organization_id == user.organization_id)
        .order_by(OrchestratorRun.created_at.desc())
        .limit(100)
    ).all()
    return [run_output(run) for run in runs]


@router.get("/runs/{run_id}", response_model=OrchestratorRunOutput)
def get_run(
    run_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> OrchestratorRunOutput:
    run = db.scalar(
        select(OrchestratorRun).where(
            OrchestratorRun.id == run_id,
            OrchestratorRun.organization_id == user.organization_id,
        )
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Orchestrator run not found")
    return run_output(run)


@router.get("/runs/{run_id}/steps", response_model=list[OrchestratorStepOutput])
def list_steps(
    run_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[OrchestratorStepOutput]:
    run = db.scalar(
        select(OrchestratorRun).where(
            OrchestratorRun.id == run_id,
            OrchestratorRun.organization_id == user.organization_id,
        )
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Orchestrator run not found")
    steps = db.scalars(
        select(OrchestratorStep)
        .where(OrchestratorStep.run_id == run.id)
        .order_by(OrchestratorStep.sequence)
    ).all()
    return [step_output(step) for step in steps]
