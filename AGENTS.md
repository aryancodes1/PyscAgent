# Mira, a stress buster

A voice-first AI stress buster that talks like a friend and quietly uses psychology methods. It is shown as a stress buster, never as a psychologist or therapy. Next.js in the browser, a Python backend that talks to Groq and Deepgram, MongoDB Atlas for accounts, encrypted history and the library.

## Where things live

| Folder | What it holds |
|---|---|
| `backend/` | API, live conversation, memory, prompts, storage. Contract: [backend/CONTEXT.md](backend/CONTEXT.md) |
| `backend/app/prompts/` | everything the agent is told, as plain markdown |
| `frontend/` | pages, microphone, playback. Contract: [frontend/CONTEXT.md](frontend/CONTEXT.md) |
| [README.md](README.md) | setup, running, limits and privacy, for people |

## Where to go

| To change | Open |
|---|---|
| personality or conversation style | `backend/app/prompts/persona.md` |
| psychology methods | `backend/app/prompts/methods.md` |
| crisis behaviour | `backend/app/safety.py`, `backend/app/prompts/{safety_policy,concern,crisis}.md`, `backend/app/helplines.py` |
| input guardrails, limits | `backend/app/guard.py`, `backend/app/prompts/{safety_policy,misuse}.md` |
| turn-taking, interrupting, latency | `backend/app/conversation.py` |
| memory, summarising, what goes in a request | `backend/app/memory.py`, `backend/app/prompts/{reflect,compact}.md` |
| mood diary, Today plans, history | `backend/app/journal.py`, `backend/app/prompts/{reflect,overview,today}.md` |
| psychology library | `backend/app/ingest.py` (sources), `backend/app/knowledge.py` (search) |
| login, sign-up codes | `backend/app/auth.py`, `backend/app/mail.py` |
| which pages are shown | `frontend/lib/pages.ts` (Today is hidden for now, not removed) |
| what is stored, encryption | `backend/app/store.py`, `backend/app/crypto.py` |
| models, voice, timing defaults | `backend/app/config.py` |
| hosting | `render.yaml` (backend), Vercel with root `frontend/`; steps in [README.md](README.md) |
| look and wording | `frontend/app/`, `frontend/components/` |

## Rules

- Keys stay in `backend/.env`. Nothing secret goes in the frontend. Never replace an existing `ENCRYPTION_KEY`.
- Anything a person says or writes is stored encrypted, through `Store`. Conversations are stored only while `remember` is on.
- Library sources must be free to reuse, with the licence noted in `SOURCES`.
- A change to safety needs a test in `backend/tests/`. After changing `persona.md` or `reflect.md`, also run `python -m tests.live_wording` from `backend/`.
- No Docker: the database is Atlas.
