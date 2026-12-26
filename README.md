# SAISH — English tutor & everyday life assistant on WhatsApp

SAISH is a WhatsApp personal assistant that puts **English learning first**, then helps with
**tasks & reminders** and **expense tracking (₹ INR)**. You talk to it in plain text or voice
notes; everything is stored in MySQL and shown in a small React dashboard with the same
conversation, a daily overview, progress charts, a task list and a money view.

It works **out of the box in demo mode with no API keys** (built-in curriculum, rule-based
parsers and grammar checker, in-app chat) and switches to **live mode** by adding a WhatsApp
Cloud API number and an OpenAI-compatible API key.

---

## What it does

**English learning (the main priority)** — SuperFluency-style spoken English course
- **7-step daily lesson** (~20 min SuperFluency flow): 2 grammar steps (the first teaches
  today's point), sentence jumble, translate from your native language (natural paraphrases
  and polite requests are accepted, and real slips get a quick fix), optional error fix,
  vocabulary, spaced-repetition review, then write a sentence and `speak` it. Built-in
  curriculum of **10 lessons per level × 3 levels (A1–A2, B1–B2, C1)**; a daily lesson is a
  handful of quick questions (`estimated_minutes` scales with length).
- **Real-life roleplay**: `roleplay` starts a conversation (café, shopping, job interview,
  doctor, directions, hotel, taxi, bank, small talk, airport). Each turn is graded for
  relevance, grammar and fullness; say `hint` or `end roleplay`, or `roleplay list` to pick one.
- **Speaking report**: after a lesson or roleplay, `report` shows your latest speaking report
  (scores per skill, strengths, what to practise next).
- **Native-language support**: pick one of 12 native languages during onboarding
  (`native tamil`, `native hindi`, …) and translations/explanations use it. Type in
  **Thanglish** any time and SAISH understands; replies come back in English.
- Chat naturally in English any time and get gentle **grammar correction with a short
  explanation** of the mistake; slips are saved to a mistakes notebook you can drill with
  `review`.
- Spaced-repetition vocabulary bank (1, 2, 4, 7, 14, 30, 60, 120-day ladder; words from
  lessons come back for revision).
- Daily streak, scores per skill, 28-day calendar, trend, next topic.

**Tasks & reminders**
- "remind me to call mom tomorrow at 7 pm", "add task pay electricity bill by Friday 6 pm",
  recurring tasks ("every morning at 6"), undated to-dos.
- `my tasks`, `done 1`, `delete 1`; reminders fire on schedule; overdue / due today / completed
  are tracked; a daily summary wraps up the day.

**Expenses (₹)**
- "I spent ₹200 on food today", "paid 300 for cab", "1.5k on groceries yesterday" → saved,
  categorised (Food, Groceries, Transport, Shopping, Bills & Utilities, Rent, Health,
  Entertainment, Education, Travel, Personal Care, Gifts & Donations, Other) and confirmed with
  today's and this month's running totals.
- Ask "expenses today", "spending this week", "on food this month", "expenses yesterday";
  remove mistakes with "delete last expense" / "undo last expense".
- Daily / weekly / monthly views in the dashboard.

**Thanglish** — type Tamil in English letters and SAISH understands
- "inniki food ku 200 spend pannen", "nethu kaikari ku 250 vaanginen", "naalaikku 7 manikku
  amma ku call panna remind pannu", "inniki evlo selavu aachu", "lesson start pannu",
  "epdi irukka", "romba nandri", "voice on pannu" — normalised to English and routed through
  the same brain (`app/services/tanglish.py`).
- Replies always come back in **English** (SAISH is your English tutor), and Tanglish is never
  graded as an English answer. Nuanced Tanglish conversation needs `LLM_API_KEY`; common
  commands, expenses, reminders, lesson controls and settings work offline.

**Voice**
- WhatsApp voice notes: downloaded, transcribed (Gemini audio input or Whisper when live), routed
  through the same brain. Replies are text by default.
- Want a voice note back? Mention it in that message — `give voice`, `send a voice note`,
  `reply in voice` (or Thanglish like `voice la reply pannu`) — and SAISH sends a voice note too,
  just for that reply. `voice on` turns on voice notes for every reply (`voice off` stops it).
  Incoming voice notes are transcribed and answered in text unless you ask for voice.
