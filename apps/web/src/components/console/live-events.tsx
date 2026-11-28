"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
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

export function LiveEvents({ taskId, initialEvents, finished }: LiveEventsProps) {
  const router = useRouter();
  const [events, setEvents] = useState(initialEvents);

  useEffect(() => {
    if (finished) return;
    const after = initialEvents.at(-1)?.id ?? 0;
    const source = new EventSource(`/api/tasks/${taskId}/events?after=${after}`);
    source.onmessage = (message) => {
      const event = zEventOut.parse(JSON.parse(message.data));
      setEvents((current) => [...current, event]);
      if (event.kind !== "log") router.refresh();
    };
    source.addEventListener("end", () => {
      source.close();
      router.refresh();
    });
    return () => source.close();
  }, [taskId, initialEvents, finished, router]);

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
