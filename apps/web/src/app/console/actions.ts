"use server";

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { z } from "zod";
import {
  createGoal,
  createTask,
  decideApproval,
  giveFeedback,
  setGoalStatus,
} from "@/lib/agent-api";
import { zGoalStatus } from "@/lib/api/generated/zod.gen";
import { requireOwner } from "@/lib/session";

const Prompt = z.string().trim().min(1).max(10_000);

export async function createTaskAction(formData: FormData) {
  await requireOwner();
  const task = await createTask(Prompt.parse(formData.get("prompt")));
  redirect(`/console/tasks/${task.id}`);
}

const GoalForm = z.object({
  prompt: Prompt,
  schedule: z.string().trim().min(1).max(200),
});

const GoalStatusForm = z.object({
  goalId: z.uuid(),
  status: zGoalStatus,
});

export async function createGoalAction(formData: FormData) {
  await requireOwner();
  const { prompt, schedule } = GoalForm.parse(Object.fromEntries(formData));
  const goal = await createGoal(prompt, schedule);
  if (!goal) redirect("/console?invalid=schedule");
  redirect(`/console/goals/${goal.id}`);
}

export async function goalStatusAction(formData: FormData) {
  await requireOwner();
  const { goalId, status } = GoalStatusForm.parse(Object.fromEntries(formData));
  await setGoalStatus(goalId, status);
  refresh();
}

const DecisionForm = z.object({
  taskId: z.uuid(),
  approvalId: z.uuid(),
  decision: z.enum(["approve", "reject"]),
});

const FeedbackForm = z.object({
  taskId: z.uuid(),
  score: z.coerce.number().int().min(1).max(5),
  feedback: z.string().trim().max(4_000),
});

export async function feedbackAction(formData: FormData) {
  await requireOwner();
  const { taskId, score, feedback } = FeedbackForm.parse(Object.fromEntries(formData));
  await giveFeedback(taskId, score, feedback);
  redirect(`/console/tasks/${taskId}`);
}

export async function decideAction(formData: FormData) {
  await requireOwner();
  const { taskId, approvalId, decision } = DecisionForm.parse(Object.fromEntries(formData));
  await decideApproval(approvalId, decision === "approve");
  redirect(`/console/tasks/${taskId}`);
}
