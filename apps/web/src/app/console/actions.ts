"use server";

import { redirect } from "next/navigation";
import { z } from "zod";
import { createTask, decideApproval } from "@/lib/agent-api";
import { requireOwner } from "@/lib/session";

const Prompt = z.string().trim().min(1).max(10_000);

export async function createTaskAction(formData: FormData) {
  await requireOwner();
  const task = await createTask(Prompt.parse(formData.get("prompt")));
  redirect(`/console/tasks/${task.id}`);
}

const DecisionForm = z.object({
  taskId: z.uuid(),
  approvalId: z.uuid(),
  decision: z.enum(["approve", "reject"]),
});

export async function decideAction(formData: FormData) {
  await requireOwner();
  const { taskId, approvalId, decision } = DecisionForm.parse(Object.fromEntries(formData));
  await decideApproval(approvalId, decision === "approve");
  redirect(`/console/tasks/${taskId}`);
}