- Dashboard: mic button (browser speech recognition, with server STT fallback) and a **call
  mode** that reads replies aloud (server TTS or the browser's `speechSynthesis`).

**Dashboard** (`/`) — *Today* (daily overview + summary), *Chat* (same thread as WhatsApp, with
text + voice), *Progress*, *Tasks*, *Money*, *Settings* (name, WhatsApp number, level, native language, voice
replies, daily messages on/off, lesson time, summary time, timezone). Works on desktop and mobile.

---

## Quick start (demo mode, no keys)

**Prerequisites:** Python 3.11+, MySQL 8 (the helper script finds a local install automatically),
Node 20+ only if you change the frontend. Built/tested with Python 3.11, MySQL 8.0.44, Node 24.

```powershell
# 1. Python environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

# 2. Start the project's own MySQL 8 on 127.0.0.1:3307 (never touches a system MySQL on 3306)
powershell -ExecutionPolicy Bypass -File .\scripts\mysql_dev.ps1 init     # first time only
powershell -ExecutionPolicy Bypass -File .\scripts\mysql_dev.ps1 status   # or: start | stop | restart

# 3. Run the app
uvicorn app.main:app --port 8000
#    open http://127.0.0.1:8000/   (API docs at /docs)

# 4. Optional: fill the dashboard account with ~3 weeks of believable demo history
python scripts\seed_demo.py --reset
```

- `scripts\mysql_dev.ps1 init` initialises a project-owned data directory in `data\mysql`
  (git-ignored), starts it, and creates the databases `saish` + `saish_test` and the app user
  `saish` / `saish_dev_password` — matching the default `DATABASE_URL`:
  `mysql+aiomysql://saish:saish_dev_password@127.0.0.1:3307/saish?charset=utf8mb4`.
  Pass `-MySqlHome 'C:\path\to\mysql'` if MySQL isn't in a standard location.
- **Already have MySQL 8?** Create a database (utf8mb4) and user, then set `DATABASE_URL` in
  `.env` to point at it; you don't need the script.
- Tables are created automatically at startup (`app/database.py`). Audio files are stored under
  `data/audio/in` and `data/audio/out`.
- Copy `.env.example` to `.env` only when you want to change settings. Every value has a
  working demo default.

**Rebuild the frontend** (only after editing `frontend/`):

```powershell
cd frontend
npm install
npm run build        # writes the bundle into app\static\app, served by FastAPI
# during UI development:  npm run dev   → http://localhost:5173 (proxies /api, /webhook, /health to :8000)
```

`seed_demo.py` creates a profile ("Sachin" if unnamed), 23 completed lessons over 25 days with
two rest days, a streak, three weeks of expenses, pending/recurring/overdue/completed tasks, a
vocabulary bank, mistakes and a short chat thread. It is idempotent: without `--reset` it does
nothing if history already exists; `--reset` wipes the dashboard account's data and seeds again.

---

## Things you can say

On WhatsApp or in the dashboard chat. Voice notes work the same way (the text below is what a
transcript would contain).

**English**

| Say | What happens |
| --- | --- |
| `start lesson` | Starts today's 7-step SuperFluency lesson |
| `A` / `B` / `C` / `D` (or the full option) | Answers the current question; wrong answers are explained |
| `roleplay` / `roleplay interview` | Starts a real-life roleplay (`roleplay list` shows all scenarios) |
| `hint` / `end roleplay` | Hint for the current question or roleplay turn; finish the roleplay |
| `report` | Your latest speaking report |
| `review` | Drills your open mistakes |
| `progress` | Streak, scores, words due for revision, mistakes |
| `mistakes` | Lists recent corrections |
| `She don't like tea.` | Chat tutor: corrected sentence + why (and honest "not sure" for commands/fragments) |
| `change name kumar` / `call me Asha` | Change what SAISH calls you |
| `level beginner` / `intermediate` / `advanced` | Switch curriculum level (a ready plan refreshes) |
| `native tamil` / `native hindi` … | Pick your native language for translations & explanations |
| `give voice` / `send a voice note` (with any message, or alone) | One-off voice note reply along with the text (when TTS is live) |
| `voice on` / `voice off` | Voice note along with every text reply / back to text only (when TTS is live) |
| `lesson time 6:30 am`, `summary time 9 pm` | Change daily lesson drop / evening summary time |
| `mute` / `unmute` | Pause / resume scheduled daily lesson drops and evening summaries |
| `settings`, `menu`, `summary`, `pause` | Settings, menu, today's wrap-up, pause an active lesson |
| `What's my name`, `What can you do`, `Thanglish` | Small talk & help answered directly (also during roleplay) |

**Money**

`I spent ₹200 on food today` · `paid 300 for cab yesterday` · `add expense 1.5k on groceries` ·
`expenses today` · `spending this week` · `on food this month` · `expenses yesterday` ·
`delete last expense` / `undo last expense` · `Remove that 200 on food today` · `remove it` /
`undo` (removes the last expense, or the last task if none)

If the amount is missing ("I spent on food"), SAISH asks for just the number and then saves it.

**Tasks**

`remind me to call mom tomorrow at 7 pm` · `add task pay electricity bill by Friday 6 pm` ·
`remind me to go to gym every morning at 6` · `task: buy milk` · `add a task` (asks what the
task is) · `my tasks` · `done 1` · `delete 1` · `delete last task`

---

## Configuration

All settings are environment variables (or lines in `.env`, see `.env.example`). Nothing is
required for demo mode.

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | Free-form label |
| `DATABASE_URL` | `mysql+aiomysql://saish:saish_dev_password@127.0.0.1:3307/saish?charset=utf8mb4` | MySQL 8 URL (`charset=utf8mb4` recommended) |
| `DATA_DIR` | `data` | Audio storage and other files (relative to project root) |
| `DEFAULT_TZ` | `Asia/Kolkata` | Timezone for new users and date calculations |
| `CURRENCY_SYMBOL` | `₹` | Symbol used in messages and dashboard |
| `DASHBOARD_WA_ID` | `919999999999` | Owner's WhatsApp number (digits, country code) — owner login row + shared-token API traffic |
| `DASHBOARD_TOKEN` | *(empty)* | Optional shared secret for every `/api` request (scripts/API clients); acts as the owner account |
| `DASHBOARD_USERNAME` | `Sachin` | Owner's dashboard username (bootstraps that account on the owner's first sign-in) |
| `DASHBOARD_PASSWORD_HASH` | *(empty)* | PBKDF2 hash of the owner's password (`scripts/hash_password.py`); stored on the owner's `users` row |
| `DASHBOARD_PASSWORD` | *(empty)* | Plain-password fallback for local use (hash wins if both set) |
| `ALLOW_SIGNUP` | `true` | Master switch for the admin's **Add user** action inside the dashboard (username + password + WhatsApp number). There is no public sign-up screen |
| `ASSISTANT_WHATSAPP_NUMBER` | `918608853308` | SAISH's own WhatsApp number shown in the Add-user dialog and Settings |
| `DASHBOARD_SESSION_SECRET` | *(empty)* | Signs the session cookie; derived from the password when empty |
| `DASHBOARD_SESSION_DAYS` | `14` | How long a dashboard sign-in lasts |
| `WHATSAPP_TOKEN` | *(empty)* | Meta Cloud API access token — **live WhatsApp when set with the phone number ID** |
| `WHATSAPP_PHONE_NUMBER_ID` | *(empty)* | Cloud API phone number ID |
| `WHATSAPP_VERIFY_TOKEN` | `saish-verify-token` | Random string also entered in Meta's webhook config |
| `WHATSAPP_APP_SECRET` | *(empty)* | Meta app secret used to verify `X-Hub-Signature-256`; empty skips the check (local dev only) |
| `WHATSAPP_API_VERSION` | `v21.0` | Graph API version |
| `WHATSAPP_REMINDER_TEMPLATE` | *(empty)* | Approved template name for proactive messages outside the 24-hour window |
| `WHATSAPP_TEMPLATE_LANG` | `en` | Template language code |
| `LLM_API_KEY` | *(empty)* | Provider key (OpenAI or Gemini) — **enables LLM tutoring, STT and TTS** |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible endpoint (Gemini: `https://generativelanguage.googleapis.com/v1beta/openai`) |
| `LLM_MODEL` | `gpt-4o-mini` | Chat model for fallback parsing / grading (Gemini: `gemini-2.5-flash`) |
| `LLM_TIMEOUT` | `20` | Seconds per LLM request |
| `ENABLE_LLM` | `true` | Master switch; `false` forces demo mode even with a key |
| `STT_MODEL` | `whisper-1` | Speech-to-text model (Gemini uses its chat model for audio input) |
| `TTS_MODEL` | `gpt-4o-mini-tts` | Text-to-speech model (Gemini: `gemini-3.8-flash-lite-tts`) |
| `TTS_VOICE` | `nova` | TTS voice (Gemini names like `Kore`, `Puck`) |
| `TTS_ENABLED` | `true` | Set `false` to keep text-only replies |
| `SCHEDULER_ENABLED` | `true` | Background reminders / lesson drops / summaries |
| `SCHEDULER_INTERVAL` | `20` | Scheduler tick in seconds (minimum 5) |

