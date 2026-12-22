"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Helplines } from "@/components/Helplines";
import { Knot } from "@/components/Knot";
import { useSession } from "@/components/Session";
import { getToday, planToday, setStep, type Day, type Step, type StepState } from "@/lib/api";
import { day as asDate, longDay } from "@/lib/dates";
import { MOODS } from "@/lib/moods";

const LOOP = "M20 0C20 22 6 22 6 36C6 52 34 52 34 36C34 22 20 26 20 44C20 56 20 62 20 72";
const LINE = "M20 0C20 22 20 22 20 36C20 40 20 40 20 42C20 44 20 46 20 48C20 56 20 62 20 72";

function StepRow({ step, onChange }: { step: Step; onChange: (state: StepState) => void }) {
  const path = step.state === "open" ? LOOP : LINE;
  return (
    <li data-state={step.state}>
      <svg className="loop" width="40" height="72" viewBox="0 0 40 72" aria-hidden="true">
        <path d={path} style={{ d: `path("${path}")` } as React.CSSProperties} />
      </svg>
      <div>
        <h3>{step.title}</h3>
        {step.state === "open" && (
          <>
            <p>{step.how}</p>
            <p className="soft">{step.why}</p>
          </>
        )}
        <div className="actions">
          {step.state === "open" ? (
            <>
              <button className="primary" onClick={() => onChange("done")}>Done</button>
              <Link className="button" href={`/talk?step=${encodeURIComponent(step.title)}`}>Talk it through</Link>
              <button className="quiet" onClick={() => onChange("skipped")}>Not for me</button>
              <span className="soft">About {step.minutes}&nbsp;min</span>
            </>
          ) : (
            <>
              <span className="soft">{step.state === "done" ? "Done" : "Skipped"}</span>
              <button className="quiet" onClick={() => onChange("open")}>Undo</button>
            </>
          )}
        </div>
        {step.state === "open" && step.source && (
          <p className="soft small">
            From <a href={step.source.url} target="_blank" rel="noreferrer">{step.source.title}</a>
          </p>
        )}
      </div>
    </li>
  );
}

export default function Today() {
  const { user, health } = useSession();
  const [day, setDay] = useState<Day | null>(null);
  const [mood, setMood] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [checkingIn, setCheckingIn] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let here = true;
    getToday().then(
      (loaded) => {
        if (!here) return;
        setDay(loaded);
        setMood(loaded.mood);
        setNote(loaded.note);
      },
      (error: Error) => here && setProblem(error.message),
    );
    return () => {
      here = false;
    };
  }, []);

  async function run(action: () => Promise<Day>) {
    setProblem(null);
    setBusy(true);
    try {
      setDay(await action());
      setCheckingIn(false);
    } catch (error) {
      setProblem((error as Error).message);
    }
    setBusy(false);
  }

  if (!day) return problem ? <p className="notice page" role="alert">{problem}</p> : null;
  const showCheckIn = checkingIn || day.mood === null;
  const left = day.plan?.steps.filter((s) => s.state === "open").length;

  return (
    <main className="page today">
      <header>
        <p className="soft">{longDay(asDate(day.date))}</p>
        <h1>
          {showCheckIn
            ? `How are you${user.name ? `, ${user.name}` : ""}?`
            : left === 0
              ? "That’s today untangled."
              : day.plan
                ? "Three loose ends for today"
                : "Go gently today"}
        </h1>
      </header>

      {day.helplines && <Helplines items={day.helplines} />}

      {showCheckIn ? (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (mood) void run(() => planToday({ mood, note }));
          }}
        >
          <fieldset className="moods">
            <legend className="sr">Pick the thread that looks like your day</legend>
            {MOODS.map((name, i) => (
              <label key={name}>
                <input type="radio" name="mood" className="sr" checked={mood === i + 1} onChange={() => setMood(i + 1)} />
                <Knot mood={i + 1} />
                {name}
              </label>
            ))}
          </fieldset>
          <label>
            Anything on your mind?
            <textarea value={note} maxLength={400} rows={2} onChange={(e) => setNote(e.target.value)} />
            <small>Optional. It helps {health.agent} choose what to suggest.</small>
          </label>
          <div className="actions">
            <button className="primary" disabled={!mood || busy}>{busy ? "Choosing three things…" : "Plan my day"}</button>
            {checkingIn && <button type="button" onClick={() => setCheckingIn(false)}>Keep today’s plan</button>}
          </div>
        </form>
      ) : (
        <>
          {day.plan ? (
            <>
              {day.plan.general ? (
                <p className="notice">
                  These are general ideas. {health.agent} couldn’t write personal ones just now, most likely because
                  Groq’s limit was reached.
                </p>
              ) : (
                <p className="lead">{day.plan.opening}</p>
              )}
              <ol className="steps">
                {day.plan.steps.map((step, i) => (
                  <StepRow key={step.title} step={step} onChange={(state) => run(() => setStep(i, state))} />
                ))}
              </ol>
            </>
          ) : (
            <p className="lead">No list today. If you can, let one person know how you are.</p>
          )}
          <div className="actions">
            {day.plan && day.plans_left > 0 && (
              <button disabled={busy} onClick={() => run(() => planToday())}>
                {busy ? "Choosing three things…" : "Suggest different things"}
              </button>
            )}
            {day.plans_left > 0 && <button className="quiet" onClick={() => setCheckingIn(true)}>Check in again</button>}
          </div>
        </>
      )}
      {problem && <p className="notice" role="alert">{problem}</p>}
    </main>
  );
}
