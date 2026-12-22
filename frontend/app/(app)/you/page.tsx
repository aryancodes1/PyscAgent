"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CountrySelect } from "@/components/CountrySelect";
import { useSession } from "@/components/Session";
import {
  changePassword, deleteMe, deleteMemory, exportAll, getMemories, logOut, updateMe, type Memory,
} from "@/lib/api";

export default function You() {
  const router = useRouter();
  const { user, health, setUser } = useSession();
  const [fields, setFields] = useState(user);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [message, setMessage] = useState<{ where: string; text: string } | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    let here = true;
    getMemories().then((loaded) => here && setMemories(loaded), () => {});
    return () => {
      here = false;
    };
  }, []);

  async function attempt(where: string, action: () => Promise<unknown>, done?: string) {
    setMessage(null);
    try {
      await action();
      if (done) setMessage({ where, text: done });
    } catch (error) {
      setMessage({ where, text: (error as Error).message });
    }
  }

  const note = (where: string) =>
    message?.where === where && <p className="notice" role="status">{message.text}</p>;

  async function download() {
    const file = new Blob([JSON.stringify(await exportAll(), null, 2)], { type: "application/json" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = "my-conversations.json";
    link.click();
    URL.revokeObjectURL(link.href);
  }

  return (
    <main className="page">
      <h1>Account</h1>

      <section>
        <h2>About you</h2>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const { name, pronouns, country, reason, remember } = fields;
            void attempt("about", async () => setUser(await updateMe({ name, pronouns, country, reason, remember })), "Saved.");
          }}
        >
          <div className="row">
            <label>
              What should {health.agent} call you?
              <input name="name" autoComplete="given-name" value={fields.name} maxLength={60}
                onChange={(e) => setFields({ ...fields, name: e.target.value })} />
            </label>
            <label>
              Pronouns
              <input name="pronouns" autoComplete="off" value={fields.pronouns} maxLength={60}
                onChange={(e) => setFields({ ...fields, pronouns: e.target.value })} />
            </label>
          </div>
          <CountrySelect value={fields.country} onChange={(country) => setFields({ ...fields, country })} />
          <label>
            What brings you here?
            <textarea name="reason" value={fields.reason} maxLength={600} rows={3}
              onChange={(e) => setFields({ ...fields, reason: e.target.value })} />
          </label>
          <label className="check">
            <input type="checkbox" checked={fields.remember}
              onChange={(e) => setFields({ ...fields, remember: e.target.checked })} />
            <span>
              Save my conversations
              <small>Encrypted. Switching this off keeps what is already saved until you delete it.</small>
            </span>
          </label>
          <button className="primary">Save changes</button>
          {note("about")}
        </form>
      </section>

      <section>
        <h2>What {health.agent} remembers</h2>
        {memories.length ? (
          <ul className="memories">
            {memories.map((m) => (
              <li key={m.id}>
                <span>{m.text}</span>
                <button className="quiet" aria-label={`Forget: ${m.text}`}
                  onClick={() =>
                    attempt("memories", async () => {
                      await deleteMemory(m.id);
                      setMemories((all) => all.filter((other) => other.id !== m.id));
                    })
                  }>
                  Forget
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p>Nothing yet. Things worth remembering are noted after each conversation, and you can remove any of them here.</p>
        )}
        {note("memories")}
      </section>

      <section>
        <h2>Login and data</h2>
        <p>{user.email}</p>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const element = event.currentTarget;
            const form = new FormData(element);
            void attempt("password", async () => {
              await changePassword(String(form.get("current")), String(form.get("new")));
              element.reset();
            }, "Password changed. Other devices were logged out.");
          }}
        >
          <div className="row even">
            <label>
              Current password
              <input name="current" type="password" autoComplete="current-password" required />
            </label>
            <label>
              New password
              <input name="new" type="password" autoComplete="new-password" minLength={10} maxLength={200} required />
            </label>
          </div>
          <button>Change password</button>
          {note("password")}
        </form>
        <div className="actions">
          <button onClick={() => attempt("account", download)}>Download my data</button>
          <button onClick={() => attempt("account", async () => { await logOut(); router.replace("/"); })}>Log out</button>
          {!deleting && <button className="end" onClick={() => setDeleting(true)}>Delete my account</button>}
        </div>
        {deleting && (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              const password = String(new FormData(event.currentTarget).get("password"));
              void attempt("account", async () => {
                await deleteMe(password);
                router.replace("/");
              });
            }}
          >
            <p>This deletes your account, conversations, memories and plans. It can’t be undone.</p>
            <label>
              Password
              <input name="password" type="password" autoComplete="current-password" required />
            </label>
            <div className="actions">
              <button className="end">Delete everything</button>
              <button type="button" onClick={() => setDeleting(false)}>Keep my account</button>
            </div>
          </form>
        )}
        {note("account")}
      </section>
    </main>
  );
}
