# Backend: contract

**Reads:** `backend/.env` (names in `.env.example`), prompts in `app/prompts/`.
**Does:** accounts, Today and progress API, and one `Conversation` per WebSocket.
**Writes:** MongoDB collections `users`, `signups` (sign-ups waiting for their emailed code, 10 minutes), `sessions`, `conversations`, `messages`, `memories`, `days` (personal parts encrypted) and `knowledge` (public passages). The embedding model is kept in `.models/`.

## One turn

1. Once per conversation: load memories and recent summaries. Coming back within 30 minutes carries on the last conversation.
2. Browser sends 80 ms frames of 16 kHz audio. `Listener` passes them to Deepgram Flux, which decides when the person has finished.
3. On `EndOfTurn`, the reply and a risk check start together. Nothing is heard until the check is back (2.5 s at most, then keywords decide).
4. If the check finds risk, the first draft is thrown away and a new one is written with the `concern` or `crisis` prompt. Helplines go to the screen for a crisis.
5. Reply text streams to the browser and to `Speaker`, which streams 24 kHz audio back.

## Signing up

`POST /api/signup` emails a 6-digit code and returns a ticket. `POST /api/signup/verify` with both makes the account. The ticket ties a code to the browser that asked, allows 5 tries and works once. For an address that already has an account, the answer looks the same and the email says so.

## Memory

- **Request order** (`Memory.build`): fixed prompt, person, notes, history, then what changes each turn. Groq reuses an unchanged beginning, so keep that order.
- **Recall:** what was just said is turned into a vector and matched with library passages and older memories.
- **Compaction:** at 85% of `LLM.budget`, the oldest messages are folded into running notes. The budget is `CONTEXT_LIMIT`, or 55% of the account's tokens per minute if that is lower. Messages stay in MongoDB.
- **Reflection:** when a conversation ends, the model writes its title, summary, themes and up to 5 memories. Near-duplicates replace the old memory. If it was missed, the next conversation catches up.
- **Groq limits:** a model that returns 429 rests, and the next in `CHAT_MODELS` or `SAFETY_MODELS` takes over.

## Turn-taking

- Real words while the agent talks: it stops, and its memory of that reply is cut to about what was heard.
- "Mm-hmm" and similar: its voice drops, then carries on. After it has finished, the same word counts as an answer.
- Interrupting closes the speech socket and opens a new one, so old audio can't arrive late.
- If speech recognition drops, audio is held for about 5 seconds while it reconnects.
- A risk check on a finished turn always runs to the end, even if the reply is interrupted.

## WebSocket `/ws/talk`

| From the browser | Meaning |
|---|---|
| `{type:"start", ticket, voice, tz, topic}` | first message; the ticket is from `POST /api/talk` and lasts a minute |
| binary | microphone audio |
| `text` `{text}` | typed message |
| `voice` `{on}` | turn voice on or off |
| `played` `{turn}` | reply finished playing |
| `heard` `{turn, ms}` | reply was cut off after this much |
| `hush` / `end` | stop speaking / finish |

| To the browser | Meaning |
|---|---|
| `history` `{lines}` | earlier lines of a resumed conversation |
| `ready` `{agent}`, `voice` `{on}` | state |
| `user_partial`, `user_final` `{text}` | what was heard |
| `assistant_start` `{turn}`, `assistant_delta` `{text}`, `assistant_done` | reply text |
| `audio_start` `{turn}`, binary, `audio_end` `{turn}` | reply audio |
| `duck` `{on}`, `interrupt` | lower the voice / stop it |
| `crisis` `{helplines}`, `notice` `{code}` | show help / show a problem |

Close codes: 4400 bad start, 4401 not logged in, 4503 no Groq key or no database.

## Check

`.venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest` against a local MongoDB, or set `TEST_MONGODB_URI`; without one the app tests are skipped. They use and drop a database called `psychology_agent_test`. `tests/fakes.py` stands in for Groq and Deepgram. `python -m tests.live` checks the real services.
