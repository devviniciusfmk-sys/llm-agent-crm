# Recorder of the conversation walkthrough

Records what a **running local** CRM API answers during the walkthrough, for a static replay.
Everything is invented DEMO data (Sol do Pampa).

## Use

Start a fresh, isolated DEMO stack with the scripted model (`docker compose up --build`, see
`compose.yaml`: API, worker, `fake-llm`, `SIMULATOR=1`). Run the recorder from the same checkout,
on the host, with the DEMO password:

```sh
# restart shown by the replay going back to the first step
DEMO_PASSWORD=... python -m demo.recorder.record recording.json

# restart observed: the recorder runs your reset and records the API afterwards
DEMO_PASSWORD=... python -m demo.recorder.record recording.json \
  --reset-command "docker compose exec -T reset python -m demo.seed.seed --reset"

# check a file, no API needed
python -m demo.recorder.record --verify recording.json
```

It writes to the database it talks to (two messages, one approval, one undo), and the reset
command erases the DEMO data. Never point it at anything but a disposable DEMO.

It stops, writing no file, when the origin is not `127.0.0.1`, `localhost` or `::1`, the API has
stand-in parts, a name, phone or card title is not from the seed, the seed is already used, or a
step does not happen within 60 seconds. A local origin alone does not prove isolation (a tunnel is
local too); the data checks are the second barrier. Names, phones and card titles are checked in
every answer that is kept; message bodies are kept as the API gives them. The host needs the
packages of `requirements.txt`; the password is in `docker compose logs seed`.

## File contract (`crm-demo-recording`, version 1)

```
{ "format": "crm-demo-recording", "version": 1,
  "provenance": { "origin", "recorder_commit", "recorder_dirty", "api_version",
                  "recorded_replies", "recorded_at", "restart": "replay"|"observed",
                  "payload_sha256" },
  "steps": [ { "id", "action": {"method","path","body"}|null, "response"|null,
               "state": { "board", "conversations", "conversation"|null,
                          "messages", "proposals", "deal" } } ] }
```

`board`, `conversations`, `messages`, `proposals` and `deal` have the shapes of
`contracts/openapi.yaml` (`deal` is `{deal, events, tasks}`), with only the fields listed in
`record.py`. `conversation` and `messages` are those of the walkthrough contact; `proposals` are
its pending ones.

| id | action | what the screen shows |
|---|---|---|
| `initial` | none | fresh seed, no conversation yet |
| `ready_message` | simulator message (question) | the customer's message |
| `sourced_reply` | none | the agent's reply with `sources` |
| `suggestion` | simulator message (request) | a pending proposal with `evidence.quote` |
| `approval` | approve | the response is the card after the change |
| `stage_changed` | none | same state as `approval`: the card in its new stage |
| `undo` | undo of the approval event | the card back in the old stage |
| `restart` | none | `replay`: a copy of `initial`; `observed`: the API after the reset |

`state` is what the API showed when the step was observed. The worker runs on its own, so
`ready_message` may already hold the reply. The API has no restart route. After an observed reset
the ids differ from those in `initial`.

## Proof of origin

`provenance` says which local origin answered, which recorder commit ran, whether the replies came
from the scripted model (`recorded_replies: true`, the screen must say so) and the SHA-256 of
`steps` (JSON, sorted keys, no spaces, UTF-8). `--verify` recomputes it and checks the fields and
the story. This detects later edits; it is not a signature and does not prove who made the file.
`recorder_commit` is the recorder's checkout, not a commit reported by the API.
