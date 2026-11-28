import { z } from "zod";
import { ProfileEntry, TaskDetail, TaskSummary } from "@/lib/agent-types";
import { env } from "@/lib/env";

async function call(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(`${env.AGENT_API_URL}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      Authorization: `Bearer ${env.AGENT_API_SECRET}`,
      "Content-Type": "application/json",
    },
  });
  if (!response.ok) {
    throw new Error(`Agent API ${path} returned ${response.status}: ${await response.text()}`);
  }
  return response;
}

export async function listTasks(): Promise<TaskSummary[]> {
  const response = await call("/tasks");
  return z.array(TaskSummary).parse(await response.json());
}

export async function getTask(id: string): Promise<TaskDetail> {
  const response = await call(`/tasks/${id}`);
  return TaskDetail.parse(await response.json());
}

export async function createTask(prompt: string): Promise<TaskSummary> {
  const response = await call("/tasks", {
    method: "POST",
    body: JSON.stringify({ prompt, source: "console" }),
  });
  return TaskSummary.parse(await response.json());
}

export async function decideApproval(approvalId: string, approved: boolean): Promise<void> {
  await call(`/approvals/${approvalId}`, {
    method: "POST",
    body: JSON.stringify({ approved }),
  });
}

export async function giveFeedback(taskId: string, score: number, feedback: string): Promise<void> {
  await call(`/tasks/${taskId}/feedback`, {
    method: "POST",
    body: JSON.stringify({ score, feedback }),
  });
}

export async function getProfile(): Promise<ProfileEntry[]> {
  const response = await call("/profile");
  return z.array(ProfileEntry).parse(await response.json());
}

export async function joinWaitlist(email: string, note: string): Promise<void> {
  await call("/waitlist", { method: "POST", body: JSON.stringify({ email, note }) });
}

export async function agentIsHealthy(): Promise<boolean> {
  try {
    const response = await fetch(`${env.AGENT_API_URL}/health`, {
      cache: "no-store",
      signal: AbortSignal.timeout(3_000),
    });
    return response.ok;
  } catch {
    // An unreachable agent service is the "offline" state the footer reports.
    return false;
  }
}

export async function streamEvents(taskId: string, after: number): Promise<Response> {
  return call(`/tasks/${taskId}/events?after=${after}`);
}
