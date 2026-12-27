# NDR Rescue

When a delivery fails, NDR Rescue messages the customer, agrees a fix in their language, and writes it to the TMS. The desk can watch every conversation and take over.

- **Live:** https://smart-route-ruby-seven.vercel.app/
- **How it works:** [ARCHITECTURE.md](ARCHITECTURE.md)
- **Problem and users:** [docs/discovery.md](docs/discovery.md)

## Try it

No key? Click **Try the demo** on `/`. It opens 50 sample chats with a temporary key, and deletes everything when you end the demo or after an hour.

1. **Open `/`** and enter your TMS API key. This registers the webhook and begins the first poll, 50 NDRs at a time. The full 2,000 take a few minutes, but you can continue straight away.
2. **Open `/chat`** to see all open conversations. Choose one and reply as the customer, for example `kal shaam ko bhej do`, then `haan`.
3. **Open `/console`** to see the same conversation from the desk. Click "Take over" and reply. Your reply appears in `/chat`.
4. **Back on `/`, create a test NDR.** It is made in the TMS and comes back by webhook, or by polling if the webhook is late.

**Login:** there are no usernames. Your TMS API key is the login, and you only see that key's data.

## What triggers what

| Trigger | Result |
|---|---|
| API key entered on `/` | Webhook registered, first poll begins |
| Each poll | A conversation for every new open NDR |
| Webhook `ndr.created` | A conversation starts at once |
| "Try the demo" clicked on `/` | A temporary key is created and 50 chats open |
| Customer message in `/chat` | The agent replies, and updates the TMS after a "yes" |
| 15 minutes of silence | One reminder |
| 30 minutes of silence | Handed to the desk |
| STOP | Never messaged again |

On Vercel, polling and reminders run while any of the three pages is open. The webhook works all the time. [More detail](ARCHITECTURE.md#what-triggers-what).

## Setup

You need Python 3.12, [uv](https://docs.astral.sh/uv/) and a Postgres database.

```bash
uv sync
cp .env.example .env                  # then fill it in
cp alembic.ini.example alembic.ini
uv run alembic upgrade head           # creates the tables
uv run uvicorn main:app --reload      # http://localhost:8000
```

| Variable | Needed | What it is |
|---|---|---|
| `APP_NAME`, `BASE_API_URI`, `POSTGRESQL_URI` | Yes | App name, TMS URL and database |
| `ENV` | Yes | `TEST` turns on the `/api/eval` test hooks |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | No | A hosted model. Several models can be listed, and the next is used if one fails. If blank, local Ollama with `llama3.2:3b` is used. |
| `PUBLIC_BASE_URL` | No | The app's public URL, for webhooks and calls. Not needed on Vercel. |
| `CRON_SECRET` | No | Lets a scheduler call `/api/intake/tick` |
| `TWILIO_*` | No | Follow-up calls. **They ring the phone numbers in the NDR data.** |
| `COST_PER_MESSAGE_INR`, `COST_PER_CALL_INR` | No | Shows the cost per rescued shipment |
| `RETURN_COST_INR` | No | What one returned parcel costs the seller, for the money saved in the console. Default 150. |

On a laptop the TMS cannot reach the webhook, so NDRs arrive by polling only.

## Test hooks

Available when `ENV=TEST`:

```bash
curl -X POST "$URL/api/eval/conversations" -H "Content-Type: application/json" \
  -d '{"awb": "...", "tms_api_key": "..."}'
# {"conversation_id": "...", "messages": [{"text": "..."}]}

curl -X POST "$URL/api/eval/conversations/$ID/messages" -H "Content-Type: application/json" \
  -d '{"text": "kal shaam ko bhej do"}'
# {"messages": [{"text": "..."}]}
```

## Feature status

| | Feature | Status |
|---|---|---|
| M1 | Discovery note | Done |
| M2 | TMS client: retries, rate limit, pagination, safe writes | Done |
| M3 | Agent: English, Hinglish, Hindi, Tamil | Done |
| M4 | TMS write-back and shipment timeline | Done |
| M5 | Desk console: filters, takeover, metrics | Done |
| M6 | Masking, no promises, STOP | Done |
| G1 | Eval harness | Partly. Cost per rescue is in the console, but the harness is not in the repo. |
| G2 | Settings per brand | Not built |
| Bonus | Pincode check | Done |
| Bonus | Replies in Hindi and Tamil script | Done |
| Bonus | Follow-up call with transcript | Built, but turned off and not tested on a real phone |

**Known limits**

- The customer channel is the web chat. WhatsApp is not connected.
- "Contacted" counts conversations started.
- There are no automated tests in the repo yet.

## AI usage log

I used Claude Code as a coding assistant for much of this project.

| Area | How AI was used |
|---|---|
| Project base | I set up the FastAPI app, database, settings and first test routes. AI later refactored parts of them. |
| TMS adapters, agent, console, intake | Written with AI from the brief and my directions |
| Product decisions | Mine: the start page, webhook with polling, `/chat`, the desk console, and calling customers who stay silent |
| Discovery note, README, architecture | Drafted with AI |
| Testing | AI wrote and ran throwaway scripts against the sandbox TMS, and browser checks |
| At runtime | A language model picks the tool for messages the code cannot read by itself |

**Problems found and fixed along the way**

- A small model promised refunds, so the model no longer writes any customer text.
- Retries used a new idempotency key each time, which could book twice. The key is now fixed for each AWB, date and slot.
- "stop bhejna band karo" was not recognised as STOP.
- Every sandbox NDR has the same phone number, so one STOP blocked all later test NDRs.
