# Agent System

## Status

Phase 3 includes persisted agent CRUD, exact provider/model selection, bounded execution limits, concurrency checks, direct provider calls, status updates, and task history.

Phase 4 adds reusable templates, permission profiles, structured memory, tenant-isolated agent delegation steps, bounded orchestrator runs, dependency records, retries, and execution reports. The orchestrator is synchronous and sequential. No recursive spawning, uncontrolled agent creation, durable queue, or 3D office loop is implemented.

Phase 5 adds a validated DAG workflow graph, immutable versions, and Celery-backed execution. Trigger, agent, condition, approval, delay, and restricted API nodes persist execution events. The worker is a real Redis/Celery process; API queue submission reports broker failures instead of simulating success.

Phase 7 adds source-grounded content generation as a Celery job assigned to an existing tenant agent. It uses that agent's exact validated model, persists an `AgentTask`, article, and revisions, and reports provider/task errors as failures. Generated claims are unverified suggestions; human review and a passing deterministic quality check are required before editorial approval. Content approval does not publish.

## Planned runtime boundaries

Agent definitions and permissions will be persisted separately from execution records. A central orchestrator will use bounded depth, concurrency, time, and spend budgets; execution IDs and durable events will provide traceability. Tool capabilities must be explicit and least-privileged. Arbitrary host filesystem or shell access is out of scope. Agent status and UI animation must be driven by recorded execution events, never a synthetic activity loop.

