"use client";

import Link from "next/link";
import { useState } from "react";
import { forgotPassword, resetPassword } from "@/lib/api";

export default function Forgot() {
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<{ email: string; ticket: string; emailed: boolean } | null>(null);
  const [resent, setResent] = useState(false);
  const [changed, setChanged] = useState(false);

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

  if (changed) {
    return (
      <main className="narrow">
        <header>
          <h1>Password changed</h1>
          <p role="status">Every device was logged out. Your conversations and memories are still here.</p>
        </header>
        <div className="actions">
          <Link className="button primary" href="/login">Log in</Link>
        </div>
      </main>
    );
  }

  if (sent) {
    return (
      <main className="narrow">
        <header>
          <h1>Choose a new password</h1>
          <p>
            {sent.emailed ? (
              <>
                We emailed <strong>{sent.email}</strong>. If it has an account, the email holds 6 digits that work for
                10 minutes.
              </>
            ) : (
              "Email isn’t set up on this server yet, so the code is printed in the window that runs the app."
            )}
          </p>
        </header>
        <form
          key={sent.ticket}
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            if (form.get("password") !== form.get("again")) {
              setProblem("The two passwords are different. Type them again.");
              return;
            }
            const code = String(form.get("code")).replace(/\D/g, "");
            void attempt(async () => {
              await resetPassword(sent.ticket, code, String(form.get("password")));
              setChanged(true);
            });
          }}
        >
          <label>
            Code
            <input className="code" name="code" inputMode="numeric" autoComplete="one-time-code" pattern="\s*(\d\s*){6}"
              title="6 digits" required autoFocus />
          </label>
          <label>
            New password
            <input name="password" type="password" autoComplete="new-password" minLength={10} maxLength={200} required />
            <small>At least 10 characters.</small>
          </label>
          <label>
            New password again
            <input name="again" type="password" autoComplete="new-password" maxLength={200} required />
          </label>
          {problem && <p className="notice" role="alert">{problem}</p>}
          {resent && <p role="status">A new code is on its way. The old one no longer works here.</p>}
          <button className="primary" disabled={busy}>{busy ? "Saving…" : "Save new password"}</button>
        </form>
        <div className="actions">
          <button className="quiet" disabled={busy}
            onClick={() =>
              attempt(async () => {
                setSent({ email: sent.email, ...(await forgotPassword(sent.email)) });
                setResent(true);
              })
            }>
            Send a new code
          </button>
          <button className="quiet" disabled={busy}
            onClick={() => { setSent(null); setProblem(null); setResent(false); }}>
            Use a different email
          </button>
        </div>
      </main>
    );
  }

  return (
    <main className="narrow">
      <header>
        <h1>Forgot your password?</h1>
        <p>Enter your email and we’ll send a code to choose a new one.</p>
      </header>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          const email = String(new FormData(event.currentTarget).get("email"));
          void attempt(async () => setSent({ email, ...(await forgotPassword(email)) }));
        }}
      >
        <label>
          Email
          <input name="email" type="email" autoComplete="email" spellCheck={false} required />
        </label>
        {problem && <p className="notice" role="alert">{problem}</p>}
        <button className="primary" disabled={busy}>{busy ? "Sending…" : "Send me a code"}</button>
      </form>
      <p>Remembered it? <Link href="/login">Log in</Link></p>
    </main>
  );
}
