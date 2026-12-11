import type { GoalStatus, TaskStatus } from "@/lib/api/generated";

const STATUS_CLASS: Record<TaskStatus, string> = {
  queued: "text-dim",
  planning: "text-info",
  running: "text-info",
  reviewing: "text-info",
  awaiting_approval: "text-warning",
  done: "text-success",
  failed: "text-error",
};

const GOAL_STATUS_CLASS: Record<GoalStatus, string> = {
  active: "text-info",
  paused: "text-warning",
  done: "text-success",
};

export function Status({ status }: { status: TaskStatus }) {
  return <span className={STATUS_CLASS[status]}>[{status.replace("_", " ")}]</span>;
}

export function GoalStatusLabel({ status }: { status: GoalStatus }) {
  return <span className={GOAL_STATUS_CLASS[status]}>[{status}]</span>;
}
