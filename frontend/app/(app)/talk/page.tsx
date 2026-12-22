"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Helplines } from "@/components/Helplines";
import { useSession } from "@/components/Session";
import { Threads } from "@/components/Threads";
import { getHelplines, type Helpline } from "@/lib/api";
import { clock } from "@/lib/dates";
import { INITIAL, Talk, type Phase } from "@/lib/talk";

const STATUS: Record<Phase, string> = {
  idle: "",
  connecting: "Connecting…",
  listening: "Listening",
  thinking: "Thinking…",
  speaking: "Speaking",
  ended: "",
};

function TalkScreen() {
  const { user, health } = useSession();
  const router = useRouter();
  const step = useSearchParams().get("step") ?? "";
  const talk = useRef<Talk | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const [state, setState] = useState(INITIAL);
  const [transcript, setTranscript] = useState(false);
  const [typing, setTyping] = useState(false);
  const [draft, setDraft] = useState("");
  const [help, setHelp] = useState<Helpline[] | null>(null);

  useEffect(() => () => talk.current?.end(), []);

  const agent = health.agent;
  const { phase, lines, voice, muted, partial, notice } = state;
  const live = phase !== "idle" && phase !== "ended";
  const showText = transcript || (live && phase !== "connecting" && !voice);
  const showInput = live && (typing || (!voice && phase !== "connecting"));
  const helpShown = Boolean(help ?? state.helplines);
  // The knot loosens as the conversation goes on. It is a picture, not a measurement.
  const said = lines.filter((line) => line.who === "you").length;
  const tangle = phase === "ended" ? 0.05 : Math.max(0.12, 1 - said * 0.07);
  const problem = !health.groq
    ? "GROQ_API_KEY is missing. Add it to backend/.env and restart the backend."
    : !health.deepgram
      ? "DEEPGRAM_API_KEY is missing, so only typing works. Add it to backend/.env for voice."
      : null;

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [lines, partial, showText]);

  const level = useCallback((who: "you" | "agent") => talk.current?.level(who) ?? 0, []);

  function start(withVoice: boolean) {
    talk.current?.end();
    talk.current = new Talk(setState);
    setHelp(null);
    void talk.current.start(withVoice, phase === "ended" ? "" : step);
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!draft.trim()) return;
    talk.current?.say(draft.trim());
    setDraft("");
  }

  async function toggleHelp() {
    if (help) return setHelp(null);
    try {
      setHelp(await getHelplines(user.country));
    } catch {
      setHelp([
        { name: "Find A Helpline", contact: "findahelpline.com", href: "https://findahelpline.com", note: "Free helplines by country" },
      ]);
    }
  }

  const caption = partial ? { who: "you", text: partial } : lines.at(-1);

  return (
    <main className="talk" data-live={live}>
      <div className="talk-top">
        <p className="status" role="status">
          {muted && phase === "listening" ? "Your microphone is muted" : STATUS[phase]}
        </p>
        <button className="quiet" onClick={toggleHelp} aria-expanded={helpShown}>Need help now?</button>
      </div>

      {state.helplines ? (
        <Helplines items={state.helplines} />
      ) : (
        help && <Helplines items={help} onClose={() => setHelp(null)} />
      )}

      <Threads tangle={tangle} level={level} thinking={phase === "thinking" || phase === "connecting"}
        className={showText || helpShown ? "low" : ""} />

      {showText ? (
        <div className="transcript">
          {lines.map((line) => (
            <p key={line.id} className={line.who}>
              <span className="sr">{line.who === "you" ? "You: " : `${agent}: `}</span>
              {line.text}
              <time dateTime={line.at.toISOString()}>{clock(line.at)}</time>
            </p>
          ))}
          {partial && <p className="you partial">{partial}</p>}
          <div ref={bottom} />
        </div>
      ) : (
        <div className="caption">
          {phase === "idle" && (
            <h1>{step || (user.name ? `Ready when you are, ${user.name}` : "Ready when you are")}</h1>
          )}
          {phase === "ended" && (
            <div>
              <h1>Take care of yourself</h1>
              {user.remember && lines.some((l) => l.who === "you") && (
                <p>Today’s mood will be on <Link href="/mood">Mood</Link> in a moment.</p>
              )}
            </div>
          )}
          {live && caption && <p className={caption.who}>{caption.text}</p>}
        </div>
      )}

      {(notice ?? problem) && <p className="notice" role="alert">{notice ?? problem}</p>}

      {showInput && (
        <form className="type" onSubmit={submit}>
          <input value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={4000} autoFocus autoComplete="off"
            aria-label={`Message to ${agent}`} placeholder="Type a message…" />
          <button className="primary" disabled={!draft.trim()}>Send</button>
        </form>
      )}

      <div className={live ? "actions centre controls" : "actions centre"}>
        {!live ? (
          <>
            <button className="primary big" onClick={() => start(true)}>
              {phase === "ended" ? "Talk again" : "Start talking"}
            </button>
            <button className="big" onClick={() => start(false)}>Type instead</button>
            <Link className="button big" href="/mood">My mood</Link>
            {lines.length > 0 && (
              <button className="quiet" onClick={() => setTranscript(!transcript)}>
                {transcript ? "Hide transcript" : "Show transcript"}
              </button>
            )}
          </>
        ) : (
          <>
            {voice ? (
              <>
                <button onClick={() => talk.current?.mute(!muted)}>{muted ? "Unmute" : "Mute"}</button>
                <button onClick={() => talk.current?.hush()} disabled={phase !== "speaking"}>Stop speaking</button>
                <button onClick={() => setTyping(!typing)} aria-pressed={typing}>Type</button>
                <button onClick={() => setTranscript(!transcript)} aria-pressed={transcript}>Transcript</button>
              </>
            ) : (
              phase !== "connecting" && <button onClick={() => talk.current?.turnVoiceOn()}>Turn on voice</button>
            )}
            <button className="end" onClick={() => talk.current?.end()}>End</button>
            <button
              onClick={() => {
                talk.current?.end();
                router.push("/mood");
              }}>
              End and see mood
            </button>
          </>
        )}
      </div>
    </main>
  );
}

export default function TalkPage() {
  return (
    <Suspense>
      <TalkScreen />
    </Suspense>
  );
}
