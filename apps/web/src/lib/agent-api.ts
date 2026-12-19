import "server-only";
import { z } from "zod";
import type {
  AgentDefinitionOut,
  ComparisonChoice,
  GoalDetail,
  GoalOut,
  GoalStatus,
  ProfileEntryOut,
  QuestionOut,
  RatedAttempt,
  ReviewOut,
  TaskDetail,
  TaskSummary,
  WaitlistStatus,
} from "@/lib/api/generated";
import {
  zAgentDefinitionOut,
  zGoalDetail,
  zGoalOut,
  zProfileEntryOut,
  zQuestionOut,
  zRatedAttempt,
  zReviewOut,
  zTaskDetail,
  zTaskSummary,
  zWaitlistStatusOut,
} from "@/lib/api/generated/zod.gen";
import { env } from "@/lib/env";

function request(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${env.AGENT_API_URL}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      Authorization: `Bearer ${env.AGENT_API_SECRET}`,
      "Content-Type": "application/json",
    },
  });
}

async function ensureOk(path: string, response: Response): Promise<Response> {
  if (!response.ok) {
    throw new Error(`Agent API ${path} returned ${response.status}: ${await response.text()}`);
  }
  return response;
}

async function call(path: string, init?: RequestInit): Promise<Response> {
  return ensureOk(path, await request(path, init));
}

export async function listTasks(): Promise<TaskSummary[]> {
  const response = await call("/tasks");
  return z.array(zTaskSummary).parse(await response.json());
}

export async function getTask(id: string): Promise<TaskDetail> {
  const response = await call(`/tasks/${id}`);
  return zTaskDetail.parse(await response.json());
}

export async function createTask(prompt: string): Promise<TaskSummary> {
  const response = await call("/tasks", {
    method: "POST",
    body: JSON.stringify({ prompt, source: "console" }),
  });
  return zTaskSummary.parse(await response.json());
}

export async function decideApproval(
  approvalId: string,
  approved: boolean,
  note?: string,
): Promise<void> {
  await call(`/approvals/${approvalId}`, {
    method: "POST",
    body: JSON.stringify({ approved, note }),
  });
}

export async function giveFeedback(taskId: string, score: number, feedback: string): Promise<void> {
  await call(`/tasks/${taskId}/feedback`, {
    method: "POST",
    body: JSON.stringify({ score, feedback }),
  });
}

export async function startComparison(taskId: string): Promise<void> {
  await call(`/tasks/${taskId}/comparisons`, { method: "POST" });
}

export async function chooseVersion(comparisonId: string, choice: ComparisonChoice): Promise<void> {
  await call(`/comparisons/${comparisonId}/choice`, {
    method: "POST",
    body: JSON.stringify({ choice }),
  });
}

export async function listGoals(): Promise<GoalOut[]> {
  const response = await call("/goals");
  return z.array(zGoalOut).parse(await response.json());
}

export async function getGoal(id: string): Promise<GoalDetail> {
  const response = await call(`/goals/${id}`);
  return zGoalDetail.parse(await response.json());
}

export async function createGoal(prompt: string, schedule: string): Promise<GoalOut | null> {
  const response = await request("/goals", {
    method: "POST",
    body: JSON.stringify({ prompt, schedule }),
  });
  // The form already checks the other fields, so a 422 means Temporal rejected the cron string.
  if (response.status === 422) return null;
  return zGoalOut.parse(await (await ensureOk("/goals", response)).json());
}

export async function setGoalStatus(id: string, status: GoalStatus): Promise<void> {
  await call(`/goals/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
}

export async function listReviews(): Promise<ReviewOut[]> {
  const response = await call("/reviews");
  return z.array(zReviewOut).parse(await response.json());
}

export async function listQuestions(): Promise<QuestionOut[]> {
  const response = await call("/questions");
  return z.array(zQuestionOut).parse(await response.json());
}

export async function listAgreement(): Promise<RatedAttempt[]> {
  const response = await call("/agreement");
  return z.array(zRatedAttempt).parse(await response.json());
}

export async function getProfile(): Promise<ProfileEntryOut[]> {
  const response = await call("/profile");
  return z.array(zProfileEntryOut).parse(await response.json());
}

export async function listAgents(): Promise<AgentDefinitionOut[]> {
  const response = await call("/agents");
  return z.array(zAgentDefinitionOut).parse(await response.json());
}

export async function joinWaitlist(email: string, note: string): Promise<void> {
  await call("/waitlist", { method: "POST", body: JSON.stringify({ email, note }) });
}

export async function getWaitlistStatus(email: string): Promise<WaitlistStatus | null> {
  const response = await call(`/waitlist/status?${new URLSearchParams({ email })}`);
  return zWaitlistStatusOut.parse(await response.json()).status;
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
