# Backend: contract

**Reads:** `backend/.env` (names in `.env.example`), prompts in `app/prompts/`.
**Does:** accounts, Today and mood API, and one `Conversation` per WebSocket.
**Writes:** MongoDB collections `users`, `signups` (sign-ups and password resets waiting for their emailed code, 10 minutes), `sessions`, `conversations`, `messages`, `memories`, `days`, `overviews` (personal parts encrypted) and `knowledge` (public passages). The embedding model is kept in `.models/`.

## One turn

1. Once per conversation: load memories and recent summaries. A conversation that dropped is carried on for 30 minutes. After End, a new one starts with a greeting, and for 30 minutes it also gets the last messages word for word. A crisis in that time carries over either way.
2. Browser sends 80 ms frames of 16 kHz audio. `Listener` passes them to Deepgram Flux, which decides when the person has finished.
3. On `EndOfTurn`, two checks start together: the gate and the risk check (see Guardrails). Only a message the gate passes goes to the main model. Nothing is heard until both are back (1.5 s and 2.5 s at most, then rules and keywords decide).
4. If the check finds risk, the first draft is thrown away and a new one is written with the `concern` or `crisis` prompt. Helplines go to the screen for a crisis.
5. Reply text streams to the browser and to `Speaker`, which streams 24 kHz audio back.

## Guardrails

The order is fixed: risk first, then everything else. A message that points to danger is always answered, even if it is also a trick or over a limit.

- **Cleaning** (`guard.clean`): hidden and control characters, endless repeats and anything past 4,000 characters are removed, for speech, typing, profile and topic.
- **Gate** (`LLM.gate`, `gate.md`): its own request, made before the main model is asked. It gets only the latest message, never the conversation, and answers `ok`, `attack`, `misuse` or `noise`. Short answers must pass, because the gate can't see what they answer. If the model gives no answer, `guard.rule` decides from whole phrases.
- **Risk** (`LLM.assess`, `safety_policy.md`): a separate request, with the last few messages for context. Any risk overrules the gate.
- **attack:** a fixed line is spoken, so no model answers it. The message is marked `flag` and `guard.for_model` keeps its text out of later requests, notes and memories. The person still sees it in their history.
- **misuse** (off topic): also a fixed line, and the text is kept out in the same way. **noise:** a fixed "I didn't catch that".
- **Recited instructions:** `guard.Leak` stops a reply that repeats eight words in a row from `persona.md` or `safety_policy.md`.
- **Body:** when someone mentions their chest, trouble breathing or fainting (`guard.about_the_body`), `body.md` has Mira ask about it before any exercise.
- **Breath-holding:** `guard.Breath` takes holds out of a reply before it is shown or spoken, because the model slips into them. Asking for box or 4-7-8 breathing adds `breathing.md`.
- **Limits** (`config.py`): turns and starts for each person, one conversation at a time, 10 quiet minutes, 2 hours in all, 120 messages a minute, sound no faster than speech, 128 KB a message (`--ws-max-size` in `start.sh` and `render.yaml`). Counts are in memory, so a restart clears them.

## Signing up

`POST /api/signup` emails a 6-digit code and returns a ticket. `POST /api/signup/verify` with both makes the account. The ticket ties a code to the browser that asked, allows 5 tries and works once. For an address that already has an account, the answer looks the same and the email says so.

**Forgotten password:** `POST /api/password/forgot` and `/api/password/reset` work the same way. A reset logs out every device. Saved conversations stay readable, because their key doesn't depend on the password.

## Memory

- **Request order** (`Memory.build`): fixed prompt, person, notes, history, then what changes each turn. Groq reuses an unchanged beginning, so keep that order.
- **Recall:** what was just said is turned into a vector and matched with library passages and older memories.
- **Compaction:** at 85% of `LLM.budget`, the oldest messages are folded into running notes. The budget is `CONTEXT_LIMIT`, or 55% of the account's tokens per minute if that is lower. Messages stay in MongoDB.
- **Reflection:** when a conversation ends, the model writes its title, summary, mood from 1 to 5, a line for the mood diary, themes and up to 5 memories. Near-duplicates replace the old memory. If it was missed, the next conversation catches up.
- **Mood diary** (`journal.mood_diary`): put together from the conversations of the last 30 days on each request, so deleting one removes its part. `/api/overview` adds a few sentences, kept in `overviews` until the diary changes. After a crisis it shows helplines instead.
- **Groq limits:** a model that returns 429 rests, and the next in `CHAT_MODELS`, `SAFETY_MODELS` or `GATE_MODELS` takes over.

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

`refused` `{code}` comes just before a close, because some hosts drop the close code. Codes: 4400 bad start, 4401 not logged in, 4408 quiet or open too long, 4409 opened elsewhere, 4429 too many starts or messages, 4503 no Groq key or no database.

## Check

`.venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest` against a local MongoDB, or set `TEST_MONGODB_URI`; without one the app tests are skipped. They use and drop a database called `psychology_agent_test`. `tests/fakes.py` stands in for Groq and Deepgram. `python -m tests.live` checks the real services.
