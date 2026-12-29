"""loyalty_agent (C, :8203): Loyalty Sniper (stretch, LLM)."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response

from dsd_common.metrics import instrument
from dsd_contracts import AgentTask, Proposal

from . import segments
from .agent import propose, warm_up
from .logging_setup import setup_logging
from .settings import settings

SERVICE = "loyalty_agent"
log = setup_logging(SERVICE, settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI):
    warm_up()
    await segments.refresh()
    yield

app = FastAPI(title=SERVICE, description="Loyalty Sniper (stretch, LLM)", lifespan=lifespan)
instrument(app)


@app.get("/health")
async def health() -> dict:
    return {"service": SERVICE, "status": "ok"}


@app.post("/a2a/tasks", response_model=Proposal, responses={204: {"description": "No offer worth making"}})
async def a2a_task(task: AgentTask):
    p = await propose(task)
    if p is None:
        return Response(status_code=204)
    log.info(f"offer {p.rationale[:60]} price={p.price}", extra={"run_id": task.run_id})
    return p
