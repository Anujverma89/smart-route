# Architecture

NDR Rescue contacts customers whose delivery failed, agrees a fix with them in chat, writes it to the TMS, and gives the desk a console to watch and step in.

## Where it starts

| Page | What it is for |
|---|---|
| `/` | **The start.** Enter a TMS API key. This registers the webhook and begins the first poll. |
| `/chat` | **The customer's side.** Every open conversation, as a web chat. |
| `/console` | **The desk's side.** The queue, the full timeline, takeover and the numbers. |

Nothing runs for an API key until someone starts it on `/`. After that, new NDRs come in without anyone choosing a shipment.

```mermaid
flowchart LR
    start["/ start page"] -->|API key| intake
    tms[(TMS)] -->|"ndr.created webhook"| intake[Intake]
    intake -->|"polls GET /v1/ndr"| tms
    intake -->|"starts a conversation"| db[(Postgres)]
    chat["/chat customer"] <-->|messages| agent[Agent]
    agent <--> db
    agent -->|"one tool choice, details masked"| llm[LLM]
    agent -->|"re-attempt, address, prepaid, return, opt-out"| tms
    followup[Follow-ups] -->|"reminder, then the desk"| db
    desk["/console desk"] <-->|"takeover, replies, metrics"| db
```

## What triggers what

| Trigger | What happens |
|---|---|
| An API key is entered on `/` | The key is checked with the TMS, the webhook is registered, and the first poll begins. |
| "Try the demo" is clicked on `/` | A new TMS key is created, and one page of 50 NDRs is opened. All its data is deleted from our database when the demo ends, or after an hour. At most 50 demos run at once, and a demo never places phone calls. |
| A poll during the first pass | One page of 50 open NDRs is read. Each new NDR gets a conversation and its opening message. The next poll reads the next page. |
| A poll after the first pass | The last page is read, because the TMS adds new NDRs there. One other page is read in turn, because pages shift when NDRs are resolved. |
| The TMS calls `POST /api/webhooks/ndr/{token}` | The NDR and shipment are read from the TMS, and the conversation starts at once. |
| The customer writes in `/chat` | The agent answers, and changes the TMS once the customer has confirmed. |
| 15 minutes without a reply | One reminder is sent. |
| 30 minutes without a reply | The conversation goes to the desk. If Twilio is set up, the customer is called first, between 9 am and 9 pm IST. |
| The customer sends STOP | It is saved in the TMS, and all the customer's conversations close for good. |
| The desk clicks "Take over" | The agent goes silent. Desk replies appear in `/chat`. |

### A new NDR

```mermaid
sequenceDiagram
    participant T as TMS
    participant I as Intake
    participant D as Postgres
    participant C as /chat
    alt webhook
        T->>I: ndr.created (AWB)
        I->>T: GET the NDR and the shipment
    else polling
        I->>T: GET /v1/ndr?status=open&page=n
    end
    I->>D: skip known NDRs and customers who sent STOP
    I->>D: save the conversation and opening message
    C->>D: refresh shows the new chat
```

The webhook is fast, and polling is the safety net. Both use the same function, which skips NDRs it has already seen. A webhook that is lost, repeated or late therefore does no harm.

### Who runs the polls

- **On a normal server**, two background workers do it: one polls, one sends follow-ups.
- **On Vercel** there are no background workers, because the server stops between requests. Open pages (`/`, `/chat`, `/console`) call `POST /api/intake/poll` instead. An outside scheduler can call `GET /api/intake/tick`, protected by `CRON_SECRET`, so work goes on when no page is open.

The server sets the pace, so ten open tabs do not mean ten times the TMS calls: at least 3 seconds between polls in the first pass, and 45 seconds after it.

## Handling one message

```mermaid
flowchart TD
    m[Customer message] --> lock[Lock the conversation]
    lock --> stop{STOP?}
    stop -->|yes| out[Opt out in the TMS, close]
    stop -->|no| who{Agent in charge?}
    who -->|no| save[Save for the desk]
    who -->|yes| clear{Clear without the model?}
    clear -->|"yes: a yes, a date, an address"| tool
    clear -->|no| llm[Model picks one tool]
    llm --> tool[Tool checks the request]
    tool --> confirm{Confirmed by the customer?}
    confirm -->|no| ask[Ask: is this correct?]
    confirm -->|yes| write[Write to the TMS, then confirm]
```

