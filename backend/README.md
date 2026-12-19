# KhetKosh Voice Agent

A FastAPI service for farmer registration and browser-based, real-time voice conversations with Gemini Live. Supabase PostgreSQL is the only supported application database; SQLite is not used as a fallback. Follow the repository-root [Supabase setup guide](../SUPABASE_SETUP.md) to create a project, configure secrets, run migrations, and test registration and voice intake.

## Architecture

- `app/main.py`: standalone FastAPI app, CORS allowlist, health endpoint.
- `app/voice_agent/router.py`: authenticated session WebSockets, call/session endpoints, history protection and signed provider webhook.
- `app/voice_agent/service.py`: microphone stream bridge, Gemini Live audio forwarding, transcript events and validated summary tool handling.
- `app/voice_agent/gemini_service.py`: Google GenAI SDK configuration for native audio Live API.
- `app/voice_agent/conversation.py`: assistant instructions and per-call state.
- `app/db.py`, `app/models.py`: PostgreSQL-only SQLAlchemy engine, application schema and RLS transaction context.
- `app/registration.py`, `app/auth.py`, `app/auth_router.py`: farmer registration, password hashing, access tokens and voice-intake persistence.
- `migrations/`: Alembic schema migration and PostgreSQL row-level security policies.
- `app/voice_agent/database.py`: PostgreSQL persistence adapter for call metadata, consented transcripts, confirmed details and provider events.
- `app/telephony/exotel.py`: Exotel AgentStream bidirectional PCM bridge and authenticated callback normalization.

The browser requests microphone permission, converts captured audio to mono 16 kHz PCM and streams it over an authenticated WebSocket. Gemini Live returns generated 24 kHz PCM audio and live speech transcripts. Transcript text is stored only when the farmer opts in before the call. Farmer details are saved only after the assistant reads them back, obtains explicit consent/confirmation, and the farmer presses **Confirm & Save**. Raw audio is not stored. Details and call history are private; call history requires `VOICE_ADMIN_TOKEN`.

## Requirements and startup (Windows PowerShell)

1. Install Python 3.11 or newer and create a Supabase project. Follow [Supabase setup](../SUPABASE_SETUP.md) to obtain the PostgreSQL connection URI.
2. From the repository root, create a virtual environment and install dependencies:

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r backend\requirements.txt
   ```

3. Copy `.env.example` to `.env`. Set `DATABASE_URL` to the Supabase PostgreSQL URI and `SECRET_KEY` to a random value of at least 32 characters. Set `GEMINI_API_KEY` for voice calls. `.env` is ignored by git.
4. Apply the database schema from the repository root:

   ```powershell
   alembic -c backend\alembic.ini upgrade head
   ```

5. From the root, run:

   ```powershell
   uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
   ```

   Swagger is at `http://127.0.0.1:8000/docs`; health is at `/health`.
6. Serve the repository root using a static server, e.g. VS Code Live Server on port 5500, or `py -m http.server 5500`. Open `http://127.0.0.1:5500` (or the Live Server URL). Add that exact origin to `VOICE_ALLOWED_ORIGINS` and restart FastAPI if it differs from the defaults.

`GEMINI_API_KEY` is a backend-only secret from Google AI Studio: https://aistudio.google.com/app/apikey . Do not place it in HTML, JavaScript, or a public hosting environment. The selected default is `gemini-2.5-flash-native-audio-preview-12-2025`; verify model availability for the account/project, and set `GEMINI_LIVE_MODEL` to a currently enabled Live API model if Google changes availability. Live API quotas, billing and regional availability apply.

## Browser demo test

- Use a current Chrome, Edge, or Firefox over `localhost` or HTTPS (microphone APIs are blocked on ordinary insecure origins).
- Choose an opening language hint. The assistant still asks the farmer to select Hindi, Marathi or English at the beginning.
- Transcript storage is optional and off by default. Check the consent box only if retention is desired. Start the call, allow microphone access, speak, and listen for generated speech. Verify connection/microphone state, duration, transcript and speaking indicator.
- Test each language in separate calls. Share farmer details naturally. The assistant should clarify missing information, read the collected details back, obtain explicit consent, and display a review card. Press **Confirm & Save** only after the read-back is correct. A failed save shows an error and does not silently discard/relabel it as saved.
- End the call. A call record is written to Supabase PostgreSQL; transcript text is retained only for calls with transcript consent. No SQLite fallback is configured.
- Protected history: `GET /api/voice/history` with `Authorization: Bearer <VOICE_ADMIN_TOKEN>`.

The earlier voice prototype was checked against local SQLite, but that is not validation of the current PostgreSQL implementation. The current Supabase connection, migration, registration round-trip, voice intake round-trip, browser microphone, live Gemini audio, language quality, and real Exotel call remain unverified until configured credentials and provider accounts are available.

## API summary

