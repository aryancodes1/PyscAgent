"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";
import { ApiError, getHealth, getMe, type Health, type User } from "@/lib/api";
import { HOME, isShown, PAGES } from "@/lib/pages";

type Session = { user: User; health: Health; setUser: (user: User) => void };
const Context = createContext<Session | null>(null);

export function useSession() {
  const session = useContext(Context);
  if (!session) throw new Error("useSession is only for pages behind the login");
  return session;
}

/** Lets logged-in people through and sends everyone else to the login page. */
export function SessionGate({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let here = true;
    Promise.all([getMe(), getHealth()])
      .then(([me, state]) => {
        if (!here) return;
        setUser(me);
        setHealth(state);
      })
      .catch((error: ApiError) => {
        if (!here) return;
        if (error.status === 401) router.replace("/login");
        else setProblem(error.message);
      });
    return () => {
      here = false;
    };
  }, [router]);

  const allowed = isShown(path);
  useEffect(() => {
    if (!allowed) router.replace(HOME);
  }, [allowed, router]);

  // The account page is for managing things, so it sits after the pages people use daily.
  const menu = [...PAGES.filter((page) => page.shown), { href: "/you", name: "Account" }];

  return (
    <>
      <a className="skip" href="#content">Skip to content</a>
      <nav className="site" aria-label="Main">
        {menu.map(({ href, name }) => (
          <Link key={href} href={href} aria-current={path.startsWith(href) ? "page" : undefined}>
            {name}
          </Link>
        ))}
      </nav>
      <div id="content">
        {user && health && allowed ? (
          <Context value={{ user, health, setUser }}>{children}</Context>
        ) : (
          problem && <p className="notice page" role="alert">{problem}</p>
        )}
      </div>
    </>
  );
}
