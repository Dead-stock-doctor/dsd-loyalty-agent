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
