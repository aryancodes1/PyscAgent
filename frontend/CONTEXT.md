# Frontend: contract

**Reads:** the backend at `NEXT_PUBLIC_API_URL` (default: port 8000 of the same computer). `/api` calls are passed on by this site (`next.config.ts`), so the login cookie belongs to it. The conversation socket goes straight to the backend, with a ticket instead of the cookie, because Vercel is not set up to pass sockets on.
**Writes:** nothing in the browser.

| File | Job |
|---|---|
| `app/page.tsx`, `app/signup/`, `app/login/`, `app/forgot/` | welcome, consent, accounts |
| `app/(app)/layout.tsx` | navigation; sends people who are not logged in to login |
| `lib/pages.ts` | which pages are shown, and the first page after login |
| `app/(app)/today/` | check-in and the day's steps |
| `app/(app)/talk/` with `components/Session.tsx` | the conversation |
| `app/(app)/mood/` | overall mood, chart, day by day, past conversations |
| `app/(app)/settings/` | profile, memories, password, download, delete; the gear in the menu |
| `lib/talk.ts` | one conversation: socket, microphone, state |
| `lib/player.ts` | gapless playback, lowering, stopping, how much was heard |
| `lib/thread.ts` | the shape of the threads and mood knots |
| `lib/api.ts` | all other backend calls |
| `public/mic-worklet.js` | microphone audio to 16 kHz frames |

Message list: [../backend/CONTEXT.md](../backend/CONTEXT.md).

## Design

One idea: a red thread (the person) and a blue one (Mira), tangled at the start and looser as they talk. Moods are knots, steps are loops that straighten when done. Colours are tokens at the top of `app/globals.css`, with a dark set. Red and blue mean who is speaking, so don't use them as decoration.

## Check

`npm run lint && npm run build`
