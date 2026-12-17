# Installing the assistant on the production server

Written 2026-12-17 and **carried out the same day** on the production server, with v4.56.0 ([what happened](#carried-out-on-2026-12-17)). The release itself installs nothing: without `COMPOSE_PROFILES=assistant` in the server's env file its two containers are neither built nor started, `/assistant/` answers 502, and the web application shows no assistant. These steps switch it on.

**Time:** about an hour, most of it copying and loading the model. **StudioHub keeps running** throughout, if step 2 needs no restart of Docker and step 5 is done as written. **The next deploy then restarts PostgreSQL and Redis too**, which a deploy normally leaves running (step 5 says why).

## Decide first

| Question | Choices |
|---|---|
| **What happens to the server's present Ollama?** Any model it loads takes the card from the assistant | **A (recommended):** stop it and keep its files. Ask the studio first who uses it. **B:** leave it. The assistant is then slow whenever somebody uses it |
| **Who gets it first?** A person needs the **AI Assistant** check on Access → People (CR-103), and `ASSISTANT_PEOPLE` in the env file must let them in. One question is answered at a time, and up to 8 wait | **Decided 2026-12-17: everyone**, all internal staff at once: `ASSISTANT_PEOPLE=everyone`, and everybody ticked in step 6. Vendors and clients stay out |

## Before

- The release with these files is live (`auto-deploy.sh status`), and no deploy is running.
- About 25 GB free where Docker keeps its data (`df -h /var/lib/docker`): 17 GB for the model, the rest for the model server's image.
- `localhost` is in `DJANGO_ALLOWED_HOSTS` in the env file. Django's own health check needs it, so it should be.
- An account with `sudo` for steps 2 and 4, and one in the `docker` group for the others.

Everything runs from the checkout:

```bash
cd /srv/local/code/studiohub
dc() { docker compose -f infrastructure/compose/compose.yml -f infrastructure/compose/compose.prod.yml --env-file infrastructure/compose/.env "$@"; }
ollama_image=$(sed -n 's/^ *image: \(ollama\/ollama.*\)$/\1/p' infrastructure/compose/compose.prod.yml)
```

## Steps

**1. Pause deploys**, so that none starts in between.

```bash
~/.local/state/studiohub-deploy/bin/auto-deploy.sh pause "installing the assistant"
```

**2. NVIDIA's container toolkit**, so that Docker can hand the card to a container.

```bash
curl -fsSL https://nvidia.github.io/libnvidia-container/stable/rpm/nvidia-container-toolkit.repo | sudo tee /etc/yum.repos.d/nvidia-container-toolkit.repo
sudo dnf install -y nvidia-container-toolkit        # 1.20.3 or later
nvidia-ctk cdi list                                 # must name nvidia.com/gpu=all
docker run --rm --network none --device nvidia.com/gpu=all --entrypoint nvidia-smi "$ollama_image" -L
```

The last command must name the RTX A4000.

- The package writes the card's description for Docker by itself and renews it after a driver update (`nvidia-cdi-refresh`). Docker 29.8 reads it without further settings, so `nvidia-ctk runtime configure` is not needed.
- If the list is empty: `sudo systemctl restart nvidia-cdi-refresh`, then look again.
- If the list is right and `docker run` still says *unresolvable CDI devices*, Docker has to be restarted (`sudo systemctl restart docker`). **That stops StudioHub for a minute or two: do it outside working hours.**

**3. The model**, copied from the Ollama already on the server. Nothing is downloaded, and the original is only read.

```bash
infrastructure/scripts/assistant-model.sh /usr/share/ollama/.ollama/models qwen3.8:27b
```

It must end with `copied qwen3.8:27b: 17G in the volume`. If it finds no such folder, `sudo -u ollama ls -d ~ollama/.ollama/models` shows where it is.

**4. The present Ollama**, as decided above. For A:

```bash
sudo systemctl disable --now ollama
```

**5. Switch the assistant on.** Add these lines to `infrastructure/compose/.env`:

```
COMPOSE_PROFILES=assistant
ASSISTANT_PEOPLE=everyone
```

`everyone` leaves the choice to the checks on Access → People. Addresses, separated by commas, narrow it further; empty opens it to nobody. A list that cannot be read stops the assistant from starting, and its log says why.

```bash
dc build assistant
dc up -d --no-build --no-deps --wait --wait-timeout 180 assistant-model
dc up -d --no-build --no-deps --wait --wait-timeout 180 assistant
```

**Don't leave `--no-deps` out.** `postgres`, `redis`, `django` and the Celery services read the same env file, so Compose takes any new or changed line in it for a change to them. Without `--no-deps` it replaces `postgres`, `redis` and `django` on the spot, because the assistant depends on them, and StudioHub answers 502 for about 15 seconds.

With it the restart is put off, not avoided: the next deploy replaces them all. No data is lost, but make that deploy at a quiet moment.

**6. Check.**

```bash
dc ps                                          # assistant and assistant-model: healthy
sleep 60; dc exec assistant-model ollama ps    # the model is loaded, "Forever", and how much of it is on the card
curl -sk -o /dev/null -w '%{http_code}\n' https://localhost/assistant/v1/me      # 401: it answers and wants a sign-in
```

Then, as a superuser, in **Access → People**: tick one other person's **AI Assistant** check. For everybody at once: "Tick all shown (every page)", **Give role…**, AI Assistant. Superusers and Platform Admins have it already, and nobody can tick themselves. Do it after step 7, when the speed is known.

In a browser, as the person ticked: the button is in the header, and "which tasks are overdue" gives the same tasks as the Tasks page. As somebody not ticked, and as a vendor: no button.

**7. Measure the speed:** ask ten different questions, **with pauses**, and read the times. Watch the card meanwhile (`nvidia-smi`): questions without a pause overheat it ([below](#carried-out-on-2026-12-17)). `model_seconds` is the model's part, `seconds` the whole answer.

```bash
dc logs assistant --no-log-prefix | grep '"event": "question"'
```

Write them into [phase-2-verification.md](phase-2-verification.md), where the gate "Speed measured" is met for the model's part only.

**8. Let deploys run again:** `~/.local/state/studiohub-deploy/bin/auto-deploy.sh resume`

## The way back

Takes a minute and does not touch StudioHub:

```bash
dc --profile assistant down assistant assistant-model     # these two only; the others keep running
```

Take the line `COMPOSE_PROFILES=assistant` out of the env file, or the next deploy starts it again. `sudo systemctl enable --now ollama` brings the old Ollama back. The button goes away when people next load the page.

The model and the conversations stay in their volumes. To remove them too: `docker volume rm vfx-platform_assistant_models vfx-platform_assistant_data`. **The conversations cannot be brought back.**

## Afterwards

- **One person more, or fewer:** their **AI Assistant** check on Access → People. They see the change when they next load the page. **New people start without it.**
- **Everybody at once, from the server:** change `ASSISTANT_PEOPLE`, then `dc up -d --no-build --no-deps --wait --wait-timeout 180 assistant` (with `--no-deps`, for the reason in step 5). It takes a few seconds and ends the questions being answered at that moment. People see the change when they next load the page. A person taken off the list can't open their earlier conversations, which are still deleted after 30 days.
- **Deploys** build and start the assistant after StudioHub. If it does not start, the deploy still counts as good, and a `WARN` mail says so.
- **A restart of the server** starts it by itself, and it loads the model at once. The first minute's questions may wait for that.
- **Logs:** `assistant-….log` and `assistant-model-….log` beside the others ([log-files.md](../07-deployment/log-files.md)). Each question leaves one line: the person's id, the action, the outcome and the times; never the question or the answer.
- **The nightly backup leaves the conversations out.** They are kept 30 days and hold nothing that is not in StudioHub.
- **A newer model server:** Dependabot proposes the image. Ask the 200 questions again before taking it (`assistant/README.md`).

## Carried out on 2026-12-17

On the production server, with v4.56.0, from 16:24 to 16:42 UTC:

- **The card in a container** worked with the toolkit 1.20.3 and no restart of Docker (step 2).
- **The model** was copied and checked in 32 seconds (step 3). 73% of it is on the card, the rest runs on the processor.
- **The earlier Ollama** is stopped and disabled; its files are kept (step 4).
- **Step 5 interrupted StudioHub for about 15 seconds.** The command then lacked `--no-deps`, and this page wrongly said nothing would restart. PostgreSQL shut down cleanly, nothing was lost, and the background jobs went on. Step 5 is corrected; the new commands were tried on a small Compose project, not on the server.
- **Speed, the model's part:** 25 of the invented questions, 12 seconds apart: 25 right, half within 2.3 s, the slowest 2.9 s. Six at once: the first waited 2.3 s, the last 13.3 s.
- **The card gets too hot without pauses.** A run of the 200 questions took it to 96 °C with its fan at 95%, and it slowed itself to 765 of 2,100 MHz (it switches off at 103 °C), so the run was stopped. With the pauses it stayed at or below 86 °C. Do not run the whole set there without pauses; the server's cooling needs a look.

**Still to do:** a question from a signed-in person in a browser, the time of a whole answer, and ticking everybody (step 6).

## What was tried before

On 2026-12-17, before the installation, the whole production stack of this branch ran on the development machine, from a copy, with invented secrets and an empty database, with `qwen3:0.6b` on the processor in place of the real model:

- **Off:** StudioHub as before; `/assistant/` 502.
- **On:** by the command step 5 had then. That it replaces `postgres`, `redis` and `django` when the env file changes was missed. An artist signed in and was answered through nginx, step by step.
- **Closed:** the assistant reaches nginx, Django and the model server, and the model server nothing: not PostgreSQL, Redis, the server's own ports (SSH, Ollama, web) or the internet. It can read its own key only.
- **Addresses:** StudioHub's log has the person's own address for the assistant's calls. A forged one is ignored.
- **Failures,** with the deploy script's own functions: no graphics card, and an assistant that cannot start. StudioHub stayed live and counted as healthy, and the warning was raised. A person asking without a model server reads "unavailable" at once.
- **Off and on again:** the conversations were still there.

The limit to named people was added after that. It was tested with the real backend code and sign-in (`assistant/live/test_live.py`), not on that stack.

**Not tried to this day:** the deploy script from end to end with the assistant switched on. The next release does it.