- **The model only picks a tool.** It never writes to customers and never writes to the TMS. All customer text is fixed wording in [messages.py](src/core/agent/messages.py), so the agent cannot promise a refund or a discount.
- **The rules are in code.** Dates (today to 3 days ahead, no Sundays), slots, pincodes and the "yes" before a change are all checked in [tool_registry.py](src/core/agent/tool_registry.py).
- **When unsure, it asks.** If it still cannot tell what the customer wants, it hands over to the desk.

## Data model

```mermaid
erDiagram
    ndr_feeds {
        string tms_api_key UK
        string webhook_token UK
        int next_page
        bool caught_up
    }
    conversations {
        uuid id PK
        string awb "one active per AWB"
        string ndr_id
        string tms_api_key
        string status "active, handed_off, opted_out, closed"
        json state
        datetime waiting_since
    }
    conversations ||--o{ conversation_messages : has
    conversations ||--o{ shipment_events : has
    conversations ||--o{ ndr_resolutions : has
    conversations ||--o{ customer_calls : has
```

| Table | Holds |
|---|---|
| `ndr_feeds` | One row per API key: webhook token and how far polling has read |
| `conversations` | One row per NDR contacted, with the agent's state |
| `conversation_messages` | Every message from the customer, agent and desk |
| `shipment_events` | Started, reminder sent, handed over, opted out |
| `ndr_resolutions` | Every change written to the TMS |
| `customer_calls` | Calls and their transcripts |
| `console_sessions` | Signed-in browsers, as token hashes |

A shipment's timeline is built from these tables by AWB. Feeds and conversations are linked by the API key, and every console query is limited to the key that signed in.

## Working with an unreliable TMS

| Problem | Answer |
|---|---|
| Random 500s and timeouts | Up to 5 attempts, with growing waits |
| 30 requests a minute | Requests are paced per key, and `Retry-After` is respected on a 429 |
| A write succeeds but the response is lost | The retry has the same idempotency key, built from the AWB, date and slot |
| Two bookings for one shipment | The shipment must still have status `NDR` before a re-attempt |
| Two messages at once | A database lock per conversation |
| The webhook and a poll find the same NDR | A unique index allows one active conversation per AWB |

## Privacy and safety

- The model never receives the customer's name, phone number or address. They are masked in code first.
- Database errors hide their values, and phone numbers and pincodes are kept out of our logs.
- STOP is checked before anything else, including while the desk has the conversation.
- The webhook URL contains a random token. Only the AWB is taken from the request, and the rest is read from the TMS.
- Console cookies are HTTP-only and same-site, and a content security policy blocks injected scripts.

## Trade-offs

| Choice | Why | Cost |
|---|---|---|
| Web chat instead of WhatsApp | WhatsApp needs business approval | Whoever has the API key plays the customer |
| Fixed wording instead of model-written replies | No invented promises, and it can be reviewed | Less natural conversation |
| Postgres as the queue | One system to run, and work survives a restart | Not built for very high volume |
| Pages drive the polling on Vercel | Needs no paid worker | Polling and reminders pause when no page is open and no scheduler is set. The webhook still works. |
| Bulk polling makes no per-shipment calls | 2,000 lookups would take over an hour at 30 a minute | An opt-out made elsewhere in the TMS is not seen when a poll starts a conversation |
| Follow-ups run in batches of 10, newest first | Each run stays short | A large backlog takes time to clear |

**Sandbox NDRs share one phone number.** STOP normally covers a phone number. For NDRs made with `/v1/sandbox/ndr` it covers only that shipment. Otherwise one STOP test would block every later test.

## Next steps

1. Connect WhatsApp in place of the web chat.
2. Run the workers on a server that is always on.
3. Encrypt the stored TMS API keys.
4. Add settings per brand: tone, allowed actions and languages.
