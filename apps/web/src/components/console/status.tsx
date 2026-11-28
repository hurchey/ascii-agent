import type { TaskStatus } from "@/lib/api/generated";

const STATUS_CLASS: Record<TaskStatus, string> = {
  queued: "text-dim",
  planning: "text-info",
  running: "text-info",
  reviewing: "text-info",
  awaiting_approval: "text-warning",
  done: "text-success",
  failed: "text-error",
};

export function Status({ status }: { status: TaskStatus }) {
  return <span className={STATUS_CLASS[status]}>[{status.replace("_", " ")}]</span>;
}
