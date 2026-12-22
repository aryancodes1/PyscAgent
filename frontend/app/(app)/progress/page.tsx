"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { MoodChart } from "@/components/MoodChart";
import { useSession } from "@/components/Session";
import { getProgress, olderConversations, type Progress } from "@/lib/api";
import { clock, day, longDay, shortDay } from "@/lib/dates";
import { MOODS } from "@/lib/moods";

const PAGE = 30;

export default function ProgressPage() {
  const { user } = useSession();
  const [progress, setProgress] = useState<Progress | null>(null);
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
          if (newest && !newest.title && Date.now() - Date.parse(newest.updated_at) < 120_000 && tries++ < 6)
            timer = setTimeout(load, 3000);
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

  return (
    <main className="page">
      <h1>Progress</h1>

      <section>
        <h2>How your days felt</h2>
        {days.length ? (
          <>
            <MoodChart today={progress.today} days={days} />
            <details>
              <summary>Show as a table</summary>
              <table>
                <thead><tr><th>Day</th><th>Mood</th></tr></thead>
                <tbody>
                  {days.toReversed().map((d) => (
                    <tr key={d.date}><td>{longDay(day(d.date))}</td><td>{MOODS[d.mood - 1]}</td></tr>
                  ))}
                </tbody>
              </table>
            </details>
          </>
        ) : (
          <p>Your first check-in on <Link href="/today">Today</Link> starts this chart.</p>
        )}
      </section>

      <section>
        <h2>Things you did</h2>
        {steps_done.length ? (
          <>
            <p>
              {steps_done.length} of {steps_offered} suggestions in the last 30 days.
            </p>
            <ul className="did">
              {steps_done.toReversed().slice(0, 8).map((s) => (
                <li key={s.date + s.title}>{s.title} <span className="soft">{shortDay(day(s.date))}</span></li>
              ))}
            </ul>
          </>
        ) : (
          <p>Steps you finish on <Link href="/today">Today</Link> are listed here.</p>
        )}
      </section>

      <section>
        <h2>Conversations</h2>
        {themes.length > 1 && (
          <p>You’ve talked most about {new Intl.ListFormat("en").format(themes.slice(0, 4).map(([name]) => name))}.</p>
        )}
        {conversations.length ? (
          <ul className="talks">
            {conversations.map((c) => {
              const at = new Date(c.started_at);
              return (
                <li key={c.id}>
                  <Link href={`/progress/conversation?id=${c.id}`}>{c.title ?? "Conversation"}</Link>
                  <time dateTime={c.started_at}>{longDay(at)}, {clock(at)}</time>
                  {c.summary && <p>{c.summary}</p>}
                </li>
              );
            })}
          </ul>
        ) : user.remember ? (
          <p>Nothing here yet. <Link href="/talk">Start a conversation</Link></p>
        ) : (
          <p>Saving is switched off. You can turn it on under <Link href="/settings">Settings</Link>.</p>
        )}
        {more && <button onClick={loadMore}>Show older</button>}
      </section>
      {problem && <p className="notice" role="alert">{problem}</p>}
    </main>
  );
}
