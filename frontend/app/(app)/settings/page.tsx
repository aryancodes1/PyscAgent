"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CountrySelect } from "@/components/CountrySelect";
import { useSession } from "@/components/Session";
import {
  changePassword, deleteMe, deleteMemory, exportAll, getMemories, logOut, updateMe, type Memory,
} from "@/lib/api";
import { COUNTRIES } from "@/lib/countries";

export default function Settings() {
  const router = useRouter();
  const { user, health, setUser } = useSession();
  const [fields, setFields] = useState(user);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [message, setMessage] = useState<{ where: string; text: string } | null>(null);
  const [editing, setEditing] = useState(false);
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

  const profile = [
    ["Name", user.name],
    ["Email", user.email],
    ["Pronouns", user.pronouns],
    ["Country", COUNTRIES.find(({ code }) => code === user.country)?.name],
    ["What brings you here", user.reason],
    ["Saving conversations", user.remember ? "On, encrypted" : "Off"],
  ];

  return (
    <main className="page">
      <h1>Settings</h1>

      <section>
        <h2>Your profile</h2>
        {editing ? (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              const { name, pronouns, country, reason, remember } = fields;
              void attempt("profile", async () => {
                setUser(await updateMe({ name, pronouns, country, reason, remember }));
                setEditing(false);
              }, "Saved.");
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
            <div className="actions">
              <button className="primary">Save changes</button>
              <button type="button" onClick={() => { setEditing(false); setMessage(null); }}>Cancel</button>
            </div>
          </form>
        ) : (
          <>
            <dl className="profile">
              {profile.map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{value || "Not given"}</dd>
                </div>
              ))}
            </dl>
            <div className="actions">
              <button onClick={() => { setFields(user); setMessage(null); setEditing(true); }}>Edit profile</button>
            </div>
          </>
        )}
        {note("profile")}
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
        <h2>Password</h2>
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
        <p><Link href="/forgot">Forgot your password?</Link></p>
      </section>

      <section>
        <h2>Your data</h2>
        <div className="actions">
          <button onClick={() => attempt("data", download)}>Download my data</button>
          <button onClick={() => attempt("data", async () => { await logOut(); router.replace("/"); })}>Log out</button>
        </div>
        {note("data")}
      </section>

      <section>
        <h2>Delete your profile</h2>
        <p>This deletes your profile, login, conversations and memories. It can’t be undone.</p>
        {deleting ? (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              const password = String(new FormData(event.currentTarget).get("password"));
              void attempt("delete", async () => {
                await deleteMe(password);
                router.replace("/");
              });
            }}
          >
            <label>
              Your password, to confirm
              <input name="password" type="password" autoComplete="current-password" required autoFocus />
            </label>
            <div className="actions">
              <button className="end">Delete everything</button>
              <button type="button" onClick={() => { setDeleting(false); setMessage(null); }}>Keep my profile</button>
            </div>
          </form>
        ) : (
          <div className="actions">
            <button className="end" onClick={() => { setMessage(null); setDeleting(true); }}>Delete my profile</button>
          </div>
        )}
        {note("delete")}
      </section>
    </main>
  );
}
