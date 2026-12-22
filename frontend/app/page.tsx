"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Threads } from "@/components/Threads";
import { getMe } from "@/lib/api";
import { HOME } from "@/lib/pages";

export default function Welcome() {
  const router = useRouter();

  useEffect(() => {
    getMe().then(
      () => router.replace(HOME),
      () => {}, // not logged in, or the backend is off: the page works either way
    );
  }, [router]);

  return (
    <main className="welcome">
      <Threads tangle={0.14} from={1} />
      <h1>Talk until it untangles.</h1>
      <p className="lead">
        Mira is an AI you speak with out loud. It knows the methods therapists use and remembers what matters to
        you.
      </p>
      <div className="actions">
        <Link className="button primary" href="/signup">Create an account</Link>
        <Link className="button" href="/login">Log in</Link>
      </div>
      <dl>
        <div>
          <dt>What it isn’t</dt>
          <dd>A therapist, a doctor, or help in an emergency. It will point you to people who are.</dd>
        </div>
        <div>
          <dt>What it keeps</dt>
          <dd>Your conversations, encrypted. You can download or delete them, or switch saving off.</dd>
        </div>
        <div>
          <dt>Who else hears</dt>
          <dd>Deepgram turns speech into text and back. Groq runs the AI that writes the replies.</dd>
        </div>
      </dl>
    </main>
  );
}
