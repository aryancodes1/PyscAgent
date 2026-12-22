import type { Helpline } from "@/lib/api";

export function Helplines({ items, onClose }: { items: Helpline[]; onClose?: () => void }) {
  return (
    <section className="helplines" role="alert" aria-label="People you can talk to now">
      <div className="helplines-head">
        <h2>Talk to a person now</h2>
        {onClose && (
          <button className="quiet" onClick={onClose}>
            Close
          </button>
        )}
      </div>
      <ul>
        {items.map((item) => (
          <li key={item.name}>
            <a href={item.href} {...(item.href.startsWith("http") && { target: "_blank", rel: "noreferrer" })}>
              <strong>{item.contact}</strong>
              <span>
                {item.name}. {item.note}.
              </span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}
