import type { RunEvent } from "@/api/runs";

const TIME = new Intl.DateTimeFormat(undefined, { timeStyle: "medium" });

export function EventLog({ events, mode }: { events: RunEvent[]; mode: string }) {
  return (
    <section aria-labelledby="events-heading">
      <h2 id="events-heading" className="text-lg font-semibold">
        Live log <span className="text-sm font-normal text-neutral-600">({mode})</span>
      </h2>
      {/* role="log" lives on a wrapper: on the <ol> itself it would strip list semantics. */}
      <div
        role="log"
        aria-live="polite"
        aria-labelledby="events-heading"
        className="mt-2 max-h-80 overflow-y-auto rounded border border-neutral-200 p-2 text-sm"
      >
        <ol>
          {events.length === 0 && <li className="text-neutral-600">No events yet.</li>}
          {events.map((e) => (
            <li key={e.id} className="py-0.5">
              <time dateTime={e.created_at} className="mr-2 text-neutral-600">
                {TIME.format(new Date(e.created_at))}
              </time>
              <span className="mr-2 font-mono text-xs">{e.type}</span>
              {e.message}
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
