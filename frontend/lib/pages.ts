/** Pages in the menu. To bring a hidden page back, set shown to true. */
export const PAGES = [
  { href: "/today", name: "Today", shown: false },
  { href: "/talk", name: "Talk", shown: true },
  { href: "/progress", name: "Progress", shown: false },
];

/** Where people land after logging in. */
export const HOME = "/talk";

export const isShown = (path: string) => PAGES.find((page) => path.startsWith(page.href))?.shown ?? true;
