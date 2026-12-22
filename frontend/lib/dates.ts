/** "2026-12-22" as that calendar day, whatever the time zone. */
export const day = (date: string) => new Date(`${date}T12:00:00`);

export const longDay = (date: Date) =>
  date.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
export const shortDay = (date: Date) => date.toLocaleDateString(undefined, { day: "numeric", month: "short" });
export const clock = (date: Date) => date.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
