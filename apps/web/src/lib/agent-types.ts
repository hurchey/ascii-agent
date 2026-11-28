import { z } from "zod";

export const TaskStatus = z.enum([
  "queued",
  "planning",
  "running",
  "reviewing",
  "awaiting_approval",
  "done",
  "failed",
]);
export type TaskStatus = z.infer<typeof TaskStatus>;

const timestamp = z.iso.datetime({ offset: true });

export const TaskSummary = z.object({
  id: z.uuid(),
  prompt: z.string(),
  status: TaskStatus,
  kind: z.enum(["code", "research"]).nullable(),
  pr_url: z.string().nullable(),
  created_at: timestamp,
});
export type TaskSummary = z.infer<typeof TaskSummary>;

export const TaskEvent = z.object({
  id: z.number(),
  kind: z.enum(["status", "plan", "log", "review", "approval", "result", "error"]),
  message: z.string(),
  created_at: timestamp,
});
export type TaskEvent = z.infer<typeof TaskEvent>;

const Approval = z.object({
  id: z.uuid(),
  reason: z.enum(["merge_pr", "deploy", "spend", "create_agent", "secrets", "give_up"]),
  summary: z.string(),
  status: z.enum(["pending", "approved", "rejected"]),
});

const Grade = z.object({
  id: z.number(),
  grader: z.enum(["reviewer", "human"]),
  attempt: z.number(),
  score: z.number(),
  passed: z.boolean(),
  feedback: z.string(),
});

export const ProfileEntry = z.object({
  id: z.number(),
  content: z.string(),
  source: z.enum(["console", "discord", "approval", "github", "review"]),
  created_at: timestamp,
});
export type ProfileEntry = z.infer<typeof ProfileEntry>;

export const TaskDetail = TaskSummary.extend({
  repo: z.string().nullable(),
  plan: z.string().nullable(),
  result: z.string().nullable(),
  attempts: z.number(),
  events: z.array(TaskEvent),
  approvals: z.array(Approval),
  grades: z.array(Grade),
});
export type TaskDetail = z.infer<typeof TaskDetail>;
