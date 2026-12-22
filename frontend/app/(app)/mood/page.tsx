"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Helplines } from "@/components/Helplines";
import { MoodChart } from "@/components/MoodChart";
import { useSession } from "@/components/Session";
import { getOverview, getProgress, olderConversations, type Overview, type Progress } from "@/lib/api";
import { clock, day, longDay, shortDay } from "@/lib/dates";
import { MOODS } from "@/lib/moods";

const PAGE = 30;

export default function MoodPage() {
  const { user, health } = useSession();
  const [progress, setProgress] = useState<Progress | null>(null);
  const [overall, setOverall] = useState<Overview | null>(null);
  const [waiting, setWaiting] = useState(false);
  const [more, setMore] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let here = true;
    let tries = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = () =>
      getProgress().then(
        (loaded) => {
          if (!here) return;
          setProgress(loaded);
          setMore(loaded.conversations.length === PAGE);
          // Notes on a conversation that has just ended take a few seconds.
          const newest = loaded.conversations[0];
          const wait =
            Boolean(newest?.pending) && Date.now() - Date.parse(newest.updated_at) < 120_000 && tries++ < 6;
          setWaiting(wait);
          if (wait) timer = setTimeout(load, 3000);
          else
            getOverview().then(
              (read) => here && setOverall(read),
              (error: Error) => here && setProblem(error.message),
            );
        },
        (error: Error) => here && setProblem(error.message),
      );
    void load();
    return () => {
      here = false;
      clearTimeout(timer);
    };
  }, []);

  async function loadMore() {
    if (!progress) return;
    try {
      const next = await olderConversations(progress.conversations.at(-1)!.updated_at);
      setProgress({ ...progress, conversations: [...progress.conversations, ...next] });
      setMore(next.length === PAGE);
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  if (!progress) return problem ? <p className="notice page" role="alert">{problem}</p> : null;
  const { days, steps_done, steps_offered, themes, conversations } = progress;

  const rated = days.flatMap(({ date, mood }) => (mood ? [{ date, mood }] : []));

  return (
    <main className="page">
      <header>
        <h1>Your mood</h1>
        {days.length > 0 && <p className="soft">{health.agent} reads it from what you say. It can be wrong.</p>}
      </header>
      {waiting && <p role="status">Adding your last conversation…</p>}
      {overall?.helplines && <Helplines items={overall.helplines} />}

      {!days.length && !waiting && (
        user.remember ? (
          <p>
            Your first day shows up here after you talk with {health.agent}. <Link href="/talk">Start talking</Link>
          </p>
        ) : (
          <p>
            Saving is switched off, so there is no mood history. You can turn it on under{" "}
            <Link href="/settings">Settings</Link>.
          </p>
        )
      )}

      {days.length > 0 && (
        <>
          <section>
            <h2>Overall{overall?.mood ? `: ${MOODS[overall.mood - 1].toLowerCase()}` : ""}</h2>
            {overall?.text && <p className="lead">{overall.text}</p>}
            {overall && !overall.text && !overall.helplines && (
              <p>The written part isn’t available right now. Come back in a while.</p>
            )}
            {!overall && !waiting && !problem && <p role="status">Looking at your days…</p>}
            <MoodChart today={progress.today} days={rated} />
          </section>

          <section>
            <h2>Day by day</h2>
            <ol className="diary">
              {days.toReversed().map((d) => (
                <li key={d.date}>
                  <h3>
                    {d.date === progress.today ? "Today" : longDay(day(d.date))}
                    {d.mood && <span className="soft">{MOODS[d.mood - 1]}</span>}
                  </h3>
                  {d.notes.length > 0 && <p>{d.notes.join(" ")}</p>}
                </li>
              ))}
            </ol>
          </section>
        </>
      )}

      {steps_done.length > 0 && (
        <section>
          <h2>Things you did</h2>
          <p>
            {steps_done.length} of {steps_offered} suggestions in the last 30 days.
          </p>
          <ul className="did">
            {steps_done.toReversed().slice(0, 8).map((s) => (
              <li key={s.date + s.title}>{s.title} <span className="soft">{shortDay(day(s.date))}</span></li>
            ))}
          </ul>
        </section>
      )}

      {conversations.length > 0 && (
        <section>
          <h2>Conversations</h2>
          {themes.length > 1 && (
            <p>You’ve talked most about {new Intl.ListFormat("en").format(themes.slice(0, 4).map(([name]) => name))}.</p>
          )}
          <ul className="talks">
            {conversations.map((c) => {
              const at = new Date(c.started_at);
              return (
                <li key={c.id}>
                  <Link href={`/mood/conversation?id=${c.id}`}>{c.title ?? "Conversation"}</Link>
                  <time dateTime={c.started_at}>{longDay(at)}, {clock(at)}</time>
                  {c.summary && <p>{c.summary}</p>}
                </li>
              );
            })}
          </ul>
          {more && <button onClick={loadMore}>Show older</button>}
        </section>
      )}
      {problem && <p className="notice" role="alert">{problem}</p>}
    </main>
  );
}
