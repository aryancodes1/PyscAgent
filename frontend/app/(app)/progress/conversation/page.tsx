"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useSession } from "@/components/Session";
import { deleteConversation, getConversation, type FullConversation } from "@/lib/api";
import { clock, longDay } from "@/lib/dates";

function Reader() {
  const id = useSearchParams().get("id") ?? "";
  const router = useRouter();
  const { health } = useSession();
  const [conversation, setConversation] = useState<FullConversation | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let here = true;
    getConversation(id).then(
      (loaded) => here && setConversation(loaded),
      (error: Error) => here && setProblem(error.message),
    );
    return () => {
      here = false;
    };
  }, [id]);

  async function remove() {
    try {
      await deleteConversation(id);
      router.replace("/progress");
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  const started = conversation && new Date(conversation.started_at);
  return (
    <main className="page">
      <Link href="/progress">Back to Progress</Link>
      {problem && <p className="notice" role="alert">{problem}</p>}
      {conversation && started && (
        <>
          <header>
            <p className="soft">{longDay(started)}, {clock(started)}</p>
            <h1>{conversation.title ?? "Conversation"}</h1>
          </header>
          {conversation.summary && <p className="lead">{conversation.summary}</p>}
          <div className="transcript open">
            {conversation.lines.map((line, i) => (
              <p key={i} className={line.role === "user" ? "you" : "agent"}>
                <span className="sr">{line.role === "user" ? "You: " : `${health.agent}: `}</span>
                {line.text}
                <time dateTime={line.at}>{clock(new Date(line.at))}</time>
              </p>
            ))}
          </div>
          <div className="actions">
            {confirming ? (
              <>
                <button className="end" onClick={remove}>Yes, delete it</button>
                <button onClick={() => setConfirming(false)}>Keep it</button>
                <span className="soft">This also deletes what {health.agent} learned from it.</span>
              </>
            ) : (
              <button onClick={() => setConfirming(true)}>Delete this conversation</button>
            )}
          </div>
        </>
      )}
    </main>
  );
}

export default function ConversationPage() {
  return (
    <Suspense>
      <Reader />
    </Suspense>
  );
}
