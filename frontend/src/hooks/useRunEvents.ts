import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useReducer } from "react";

import { type RunEvent, fetchEventsAfter } from "@/api/runs";

const STATE_CHANGING = new Set([
  "stage_started",
  "stage_completed",
  "gate_waiting",
  "gate_decided",
  "cost_update",
  "paused",
  "resumed",
  "cancelled",
  "failed",
  "retrying",
  "delivered",
]);
export const POLL_MS = 3000;
const MAX_SSE_ERRORS = 3;

/** Append events in id order, ignoring ones already seen (SSE reconnects, polling overlap). */
export function mergeEvents(current: RunEvent[], incoming: RunEvent[]): RunEvent[] {
  const lastId = current.at(-1)?.id ?? 0;
  const fresh = incoming.filter((e) => e.id > lastId).sort((a, b) => a.id - b.id);
  return fresh.length ? [...current, ...fresh] : current;
}

type Action = { type: "add"; events: RunEvent[] } | { type: "mode"; mode: Mode };
type Mode = "connecting" | "live" | "polling" | "closed";
interface State {
  events: RunEvent[];
  mode: Mode;
}

function reducer(state: State, action: Action): State {
  if (action.type === "add") {
    const events = mergeEvents(state.events, action.events);
    return events === state.events ? state : { ...state, events };
  }
  return { ...state, mode: action.mode };
}

/** Live run events over SSE, falling back to polling every 3 s if the stream keeps failing. */
export function useRunEvents(runId: string) {
  const qc = useQueryClient();
  const [state, dispatch] = useReducer(reducer, { events: [], mode: "connecting" });

  useEffect(() => {
    let lastId = 0;
    let errors = 0;
    let timer: ReturnType<typeof setInterval> | undefined;
    let source: EventSource | undefined;
    const receive = (events: RunEvent[]) => {
      if (!events.length) return;
      lastId = Math.max(lastId, ...events.map((e) => e.id));
      dispatch({ type: "add", events });
      if (events.some((e) => STATE_CHANGING.has(e.type))) {
        void qc.invalidateQueries({ queryKey: ["run", runId] });
      }
    };
    const startPolling = () => {
      dispatch({ type: "mode", mode: "polling" });
      const tick = () => {
        fetchEventsAfter(runId, lastId).then(receive, () => undefined);
      };
      tick();
      timer = setInterval(tick, POLL_MS);
    };

    if (typeof EventSource === "undefined") {
      startPolling();
    } else {
      source = new EventSource(`/api/v1/runs/${encodeURIComponent(runId)}/events/stream`);
      source.addEventListener("open", () => {
        errors = 0;
        dispatch({ type: "mode", mode: "live" });
      });
      source.addEventListener("run_event", (msg) => {
        receive([JSON.parse((msg as MessageEvent<string>).data) as RunEvent]);
      });
      source.addEventListener("end", () => {
        source?.close();
        dispatch({ type: "mode", mode: "closed" });
      });
      source.addEventListener("error", () => {
        errors += 1;
        if (errors >= MAX_SSE_ERRORS) {
          source?.close();
          startPolling();
        }
      });
    }
    return () => {
      source?.close();
      if (timer) clearInterval(timer);
    };
  }, [runId, qc]);

  return state;
}
