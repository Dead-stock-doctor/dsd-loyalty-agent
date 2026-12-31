<!-- repo-header -->
# dsd-loyalty-agent

Part of Dead Stock Doctor: the whole system, its docs and how to run it are in [dead-stock-doctor/dsd-platform](https://github.com/dead-stock-doctor/dsd-platform).

**In short:**

- LLM agent that proposes targeted loyalty offers for at-risk batches (`stretch` profile).
- Picks the offer and the wording; code sets the price limits.
- Cites matching lessons from memory.
- Falls back to rules without a model.
- Owner: team-ai.

- **Owner:** Person C, team `@dead-stock-doctor/team-ai`
- **Port:** 8203
- **Image:** `ghcr.io/dead-stock-doctor/dsd-loyalty-agent:<git sha>` (and `:main`)

## Endpoints

- `POST /a2a/tasks`
- `GET /health`

## Run

```sh
docker build -t dsd-loyalty-agent . && docker run --env-file .env -p 8203:8203 dsd-loyalty-agent
# or the whole system: see dsd-platform (make clone-all && make up)
```

## Test

```sh
uv sync
uv run ruff check .
uv run pytest -q
```

<!-- /repo-header -->

# loyalty_agent

Loyalty Sniper (stretch, LLM). The model picks one loyalty-app shopper segment and a personal discount for the
at-risk batch; code snaps the discount to `limits.step`, caps it at `limits.max_cut`, keeps the price at or above
`limits.floor_price`, and drops the offer unless it beats the shelf price.

- **Owner:** C
- **Port:** 8203 (compose profile `stretch`)
- **Answer:** `Proposal` with `agent="loyalty"`, `action="offer"`, `price`, `discount`, `items=[batch sku]`,
  `expected_recovery = price × min(units, segment size × response rate)`, `rationale = "[segment] message - why"`.
- **Fallback** (no Azure, timeout, bad output): the segment with most expected redemptions, 25% off, confidence 0.3.
- **Segments** are fixed in `app/segments.py` until the simulator has loyalty members.

## Endpoints

- `GET /health`
- `POST /a2a/tasks` — `AgentTask` → `Proposal`, or 204 when no offer is worth making

## Run

```bash
uv sync --all-packages            # from the repo root
cd services/loyalty_agent
uv run pytest
uv run uvicorn app.main:app --reload --port 8203
```