- `POST /api/voice/sessions` — create session; returns one-time session bearer and WebSocket path.
- `WS /api/voice/sessions/{session_id}/stream` — authenticate with first JSON message `{ "type": "auth", "token": "..." }`; streams PCM audio/transcript/review events.
- `POST /api/voice/sessions/{session_id}/confirmed` — save the exact assistant-prepared summary only after explicit UI confirmation; requires the session bearer.
- `POST /api/voice/sessions/{session_id}/end` — finalize metadata and consented transcript; requires the session bearer.
- `GET /api/voice/history?limit=50` — admin bearer required.
- `POST /api/voice/telephony/incoming` — signed-provider event receiver only; requires `TELEPHONY_WEBHOOK_SECRET` and HMAC-SHA256 hex in `X-Khetkosh-Signature`.
- `WS /api/voice/telephony/exotel/stream` — Exotel bidirectional stream; requires Basic Auth and 24 kHz AgentStream configuration.
- `POST /api/voice/telephony/exotel/events` — Exotel event callback; requires Basic Auth.

Use HTTPS/WSS, a reverse proxy with request/audio limits, rate limiting, retention/deletion policy, access controls and monitoring before public deployment. The in-memory session manager is single-process; run one worker or migrate sessions to a shared store before scaling. Admin tokens are static shared secrets and should be replaced with the platform's real role-based authentication when it exists. Configure narrow origins only.

## Telephone integration status

**Provider selected: Exotel AgentStream / ExoML.** The current Exotel developer docs describe inbound ExoPhone voice routing, a bidirectional Voicebot/Stream WebSocket, 16-bit mono PCM, `connected`/`start`/`media`/`dtmf`/`stop` events, and outbound media messages. References: [Programmable Voice](https://developer.exotel.com/docs/voice), [ExoML](https://developer.exotel.com/docs/exoml/overview), [AgentStream](https://developer.exotel.com/docs/agentstream/overview), [WebSocket protocol](https://developer.exotel.com/docs/agentstream/websocket-protocol), [Exotel event endpoint](https://developer.exotel.com/docs/exoml/event-endpoint), and [ExoPhones](https://developer.exotel.com/docs/exophones/overview). Exotel's docs list voice-capable virtual numbers and inbound call-flow assignment, but the availability/approval of a number for this particular account and location must be confirmed with Exotel. This does not assume Twilio has an Indian local number.

Implemented provider endpoints:

- `WS /api/voice/telephony/exotel/stream`: Basic-authenticated Exotel AgentStream bridge. It accepts a bidirectional 24 kHz mono PCM stream, forwards caller audio to Gemini Live, sends generated audio back in 100 ms chunks, passes DTMF, responds to stop/disconnect, and records consented text transcripts and call metadata. Phone calls explicitly ask about transcript consent and save farmer details only after verbal read-back, explicit confirmation and contact consent.
- `POST /api/voice/telephony/exotel/events`: authenticated JSON event receiver storing Exotel call lifecycle event identifiers and metadata. Configure optional Basic Auth on Exotel's event endpoint.
- `POST /api/voice/telephony/incoming`: separate generic HMAC-SHA256 adapter scaffold; Exotel should use its documented Basic-auth event callback instead.

To configure after receiving an Exotel account and an approved voice-capable ExoPhone: set `TELEPHONY_STREAM_USER` and `TELEPHONY_STREAM_PASSWORD` to long random values; configure Basic Auth for the Exotel event endpoint; attach the HTTPS events URL `https://<your-domain>/api/voice/telephony/exotel/events` to the inbound call flow; add an Exotel Voicebot/bidirectional Stream applet pointing to `wss://<user>:<password>@<your-domain>/api/voice/telephony/exotel/stream?sample-rate=24000`; and test the actual inbound call, caller audio, generated audio, DTMF, disconnect, language and consent with that approved number. Exotel documents Basic Auth on Voicebot URLs and sends the credentials as an Authorization header; keep URL configuration private. The backend rejects unconfigured credentials and enforces a 24 kHz stream. Never use public `ws://` in production.

The provider transport bridge and provider callback adapter are implemented, but no Exotel account/API credentials/ExoPhone were available to test a real call. Provider-account approval, number allocation, KYC/regulatory conditions, call-flow configuration and actual carrier testing remain prerequisites. The generic HMAC endpoint does not substitute for provider authentication. Raw call audio is not recorded by this code.

## Database and registration

Supabase PostgreSQL is the required primary database. The Alembic migration creates users, farmers, agents, industries, residue types/listings, industry requirements, orders/items, pickups, vehicles, payments, farmer passes, calls/transcripts, notifications, and telephony events. It enables and forces row-level security with policies driven by transaction-local identity settings; database credentials stay server-side and the browser accesses data only through FastAPI.

Farmer sign-up is available at `POST /api/auth/register/farmer`; sign-in is `POST /api/auth/login`, and `GET /api/auth/me` validates the bearer token. Passwords are Argon2-hashed. Voice listings are created only after the farmer confirms the read-back and consents to saving. Intake matches an existing farmer using normalized mobile when possible; otherwise it creates a pending-verification farmer profile and listing. The complete setup, request example, RLS explanation and database verification queries are in [Supabase setup](../SUPABASE_SETUP.md).

The ignored legacy file `data/khetkosh_voice.sqlite3` is not read or written by the current application and is retained as a private archive. It is not automatically imported into Supabase.

The existing HTML references `script.js`, which was absent in the repository at inspection time; this voice feature is loaded independently from `voice-agent.js` and does not overwrite that reference or other page sections.
