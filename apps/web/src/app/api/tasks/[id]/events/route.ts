import type { NextRequest } from "next/server";
import { z } from "zod";
import { streamEvents } from "@/lib/agent-api";
import { ownerSession } from "@/lib/session";

export async function GET(request: NextRequest, context: RouteContext<"/api/tasks/[id]/events">) {
  if (!(await ownerSession())) return new Response("Unauthorized", { status: 401 });

  const id = z.uuid().safeParse((await context.params).id);
  // EventSource sends Last-Event-ID when it reconnects, so resume after the last event it saw.
  const after = z.coerce
    .number()
    .int()
    .nonnegative()
    .safeParse(
      request.headers.get("last-event-id") ?? request.nextUrl.searchParams.get("after") ?? 0,
    );
  if (!id.success || !after.success) return new Response("Bad request", { status: 400 });

  const upstream = await streamEvents(id.data, after.data);
  return new Response(upstream.body, {
    headers: { "Content-Type": "text/event-stream", "Cache-Control": "private, no-store" },
  });
}
