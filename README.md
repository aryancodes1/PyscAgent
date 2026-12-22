# Mira

A stress buster you talk to out loud. Mira is an AI that listens, answers in a natural voice, helps you feel lighter, and remembers what matters to you between conversations. Behind the scenes it draws on methods from psychology such as CBT.

Mira is an AI, not a psychologist, a therapist or a doctor, and not for emergencies. When someone seems at risk, it shows helplines for their country.

## What it does

- **Real conversation by voice.** You can interrupt it, pause to think, or type instead.
- **Memory.** Conversations are saved with their times. Long ones are summarised as they grow, and lasting facts are remembered next time.
- **A psychology library.** Passages from US government CBT and mental health guides, found by meaning with Atlas Vector Search.
- **Safety check** on every message, with its own model and keyword rules.
- **Accounts** with an emailed code at sign-up. Personal data is encrypted before it reaches the database.

## How it is built

| Part | Uses |
|---|---|
| `frontend/` | Next.js, React, TypeScript, plain CSS |
| `backend/` | Python, FastAPI, WebSockets |
| Replies | Groq (`gpt-oss-20b`, with fallbacks) |
| Speech both ways | Deepgram Flux |
| Data and vector search | MongoDB Atlas |
| Embeddings | `bge-small-en-v1.5`, run by the backend itself |

[AGENTS.md](AGENTS.md) shows where everything lives in the code.

## Run it on your computer

You need Node.js 22+, Python 3.11+, and a [MongoDB Atlas](https://www.mongodb.com/atlas) cluster.

1. **Atlas.** Copy the connection string. Under Network Access, allow your computer's IP address.
2. **Keys.** Copy `backend/.env.example` to `backend/.env` and fill in:
   - `GROQ_API_KEY` from [console.groq.com/keys](https://console.groq.com/keys)
   - `DEEPGRAM_API_KEY` from [console.deepgram.com](https://console.deepgram.com)
   - `MONGODB_URI`, the Atlas string with your real password and no `<` `>` around it
   - `SMTP_USER` and `SMTP_PASSWORD`, which send the sign-up codes. With Gmail: turn on 2-Step Verification, make an app password at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords), and use that, not your normal password. While these are empty, codes are printed in the window that runs the app.
3. **Run.** `./start.sh`, then open http://localhost:3000. The first run installs everything and makes an `ENCRYPTION_KEY`. If port 3000 is taken: `FRONTEND_PORT=3001 ./start.sh`.
4. **Back up `ENCRYPTION_KEY`** from `backend/.env`, for example in a password manager. Without it, nobody can read the saved conversations again.
5. **Fill the library**, once: `cd backend && .venv/bin/python -m app.ingest`. The app works without it.
6. **Check it all** while the app runs: `cd backend && .venv/bin/python -m tests.live`. It makes a test account, holds a short spoken conversation, reports what works and how fast, then deletes the account.

Headphones give the best result, but the browser's echo cancellation should let you talk over Mira without them.

## Put it online

The frontend goes on Vercel and the backend on Render. Each needs the other's address, so go in this order.

1. **Vercel.** Import this repository and set **Root Directory** to `frontend`. Deploy, and note the address, such as `https://your-app.vercel.app`.
2. **Brevo.** Render's free plan blocks normal email sending, so codes go through [Brevo](https://www.brevo.com) instead. Verify a sender address there and make an API key.
3. **Render.** Choose New > Blueprint and pick this repository. [render.yaml](render.yaml) holds the settings. Fill in what it asks for:
   - the same `GROQ_API_KEY`, `DEEPGRAM_API_KEY`, `MONGODB_URI` and `ENCRYPTION_KEY` as in `backend/.env`. With a different `ENCRYPTION_KEY`, existing accounts can't be opened.
   - `BREVO_API_KEY`, and `MAIL_FROM` set to the verified sender
   - `FRONTEND_ORIGINS`, the Vercel address without a slash at the end
4. **Atlas.** Under Network Access, add the outbound IP ranges Render shows for the service under Connect > Outbound.
5. **Vercel again.** Under Settings > Environment Variables, set `NEXT_PUBLIC_API_URL` to the Render address, such as `https://mira-backend.onrender.com`, and deploy again.

Open the Vercel address, not one of its preview addresses: the backend only answers pages listed in `FRONTEND_ORIGINS`.

Render's free plan sleeps after 15 minutes without visitors, and the next visit then waits about a minute. It has 512 MB of memory, which is enough for a few people at once. Behind Vercel, everyone shares the limit of 20 sign-up emails an hour.

## Settings

- **Personality and methods:** edit the text files in `backend/app/prompts/`, then restart.
- **Pages:** Today is finished but hidden. Set `shown` to true in `frontend/lib/pages.ts` to bring it back.
- **Models:** `CHAT_MODELS`, cheapest first. The next one steps in when Groq's limit for one is reached.
- **Voice:** `DEEPGRAM_VOICE`. Choices are in [Deepgram's voice list](https://developers.deepgram.com/docs/flux-tts/voices).
- **Mira answers too soon or too late:** `EOT_THRESHOLD`. Lower is quicker, higher waits longer.
- **Library:** add sources to `SOURCES` in `backend/app/ingest.py`, after checking their licences, and run it again.

All settings are listed in [backend/.env.example](backend/.env.example).

## Limits to know about

- **Groq.** The limits measured in December 2026 were 100 requests a day and 8,000 tokens a minute for each model. A turn uses one reply, one risk check and one gate check, each on its own model. The gate model, `qwen/qwen3.8-27b`, is a Groq preview model and may be withdrawn at short notice. The next one in `GATE_MODELS` then takes over, but it shares its allowance with the replies. Ending a conversation uses one more for its notes and mood, and opening Mood uses one when something is new. Your own limits are at [console.groq.com/settings/limits](https://console.groq.com/settings/limits).
- **Long conversations.** Older messages are summarised when a conversation reaches `CONTEXT_LIMIT` (100,000 tokens). While the account allows fewer tokens a minute than that, it happens at about half the per-minute limit instead. The full text stays in MongoDB either way.
- **Moods are a reading, not a measurement.** The model judges them from what someone said and can be wrong. There is no mood history while saving is off.
- **Guardrails.** Mira turns away attempts to change its rules, off-topic jobs and junk, and limits how much one person can send (`TURNS_A_DAY` and others in `backend/.env.example`). No filter catches every trick, so the model is never given keys, tools or other people's data.
- **Library licences.** The NIMH texts are public domain. The SAMHSA workbook may not be sold, and the VA guides carry no licence statement, so check both before any commercial use.
- **Before inviting other people,** have a mental health professional review the prompts and crisis behaviour, recheck the helplines, and look up the privacy rules for health data where you operate.

## Privacy

Speech goes to Deepgram and text goes to Groq, which is needed to answer. The vectors used for memory and the library are made by the backend.

In MongoDB, the email address, profile, messages, summaries, memories, moods and plans are encrypted with a key for each person, and that key is locked with `ENCRYPTION_KEY`. Times, message counts and who said each line are not encrypted. Someone with both the database and `ENCRYPTION_KEY` can read everything, so this is not end-to-end encryption.

People can switch saving off, and download or delete what is stored. The app asks Deepgram not to train on the audio (`DEEPGRAM_OPT_OUT`), which can affect price.

## Tests

`cd backend && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest`, with a MongoDB on this computer or `TEST_MONGODB_URI` set. Groq and Deepgram are replaced by stand-ins. For the frontend: `cd frontend && npm run lint && npm run build`.
