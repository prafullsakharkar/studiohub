# Ollama 0.34.4 against 0.40.22 (Dependabot #81), 2026-12-21

Measured on production's card (RTX A4000 16 GB), model `qwen3.8:27b`, with the assistant of v4.61.2. The model is asked
with temperature 0 and seed 1, so one Ollama gives the same answer to the same question every time: the runs are
compared question by question, not only by score.

- `0.34.4/`: the whole run on the Ollama production uses (about 5 hours, 945 calls to the model).
- `0.40.22/`: a sample, on a copy of the model's volume: every third question of each set and the 11 that 0.34.4
  missed (97 of 261), all 59 follow-ups, the first 80 of the shuffled how-to questions (a fair sample: the order is
  the same every time), all 22 changes (about 2.5 hours, 418 calls).
- `driver.py`: what ran in the throwaway container on the server, with the sample in it; `compare.py` prints the
  comparison (`python compare.py`, or `python compare.py OLD_DIR NEW_DIR` for two other runs).

## Result

| Set | Same answer as 0.34.4 | Right on 0.34.4 | Right on 0.40.22 |
|---|---|---|---|
| Questions (sample) | 126 of 128 | 117 | 116 |
| Follow-ups | 58 of 59 | 57 | 56 |
| How-to (sample) | 80 of 80 | 74 | 74 |
| Changes | 22 of 22 (same records changed) | 20 | 20 |

The two new misses both ask back where 0.34.4 acted: `several-12` (assign two lighting tasks to Kabir: "which task?")
and follow-up 42 ("… › ok create episode E001 › create it": "what would you like me to create?"), the short reply
4.61.0 fixed. 0.40.22 answers about 20% faster (median 1.61 s against 2.04 s a call) and holds 0.7 GB more of the card
(15.1 of 16 GB).

0.40.22 does not start on the read-only model volume: it writes `manifests-v2` and `metadata` into it on its first
start. Taking it needs that done once on a writable copy, owned by the model server's user (10003), and the volume
mounted read-only again afterwards.

**Decision:** not taken; #81 closed. Test the next Ollama the same way and compare against `0.34.4/`.

## How it ran

The heat sets the pace: the model answers in about 2 s, and the card then needs 15–20 s to cool. Each question waits
until the card is at 82 °C (76 °C in the 0.34.4 run, which is why that one took 5 hours) and is stopped at 90 °C.
Production's model server was replaced by 0.40.22 on the copy for the run, with deploys paused, and put back afterwards.