The three modes switch independently and are visible at `GET /health`:

- **LLM / voice**: live when `ENABLE_LLM=true` and `LLM_API_KEY` is set.
- **WhatsApp**: live when `WHATSAPP_TOKEN` and `WHATSAPP_PHONE_NUMBER_ID` are set.
- **TTS**: active when LLM is live and `TTS_ENABLED=true`.

In demo mode nothing is sent over the network: WhatsApp replies are only persisted (visible in
the dashboard's Chat view), and LLM/TTS/STT paths are skipped or replaced by the built-in
rule-based engines.

### Dashboard accounts & signing in (`DASHBOARD_USERNAME` + `DASHBOARD_PASSWORD_HASH`)

Set an owner username and password before exposing the app publicly. The dashboard then opens
on a **sign-in screen**, and every `/api` call needs a signed session cookie (HttpOnly,
SameSite=Lax, 14 days by default). Sessions are stateless HMAC-signed cookies carrying the
account's `user_id` and username — no session table — and logout clears the cookie.

```powershell
python scripts\hash_password.py      # prints DASHBOARD_PASSWORD_HASH=pbkdf2_sha256$...
```

```dotenv
DASHBOARD_USERNAME=Sachin
DASHBOARD_PASSWORD_HASH=pbkdf2_sha256$260000$...
DASHBOARD_WA_ID=918825593308                  # the owner's own WhatsApp number (digits, country code)
DASHBOARD_SESSION_SECRET=<long random string>   # optional; derived from the password if empty
DASHBOARD_SESSION_DAYS=14
ALLOW_SIGNUP=true                             # admin's "Add user" action inside the dashboard
ASSISTANT_WHATSAPP_NUMBER=918608853308        # SAISH's WhatsApp number shown in the Add-user dialog
```

**Multiple users.** Accounts live in the `users` table: `username` (unique, case-insensitive on
sign-in), `password_hash` (PBKDF2-SHA256), and `wa_id` — the person's own WhatsApp number.
- The owner's `.env` credentials bootstrap the owner's row (the one with `wa_id =
  DASHBOARD_WA_ID`) on first sign-in; after that the hash on the row is authoritative.
- **Only the admin can create accounts, and only from inside the signed-in admin dashboard.**
  The public sign-in screen has no "Create account" link or form. Sign in as the admin
  (username `Sachin` — `DASHBOARD_USERNAME`), then click **Add user** in the left sidebar.
  The dialog asks for the new person's name, username, WhatsApp number and password and calls
  `POST /api/auth/register` with `{name, username, whatsapp_number, password}`. The admin stays
  signed in — the new account is not signed in for them — and can create several in a row.
  The WhatsApp number accepts `+91 98765 43210`, `919876543210` or a bare 10-digit Indian
  number, which is normalised to `919876543210`. Usernames are 3–32 chars
  (`A-Z a-z 0-9 . _ -`), passwords at least 8 chars. If that number already chatted with SAISH
  before being added, the existing row is *claimed* so the chat, streak and expenses carry over.
- Each signed-in account sees only its own lessons, reminders, expenses, vocabulary, mistakes
  and chat; the dashboard resolves the account from the session cookie on every request.
- The WhatsApp number can be changed later in **Settings → Your WhatsApp number** (or via
  `PATCH /api/profile` with `{"whatsapp_number": "..."}`). Numbers are unique across accounts,
  and the owner's number is reserved so an added account can never claim the owner's row.
- `ALLOW_SIGNUP=false` hides the **Add user** button and makes `POST /api/auth/register` return
  403. `POST /api/auth/register` also returns 403 unless the request carries a signed-in admin
  session (username matching `DASHBOARD_USERNAME`, default `Sachin`), so a signed-out visitor or
  an ordinary signed-in user cannot create accounts. The username `Sachin` is reserved.
- `GET /api/auth/me` and `GET /api/state` report `is_admin` and a `signup_enabled` that is true
  only inside the admin's session.

**Auth endpoints:** `GET /api/auth/me` (whether you're signed in + which methods are on),
`POST /api/auth/login`, `POST /api/auth/register` (admin-only, 201, creates the account without
changing the admin's session), `POST /api/auth/logout`.

- `DASHBOARD_PASSWORD` (plain) also works for a quick local setup; `DASHBOARD_PASSWORD_HASH`
  wins when both are set. Changing the password or `DASHBOARD_SESSION_SECRET` signs everyone out.
- Failed logins are throttled per client IP (8 failures per 10 minutes → HTTP 429).
- `DASHBOARD_TOKEN` remains available as a shared secret for scripts / API clients:
  `X-Dashboard-Token: <token>` header or `?token=<token>`, or open
  `http://host:8000/?token=<token>` once (stored in `localStorage`, stripped from the URL).
  Requests authenticated by the shared token act as the **owner** account (`DASHBOARD_WA_ID`),
  never as a signed-in visitor's account. Audio URLs get `?token=` appended too when a token is
  configured. Either a valid session cookie or the token unlocks `/api`.
- `/`, `/api/auth/*`, `/webhook`, `/health` and `/docs` are not behind the login; the webhook
  has its own signature check.

> Upgrading an existing database: add `username VARCHAR(40) NULL` (unique) and
> `password_hash VARCHAR(255) NULL` to `users` (the owner row is filled from `.env` on the
> owner's first sign-in), e.g.
> `ALTER TABLE users ADD COLUMN username VARCHAR(40) NULL, ADD COLUMN password_hash VARCHAR(255) NULL;`
> followed by `ALTER TABLE users ADD UNIQUE INDEX ix_users_username (username);`.

---

## Going live

### 1. AI + voice (Gemini, OpenAI or any compatible API)

**Google Gemini** (chat + voice notes + spoken replies):

```dotenv
LLM_API_KEY=AIza...                              # Google AI Studio API key
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-2.5-flash
STT_MODEL=gemini-2.5-flash                       # Gemini transcribes audio via chat
TTS_MODEL=gemini-3.8-flash-lite-tts
TTS_VOICE=Kore
```

**OpenAI / other OpenAI-compatible APIs**:

```dotenv
LLM_API_KEY=sk-...
LLM_BASE_URL=https://api.openai.com/v1     # or Groq / OpenRouter / Together / local Ollama/vLLM
LLM_MODEL=gpt-4o-mini
STT_MODEL=whisper-1
TTS_MODEL=gpt-4o-mini-tts
TTS_VOICE=nova
```

Set in `.env` and restart. Deterministic rule-based parsers always run first; the LLM is the
fallback for free-form sentences and for grading open answers / conversation, keeping replies
fast and predictable.

- **Gemini voice notes** are converted to WAV with `ffmpeg` and transcribed through Gemini's
  audio input; **Gemini voice replies** use Gemini's native TTS and are converted to MP3/OGG.
- **OpenAI voice notes** use `/audio/transcriptions` (Whisper-compatible); **voice replies**
  use `/audio/speech` (mp3). All replies are converted to **OGG/Opus** so WhatsApp shows them as
  voice notes — `ffmpeg` must be on `PATH`.
- No key? SAISH still works fully in demo mode.

### 2. WhatsApp Cloud API

1. Create a Meta app with the **WhatsApp** product, note the **Phone number ID** and generate
   an access token (test number is fine to start). Also copy the **App secret**.
2. Fill `.env`:

   ```dotenv
   WHATSAPP_TOKEN=...
   WHATSAPP_PHONE_NUMBER_ID=...
   WHATSAPP_APP_SECRET=...
   WHATSAPP_VERIFY_TOKEN=some-long-random-string
   DASHBOARD_WA_ID=91XXXXXXXXXX        # your own WhatsApp number, digits only
   ```

3. Expose your machine: `ngrok http 8000` (or deploy the app behind HTTPS).
4. In Meta → WhatsApp → Configuration → Webhook:
   - Callback URL: `https://<your-public-host>/webhook`
   - Verify token: the same value as `WHATSAPP_VERIFY_TOKEN`
   - Subscribe to the **messages** field.
5. Restart SAISH and check `GET /health` → `"whatsapp": true`. Message the WhatsApp number;
   `GET /webhook` answers Meta's verification handshake, `POST /webhook` checks the
   `X-Hub-Signature-256` HMAC-SHA256 over the raw body, returns `200` immediately and handles
   each message in a background task. Duplicate deliveries are ignored (in-memory guard plus
   a unique `wa_message_id` in the database).

**24-hour window caveat:** WhatsApp only allows free-form text/audio replies within 24 hours of
the user's last message. Reminders and the evening summary are proactive, so outside that
window they need an approved template. Set `WHATSAPP_REMINDER_TEMPLATE` to your approved
template name; when it is empty, SAISH falls back to a normal text message (delivered only if
the window is still open, otherwise logged/persisted).

**Live voice notes:** incoming audio is downloaded via the Graph media API, saved under
`data/audio/in`, transcribed, logged as the inbound message text and processed by the same
brain. If transcription isn't available the user gets a short "type it instead" reply.

### 3. Docker deployment (production)

`docker-compose.yml` runs three services on one host:

| Service | Image / build | Role |
| --- | --- | --- |
| `db` | `mysql:8.0` | MySQL on `127.0.0.1:3307` (docker volume `mysql_data`), health-checked |
| `app` | `Dockerfile` (`python:3.11-slim` + `ffmpeg`) | FastAPI + built dashboard on `127.0.0.1:8000` (host network), non-root user, `HEALTHCHECK` on `/health`; data volume `app_data` → `/app/data` |
| `caddy` | `caddy:2-alpine` | Automatic HTTPS reverse proxy (`Caddyfile`), port 80/443, host network |

```bash
# On a server with Docker + Compose (IPv6-only works: set SAISH_DOMAIN to an AAAA record or sslip.io)
cp .env.example .env     # fill in secrets: MYSQL_PASSWORD / MYSQL_ROOT_PASSWORD, WhatsApp, dashboard, LLM
# SAISH_DOMAIN=2602-ffd5-734-1--a.sslip.io   → free wildcard DNS for an IPv6 address
docker compose up -d --build
docker compose ps        # db + app healthy, caddy running
curl -s http://127.0.0.1:8000/health
```

- `app` uses `DATABASE_URL=mysql+aiomysql://saish:${MYSQL_PASSWORD}@127.0.0.1:3307/saish?charset=utf8mb4`.
- Caddy requests the TLS certificate automatically and proxies `/webhook`, `/api`, `/` to the app.
- Meta's webhook callback URL is `https://<SAISH_DOMAIN>/webhook` with the same
  `WHATSAPP_VERIFY_TOKEN`.
- Update: sync changed files (or `git pull`) under `/opt/saish`, then
  `docker compose up -d --build app`.
- Upgrade note for existing volumes: `Base.metadata.create_all` only creates missing tables, not
  new columns. Add them once, e.g.
  `ALTER TABLE users ADD COLUMN native_language VARCHAR(20) DEFAULT 'english';`
  and `ALTER TABLE plans ADD COLUMN report JSON;` (or reset the dev volumes with
  `docker compose down -v` on a fresh install). Legacy `gems` and `badges` columns from
  earlier builds are no longer used and can be dropped:
  `ALTER TABLE users DROP COLUMN gems, DROP COLUMN badges;`

---

## Project structure

```
app/
  main.py              FastAPI app factory, lifespan (DB init, scheduler task), static dashboard, /health
  config.py            Pydantic settings (.env)
  database.py          Async engine/session factory, init_db
  models.py            SQLAlchemy 2 models: users, plans, plan_items, vocab_items, mistakes,
                       expenses, tasks, messages, scheduled_logs
  brain.py             The conversation brain: onboarding, settings, lesson flow, roleplay, expenses,
                       tasks, grammar tutor, pending-question context, LLM fallback
  scheduler.py         Background loop: task reminders, daily lesson drops, evening summaries (idempotent)
  notifier.py          Persists outbound messages, sends via WhatsApp, optional TTS voice note
  whatsapp.py          Cloud API client, webhook parsing, signature verification
  timeutil.py          UTC helpers, timezone conversion, money/date formatting (₹, Indian grouping)
  services/
    parser.py          Rule-based intent/date/amount/category/time parsing
    english.py         Curriculum delivery, SuperFluency 7-step plan, grading, streak, SRS, report
    roleplay.py        Real-life roleplay sessions: turns, grading, hints, completion
    expenses.py        Expense CRUD, category totals, period summaries
    tasks.py           Task CRUD, recurrence, due reminders, formatting
    summary.py         Daily "your day, wrapped" summary
    tanglish.py        Thanglish (Tamil in Latin script) → English normalisation
    users.py           Get-or-create user
  ai/
    curriculum.py      Lesson bank (10 × 3 levels), vocabulary, examples
    scenarios.py       10 roleplay scenarios (café, shopping, interview, doctor, …)
    native.py          Native-language labels + translation banks (12 languages)
    grammar_rules.py   Heuristic grammar checker + explanations (demo mode)
    tutor.py           Chat tutor orchestration (rules first, LLM when live)
    llm.py             OpenAI-compatible client (chat, Whisper transcription, TTS) + endpoint cooldowns
    speech.py          STT/TTS availability, ffmpeg mp3 → ogg/opus conversion
  routers/
    webhook.py         GET /webhook verify, POST /webhook (HMAC, dedupe, background processing)
    api.py             Dashboard JSON API under /api
  static/              Built React bundle (app/static/app), favicon, landing assets
frontend/              React 19 + Vite 8 source (plain JSX, homemade hash router, api.js, styles.css)
scripts/
  mysql_dev.ps1        Project-owned local MySQL 8 (port 3307): init | start | stop | restart | status | reset
  seed_demo.py         Believable demo history for the dashboard account
tests/                 pytest suite (see below)
data/                  Runtime data: MySQL files, audio/in, audio/out (git-ignored)
Dockerfile             Production image (python:3.11-slim, ffmpeg, non-root)
docker-compose.yml     db + app + caddy stack
Caddyfile              Automatic-HTTPS reverse proxy for {$SAISH_DOMAIN}
```

### How a message flows

1. **WhatsApp**: Meta → `POST /webhook` (signature checked) → `BackgroundTasks` →
   `webhook._process_event`: store inbound message, transcribe voice if needed →
   `Brain.handle_text` → persist outbound replies → send via `WhatsAppClient` (text or
   TTS voice note).
2. **Dashboard chat**: `POST /api/chat/send` (or `/api/chat/voice` for an uploaded recording) →
   the same `Brain.handle_text` → replies stored and returned, **never pushed to WhatsApp**
   (`deliver=False`). Optional `voice: true` asks for a spoken reply (TTS audio URL when live,
   browser speech synthesis otherwise).
3. The **scheduler** ticks every `SCHEDULER_INTERVAL` seconds and sends anything that is due
   (task reminders, lesson drops at `lesson_time`, summary at `summary_time`); a
   `scheduled_logs` table keeps each job idempotent per user per day / task occurrence.

### Dashboard API (under `/api`)

`GET /state` · `PATCH /profile` (name, level, native_language, voice_replies, quiet,
lesson_time, summary_time, timezone, whatsapp_number) · `GET /overview` · `GET /progress` ·
`POST /mistakes/{id}/resolve` ·
`POST /mistakes/{id}/reopen` · `GET /expenses?period=...&category=...` · `POST /expenses` ·
`DELETE /expenses/{id}` · `GET /tasks` · `POST /tasks` · `PATCH /tasks/{id}` ·
`POST /tasks/{id}/complete` · `DELETE /tasks/{id}` · `GET /chat?limit=...` ·
`POST /chat/send` · `POST /chat/voice` · `DELETE /chat` · `GET /audio/{in|out}/{filename}`.
Interactive docs: `http://127.0.0.1:8000/docs`.

### Data conventions

- Money is stored as **integer paise** (₹1 = 100 paise) and formatted with Indian digit grouping.
- Timestamps are UTC-aware; `DATETIME` columns come back naive from MySQL and are normalised
  with `ensure_utc`. "Today", expense days, lesson plan days and SRS due dates are computed in
  the user's timezone (default `Asia/Kolkata`).
- JSON columns (`users.context`, `plan_items.payload`, …) must be reassigned after mutation so
  SQLAlchemy detects the change.
- Services `flush()`; callers `commit()`.

---

## Tests

```powershell
# MySQL (127.0.0.1:3307) must be running — the suite recreates the `saish_test` schema itself
powershell -ExecutionPolicy Bypass -File .\scripts\mysql_dev.ps1 start
$env:PYTHONIOENCODING="utf-8"
python -m pytest -q
```

Last full run: **501 passed** (~98 s).

| File | Covers |
| --- | --- |
| `tests/test_parser.py` | Dates, amounts (₹, k / lakh, words), categories, levels, periods, recurrence, delete-last/undo detection |
| `tests/test_grammar_tutor.py` | Heuristic grammar checker, corrections and explanations, tutor flow, small talk, unknown fragments |
| `tests/test_llm_cooldown.py` | LLM endpoint cooldown on 401/402/403/429 and SpeechService degraded flags |
| `tests/test_llm_gemini.py` | Gemini chat audio STT, native TTS request/response handling, model + voice defaults |
| `tests/test_expenses.py` | Expense service: categories, totals, period summaries, formatting |
| `tests/test_tasks.py` | Task CRUD, recurrence, due reminder selection, labels |
| `tests/test_english.py` | Curriculum, plans, grading, streak, SRS vocabulary, mistakes, progress |
| `tests/test_scheduler_summary.py` | Reminder/lesson/summary ticks, idempotency, daily summary text, mute/quiet |
| `tests/test_supernova.py` | SuperFluency 7-step plan and grading, SRS ladder, speaking report, native languages, roleplay flows + dashboard parity |
| `tests/test_brain.py` | Demo-mode routing: onboarding, menu, settings, lesson flow, expenses, tasks, grammar, roleplay escapes, mute, unknown fragments |
| `tests/test_tanglish.py` | Thanglish → English normalisation + end-to-end Tanglish chat, expenses, reminders, lesson controls, settings, and untouched English paths |
| `tests/test_api.py` | Dashboard API: profile (incl. quiet), overview, expenses, tasks, progress, chat send/history/clear (chat never pushes to WhatsApp), voice upload + audio serving, `DASHBOARD_TOKEN` |
| `tests/test_auth.py` | Password hashing, admin-only account creation/claim/isolation, per-account session cookies, login/logout/me endpoints, login throttling, cookie flags, token coexistence, WhatsApp-number updates |
| `tests/test_webhook.py` | Webhook verification handshake, HMAC signatures, bad JSON, dedupe, text/voice/unsupported/interactive messages, stubbed live download + STT |

Test setup (`tests/conftest.py`): the `saish_test` schema is dropped/recreated per session and
emptied before every test; the app under test uses demo-mode settings, a temp data directory and
a blank TTS/LLM config, so no network calls happen. Because MySQL defaults to REPEATABLE READ,
tests call `await db.rollback()` before re-reading rows written by other sessions (API,
scheduler, webhook).

---

## Design notes

The dashboard follows a **"ruled page"** look: warm paper (`#F2F4EE`), ink navy (`#16233F`),
blue notebook rules (`#D9E3F2`), leaf green for progress (`#159A55`), red-pen for corrections
(`#D14343`), highlighter yellow for emphasis, and a WhatsApp-green bubble (`#D6F5CF`) for the
chat thread. Typography is **Fraunces** (display) + **Karla** (body), bundled locally in
`frontend/src/assets/fonts/` so the dashboard works offline.

**Windows note:** this machine's path contains `&`, which breaks npm's default `cmd.exe` script
shell. `frontend/.npmrc` sets `script-shell=powershell.exe` to work around it; always build
with `npm run build` from inside `frontend/`. The backend and tests don't depend on this.

---

## Roadmap / known limitations

- **WhatsApp Calling API** (real-time WhatsApp voice calls) is not implemented. "Real-time
  voice" today means turn-based WhatsApp voice notes plus the dashboard's voice chat / call
  mode (browser speech recognition + TTS playback).
- Proactive WhatsApp messages outside the 24-hour customer-service window require an approved
  template (`WHATSAPP_REMINDER_TEMPLATE`).
- Demo mode intentionally uses rule-based parsers, a heuristic grammar checker and the built-in
  lesson bank; nuanced conversation grading needs `LLM_API_KEY`.
- Live WhatsApp/LLM/TTS paths are covered with stubbed clients in tests, not against real Meta
  or OpenAI endpoints in CI.
- When the LLM provider returns quota/auth errors (401/402/403/429), that endpoint is paused
  with a backoff (honouring `Retry-After`) and the deterministic fallback engine answers; voice
  notes during an STT pause get a clear "transcription temporarily unavailable — please type"
  message instead of a misleading "couldn't make out the words".
- Scheduled lesson drops and evening summaries can be paused per user with `mute`/`unmute`
  (or **Settings → Daily messages** in the dashboard); ad-hoc reminders still fire.
