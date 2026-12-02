"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import type { EventKind, EventOut } from "@/lib/api/generated";
import { zEventOut } from "@/lib/api/generated/zod.gen";

const KIND_CLASS: Record<EventKind, string> = {
  status: "text-dim",
  plan: "text-info",
  log: "text-dim",
  review: "text-warning",
  approval: "text-warning",
  result: "text-success",
  error: "text-error",
};

type LiveEventsProps = {
  taskId: string;
  initialEvents: EventOut[];
  finished: boolean;
};

function mergeEvents(snapshot: EventOut[], streamed: EventOut[]): EventOut[] {
  const byId = new Map([...snapshot, ...streamed].map((event) => [event.id, event]));
  return [...byId.values()].sort((a, b) => a.id - b.id);
}

export function LiveEvents({ taskId, initialEvents, finished }: LiveEventsProps) {
  const router = useRouter();
  const [streamed, setStreamed] = useState<EventOut[]>([]);
  // router.refresh() sends a newer snapshot, but the open stream keeps its starting point.
  const startAfter = useRef(initialEvents.at(-1)?.id ?? 0);

  useEffect(() => {
    if (finished) return;
    const source = new EventSource(`/api/tasks/${taskId}/events?after=${startAfter.current}`);
    source.onmessage = (message) => {
      const event = zEventOut.parse(JSON.parse(message.data));
      setStreamed((current) => [...current, event]);
      if (event.kind !== "log") router.refresh();
    };
    source.addEventListener("end", () => {
      source.close();
      router.refresh();
    });
    return () => source.close();
  }, [taskId, finished, router]);

  const events = mergeEvents(initialEvents, streamed);
  if (events.length === 0) return <p className="text-dim">waiting for the first step...</p>;

  return (
    <ol>
      {events.map((event) => (
        <li key={event.id} className="flex gap-col">
          <span className={`w-[10ch] shrink-0 ${KIND_CLASS[event.kind]}`}>{event.kind}</span>
          <span className="whitespace-pre-wrap">{event.message}</span>
        </li>
      ))}
    </ol>
  );
}
