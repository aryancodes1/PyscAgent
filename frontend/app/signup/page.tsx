"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CountrySelect } from "@/components/CountrySelect";
import { signUp, verifyEmail, type NewAccount } from "@/lib/api";
import { guessCountry } from "@/lib/countries";
import { HOME } from "@/lib/pages";

export default function SignUp() {
  const router = useRouter();
  const [country, setCountry] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<{ fields: NewAccount; ticket: string; emailed: boolean } | null>(null);
  const [resent, setResent] = useState(false);

  useEffect(() => {
    // Read after the first render, because the server can't know it.
    queueMicrotask(() => setCountry(guessCountry()));
  }, []);

  async function attempt(action: () => Promise<void>) {
    setBusy(true);
    setProblem(null);
    setResent(false);
    try {
      await action();
    } catch (error) {
      setProblem((error as Error).message);
    }
    setBusy(false);
  }

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (form.get("password") !== form.get("again")) {
      setProblem("The two passwords are different. Type them again.");
      return;
    }
    const fields = {
      email: String(form.get("email")),
      password: String(form.get("password")),
      name: String(form.get("name")),
      country,
      remember: form.has("remember"),
      is_adult: form.has("adult"),
      understands_ai: form.has("ai"),
    };
    void attempt(async () => setSent({ fields, ...(await signUp(fields)) }));
  }

  if (sent) {
    return (
      <main className="narrow">
        <header>
          <h1>Enter your code</h1>
          <p>
            {sent.emailed ? (
              <>We sent 6 digits to <strong>{sent.fields.email}</strong>. They work for 10 minutes.</>
            ) : (
              "Email isn’t set up on this server yet, so the code is printed in the window that runs the app."
            )}
          </p>
        </header>
        <form
          key={sent.ticket}
          onSubmit={(event) => {
            event.preventDefault();
            const code = String(new FormData(event.currentTarget).get("code")).replace(/\D/g, "");
            void attempt(async () => {
              await verifyEmail(sent.ticket, code);
              router.push(HOME);
            });
          }}
        >
          <label>
            Code
            <input className="code" name="code" inputMode="numeric" autoComplete="one-time-code" pattern="\s*(\d\s*){6}"
              title="6 digits" required autoFocus />
          </label>
          {problem && <p className="notice" role="alert">{problem}</p>}
          {resent && <p role="status">A new code is on its way. The old one no longer works here.</p>}
          <button className="primary" disabled={busy}>{busy ? "Checking…" : "Confirm email"}</button>
        </form>
        <div className="actions">
          <button className="quiet" disabled={busy}
            onClick={() =>
              attempt(async () => {
                setSent({ fields: sent.fields, ...(await signUp(sent.fields)) });
                setResent(true);
              })
            }>
            Send a new code
          </button>
          <button className="quiet" disabled={busy} onClick={() => { setSent(null); setProblem(null); }}>
            Use a different email
          </button>
        </div>
      </main>
    );
  }

  return (
    <main className="narrow">
      <h1>Create an account</h1>
      <form onSubmit={submit}>
        <label>
          What should Mira call you?
          <input name="name" maxLength={60} autoComplete="given-name" />
        </label>
        <label>
          Email
          <input name="email" type="email" autoComplete="email" spellCheck={false} required />
        </label>
        <label>
          Password
          <input name="password" type="password" autoComplete="new-password" minLength={10} maxLength={200} required />
          <small>At least 10 characters. It can’t be recovered yet, so save it somewhere safe.</small>
        </label>
        <label>
          Password again
          <input name="again" type="password" autoComplete="new-password" maxLength={200} required />
        </label>
        <CountrySelect value={country} onChange={setCountry} />
        <label className="check">
          <input type="checkbox" name="remember" defaultChecked />
          <span>
            Save my conversations
            <small>Encrypted, so Mira can remember you and you can look back. You can change this later.</small>
          </span>
        </label>
        <label className="check">
          <input type="checkbox" name="adult" required />
          <span>I am 18 or older</span>
        </label>
        <label className="check">
          <input type="checkbox" name="ai" required />
          <span>
            I understand Mira is an AI, not a professional
            <small>What you say is sent to Groq to write replies and to Deepgram to handle speech.</small>
          </span>
        </label>
        {problem && <p className="notice" role="alert">{problem}</p>}
        <button className="primary" disabled={busy}>{busy ? "Sending…" : "Send me a code"}</button>
      </form>
      <p>Already have one? <Link href="/login">Log in</Link></p>
    </main>
  );
}
