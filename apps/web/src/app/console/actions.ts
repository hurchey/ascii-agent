"use server";

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { z } from "zod";
import {
  chooseVersion,
  createGoal,
  createTask,
  decideApproval,
  giveFeedback,
  setGoalStatus,
  startComparison,
} from "@/lib/agent-api";
import { zComparisonChoice, zGoalStatus } from "@/lib/api/generated/zod.gen";
import { requireOwner } from "@/lib/session";
import { FeedbackForm } from "./feedback-form";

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

const AnswerForm = DecisionForm.omit({ taskId: true }).extend({
  note: z.string().trim().max(4_000),
});

export async function answerAction(formData: FormData) {
  await requireOwner();
  const { approvalId, decision, note } = AnswerForm.parse(Object.fromEntries(formData));
  await decideApproval(approvalId, decision === "approve", note || undefined);
  refresh();
}

const CompareForm = z.object({ taskId: z.uuid() });

const ChoiceForm = z.object({
  taskId: z.uuid(),
  comparisonId: z.uuid(),
  choice: zComparisonChoice,
});

export async function compareAction(formData: FormData) {
  await requireOwner();
  const { taskId } = CompareForm.parse(Object.fromEntries(formData));
  await startComparison(taskId);
  redirect(`/console/tasks/${taskId}`);
}

export async function chooseAction(formData: FormData) {
  await requireOwner();
  const { taskId, comparisonId, choice } = ChoiceForm.parse(Object.fromEntries(formData));
  await chooseVersion(comparisonId, choice);
  redirect(`/console/tasks/${taskId}`);
}
