# StudioHub assistant

Chat over StudioHub's own API with a model that runs in the studio (CR-102; the plan and its decisions are in
`docs/assistant/PLAN.md`). **Phase 1:** it can choose an action for a question and has a health check. It does not
call StudioHub yet, and no screen uses it.

```bash
uv sync
uv run pytest                    # no model and no network: a test that tries to use one fails
uv run ruff check . && uv run ruff format --check .
proof/run.sh                     # builds the image and shows what its container can and cannot reach (Docker)
uv run python -m evals.run --model qwen3.8:27b --machine "name, GPU" --out evals/results   # needs a model server
uv run uvicorn studiohub_assistant.app:create_app --factory --port 8010
```

| Where | What |
|---|---|
| `studiohub_assistant/tools.py` | the fixed list of actions the model may choose, and their checks |
| `studiohub_assistant/checks.py` | a value the person did not write becomes a question, never a guess |
| `studiohub_assistant/choose.py` | from a message to one checked action |
| `studiohub_assistant/model.py` | the model server's client: queue, time limits, stopping |
| `evals/questions.py` | 200 invented questions; every second one is held back when tuning the instructions |
| `evals/answers.py` | writing an answer: every figure must stand in the data |
| `proof/` | the two closed networks, tested from inside the container |

Settings are in `.env.example`.
