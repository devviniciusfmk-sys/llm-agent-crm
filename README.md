# LLM Agent CRM

[![CI](https://github.com/devviniciusfmk-sys/llm-agent-crm/actions/workflows/ci.yml/badge.svg)](https://github.com/devviniciusfmk-sys/llm-agent-crm/actions/workflows/ci.yml)

A sales CRM with a Kanban board where an AI agent reads the WhatsApp conversation, answers from
the company documents and **proposes** changes to the board. The customer sentence behind each
proposal is shown, and a person approves it before anything moves.

This is a demonstration project. The company (Sol do Pampa, solar energy), the people and the
data are invented. It has no customers.

## Run the demo

You need Docker with Compose.

```bash
docker compose up --build
```

The users are `marta@demo.test` (manager),
`ana@demo.test` and `bruno@demo.test` (sellers). The password is drawn on the first start:

```bash
docker compose logs seed
```

To choose it yourself, set `DEMO_PASSWORD` on the first start:

```bash
DEMO_PASSWORD="sol-do-pampa-demo" docker compose up --build
```

The start page arrives with the screens. While `web/package.json` is missing, <http://localhost:8000>
has no page: the API and the worker run, and the walkthrough below uses the simulator. With the
screens, open that address in Chrome or Firefox.

The demo runs with **fake parts**, so it needs no key and calls nothing outside:

| Part | In the demo |
|---|---|
| Model | `demo/seed/fake_llm.py`, a script that quotes the found document for an ordinary question. A request for an orçamento or a proposta is not answered with that document. |
| WhatsApp | a simulator; replies are stored, not sent |
| Data | `demo/seed/seed.py`, rebuilt every day |

For a real OpenAI-compatible model, set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` together.

## Walkthrough

Write as the demo customer:

```bash
curl -X POST http://localhost:8000/simulator/messages \
  -H "Content-Type: application/json" \
  -d '{"phone": "+5553999990000", "name": "Cliente DEMO", "body": "Qual é a garantia dos painéis?"}'
```

1. The reply is stored with the document it came from.
2. Send `Pode mandar a proposta, minha conta é 600 reais.` A proposal to move the card is created,
   with that sentence as evidence.
3. A seller approves it and the card moves.
4. Send `quero falar com um atendente`. The agent stops answering and a person takes over.
5. The card history shows who did what, and offers undo.

Steps 3 and 5 need the screens or the API. To check steps 1 and 2 without screens, run the command
below. If you did not start with that demo password, replace it with the one in the seed log.

```bash
docker compose exec -e DEMO_PASSWORD="sol-do-pampa-demo" api python -m demo.seed.smoke
```

## Rules the code enforces

- Stop requests and requests for a person are handled by fixed rules, before any model.
- The agent cannot write to the board: it returns a proposal and the policy decides.
- A proposal is dropped unless its quote is in that customer's message, character for character.
- Won, lost, discounts and deadlines are left to a person.
- Sellers do not see the deals of other sellers.

## Develop

```bash
pip install -r requirements.txt -r requirements-dev.txt
TEST_DATABASE_URL=postgresql://... pytest -q -rs
```

`scripts/integration-test.sh` starts a throwaway database by itself. Screens are in `web/`.
The design is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and the API in
[contracts/openapi.yaml](contracts/openapi.yaml).

## Limits

- A request to stop, written in free words, may not be recognised. The commands the fixed rules in
  `app/rules.py` know, such as `parar`, `sair`, `me tira da lista` or `não me mande mais mensagens`,
  stop the messages. Another wording, such as `não me procure mais`, can pass them, and the customer
  may still receive an offer. A real model may label it as a stop request, but nothing guarantees it.
  `darme de baja`, `no me manden más mensajes`, `dejen de escribirme` and `no more messages` still
  do not stop the messages; `não sei se quero parar` does.
- With no change request, the shape of the sentence decides. A past first person ("reservei o
  horário", "incluí o desconto") or an object with a participle ("seus dados foram salvos",
  "pedido registrado") becomes a handoff, in Portuguese, Spanish or English, whichever language
  was informed, with or without accents and in any capitals. A question ("quer que eu registre
  seu pedido?"), a request to the customer ("confirme o endereço", "envie seu telefone"), a
  denial, or a condition (`se`, `if`, `when`) in the same clause lets the text through. A courtesy
  phrase ("não se preocupe", "no problem") does not count as a denial. An answer that explains how
  a quote or a registration works is still sent. "Registre su pedido en la web." goes out, because
  without an accent it is a request; "registré" is a handoff. Free-text detection is not complete,
  and the real record is the saved proposal. Some common replies also become a handoff, such as
  those with "incluído", "protegido" or "alterado", or "we" with a past verb ("Seus dados estão
  protegidos."). When the model did ask for a change and every change was discarded, the customer
  is handed off whatever the wording.
- A reply with no valid source, such as `obrigado` or `Claro.`, is already replaced and a person
  is called. A silent intent is not, and neither is a change request that has no reply. A reply
  that cites a real source and also says `registrei`, in a shape the frozen list misses
  (`A garantia é de 25 anos. registrei`), still goes out when `customer_request` is `none`.
  That limit is marked `known_limit`. A missing or null field is not `none`: the model's text
  is not sent and a person is called. A fixed warning, an opt-out and a fake result stay `none`.
  A follow-up with only a title or only a number of
  hours is `follow_up` even if the model said `none` or `change`. The field is compared by type:
  `follow_up` with no saved follow-up, or `change` with no saved proposal, sends only the code
  sentence and calls a person, even when the other type was saved. Nothing stored is the handoff
  sentence. Part stored is the saved sentence plus the rest clause. The field works only when
  the model fills it in. This suite does not measure a real model.
- A change or a follow-up is confirmed only by the sentence the code writes after the save,
  and only for the rows that transaction kept. The model's free text is not sent. If the save
  rolls back, that sentence is not stored.
- When one change is saved and another is discarded, the message names only the saved part and
  says the rest goes to a person.
- Without a card, the follow-up is not saved. The message does not say it was scheduled.
- One installation per company.
- Messages are not sent through Meta: the sender is local.
- Document search combines PostgreSQL text search with a lexical hash vector, not a neural
  embedding.
- The sign-in attempt limit lives in the memory of one API process. Behind a proxy, start uvicorn
  with `--forwarded-allow-ips`.
- The compose file is for a local demo, not for exposing to the internet.

## How it was built

The blocks were written against a frozen contract (`contracts/`), each by one author and reviewed
by someone else.
