from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.core.database import get_db
from app.models import Agent, AgentMemory
from app.schemas import MemoryInput, MemoryOutput

router = APIRouter(prefix="/api/memory", tags=["memory"])


def memory_output(record: AgentMemory) -> MemoryOutput:
    return MemoryOutput.model_validate(record)


@router.get("", response_model=list[MemoryOutput])
def list_memory(
    category: str | None = None,
    scope_id: str | None = None,
    query: str | None = None,
    agent_id: int | None = None,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> list[MemoryOutput]:
    statement = select(AgentMemory).where(
        AgentMemory.organization_id == user.organization_id,
        (AgentMemory.expires_at.is_(None)) | (AgentMemory.expires_at > datetime.now(UTC)),
    )
    if category:
        statement = statement.where(AgentMemory.category == category)
    if scope_id:
        statement = statement.where(AgentMemory.scope_id == scope_id)
    if agent_id:
        statement = statement.where(AgentMemory.agent_id == agent_id)
    if query:
        pattern = f"%{query.lower()}%"
        statement = statement.where(
            AgentMemory.title.ilike(pattern) | AgentMemory.content.ilike(pattern)
        )
    rows = db.scalars(statement.order_by(AgentMemory.updated_at.desc()).limit(200)).all()
    return [memory_output(row) for row in rows]


@router.post(
    "",
    response_model=MemoryOutput,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_same_origin)],
)
def create_memory(
    payload: MemoryInput,
    agent_id: int | None = None,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> MemoryOutput:
    if agent_id is not None:
        agent = db.scalar(
            select(Agent).where(
                Agent.id == agent_id,
                Agent.organization_id == user.organization_id,
            )
        )
        if agent is None:
            raise HTTPException(status_code=404, detail="Agent not found")
    record = AgentMemory(
        organization_id=user.organization_id,
        agent_id=agent_id,
        category=payload.category,
        scope_id=payload.scope_id,
        title=payload.title,
        content=payload.content,
        source=payload.source,
        confidence=payload.confidence,
        expires_at=payload.expires_at,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return memory_output(record)


@router.put(
    "/{memory_id}",
    response_model=MemoryOutput,
    dependencies=[Depends(require_same_origin)],
)
def update_memory(
    memory_id: int,
    payload: MemoryInput,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> MemoryOutput:
    record = db.scalar(
        select(AgentMemory).where(
            AgentMemory.id == memory_id,
            AgentMemory.organization_id == user.organization_id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    for field in payload.model_fields_set:
        setattr(record, field, getattr(payload, field))
    db.commit()
    db.refresh(record)
    return memory_output(record)


@router.delete(
    "/{memory_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_same_origin)],
)
def delete_memory(
    memory_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    record = db.scalar(
        select(AgentMemory).where(
            AgentMemory.id == memory_id,
            AgentMemory.organization_id == user.organization_id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    db.delete(record)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
