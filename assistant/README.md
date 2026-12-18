# StudioHub assistant

Chat over StudioHub's own API with a model that runs in the studio (CR-102; the plan and its decisions are in
`docs/assistant/PLAN.md`). It finds records, lists and counts them, and adds up hours, retakes, completed tasks and submitted versions over a period (phase 3), as the signed-in person. It sets a task's status, assigns a task, logs time and adds a note (phase 4), each only after the person presses Confirm on a card, through StudioHub's own route as that person. It answers "how do I" questions with a page of its user guide (phase 5), in the page's own words.
The model only chooses what to look up. Code reads StudioHub and writes the answer.

```bash
uv sync
uv run pytest                    # no model and no network: a test that tries to use one fails
uv run ruff check . && uv run ruff format --check .
proof/run.sh                     # builds the image and shows what its container can and cannot reach (Docker)
uv run python -m evals.run --model qwen3.8:27b --machine "name, GPU" --out evals/results   # needs a model server
uv run python -m evals.followups --model qwen3.8:27b --cpu    # follow-up questions; --cpu leaves the graphics card alone
uv run python -m load.run        # many people at once, and things going wrong; no model needed, about four minutes
uv run uvicorn studiohub_assistant.app:create_app --factory --port 8010
```

Against the real StudioHub code, on the throwaway test database (from `backend/`; never the development database):

```bash
uv run --with "httpx>=0.28" --with "starlette>=1.0" pytest -c pyproject.toml --rootdir . \
    -p no:cacheprovider --no-cov -q ../assistant/live/test_live.py
```

With `ASSISTANT_CAPTURE=<file>` it also records `docs/sync/samples/assistant/_chat_flow.json`; with `ASSISTANT_SERVE=<file>`
and `-k test_serve` it keeps that StudioHub running, its address in the file, until the file is deleted.

To see the panel, run the service and `pnpm dev` (it passes `/assistant/` on to `ASSISTANT_URL`, by default port 8010). The
person needs the role AI Assistant (Access → People, CR-103), and `ASSISTANT_PEOPLE` their address or `everyone`:
empty, it is open to nobody.

| Where | What |
|---|---|
| `studiohub_assistant/tools.py` | the fixed list of actions the model may choose, and their checks |
| `studiohub_assistant/checks.py` | a value the person did not write becomes a question, never a guess |
| `studiohub_assistant/choose.py` | from a message to one checked action |
| `studiohub_assistant/studiohub.py` | StudioHub's API with the person's token; who may use the assistant |
| `studiohub_assistant/reads.py` | from an action to the answer: lookups, lists, counts, figures StudioHub adds up (`analytics/query/`), periods |
| `studiohub_assistant/store.py` | the conversations, each person's own, deleted after 30 days |
| `studiohub_assistant/app.py` | the routes under `/assistant/v1` |
| `studiohub_assistant/guide.py`, `guide/` | the user guide, and the question to the model that picks a page. `tests/test_guide.py` checks every name in bold against the web application: correct the guide when a screen changes |
| `studiohub_assistant/changes.py` | carrying out a confirmed change: once, and only if the record still says what the card said |
| `studiohub_assistant/model.py` | the model server's client: queue, time limits, stopping |
| `evals/questions.py` | 200 invented questions; every second one is held back when tuning the instructions |
| `evals/answers.py` | writing an answer: every figure must stand in the data |
| `live/` | eight people against the real StudioHub: each gets what StudioHub shows them |
| `load/` | the service as a real process with many people asking, and with the model, StudioHub or itself killed. Run it after a change to `model.py` or `app.py`, and after an upgrade of uvicorn or Starlette |
| `proof/` | the two closed networks, tested from inside the container |

Settings are in `.env.example`.
