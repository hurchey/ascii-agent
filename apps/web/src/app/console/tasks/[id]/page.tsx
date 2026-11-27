import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { Button } from "@/components/ascii/button";
import { Panel } from "@/components/ascii/panel";
import { PromptInput } from "@/components/ascii/prompt-input";
import { LiveEvents } from "@/components/console/live-events";
import { Status } from "@/components/console/status";
import { getTask } from "@/lib/agent-api";
import { requireOwner } from "@/lib/session";
import { decideAction, feedbackAction } from "../../actions";

export const metadata: Metadata = {
  title: "task | ascii-agent",
};

export default function TaskPage({ params }: PageProps<"/console/tasks/[id]">) {
  return (
    <main className="mx-auto flex max-w-[96ch] flex-col gap-row px-[2ch] py-row">
      <Link href="/console" className="w-fit text-accent hover:bg-accent hover:text-bg">
        &lt; back to console
      </Link>
      <Suspense
        fallback={
          <Panel title="task">
            <p className="text-dim">loading...</p>
          </Panel>
        }
      >
        <TaskView params={params} />
      </Suspense>
    </main>
  );
}

async function TaskView({ params }: Pick<PageProps<"/console/tasks/[id]">, "params">) {
  await requireOwner();
  const { id } = await params;
  const task = await getTask(id);
  const pending = task.approvals.filter((approval) => approval.status === "pending");
  const finished = task.status === "done" || task.status === "failed";

  return (
    <>
      <Panel title="task">
        <p className="whitespace-pre-wrap">{task.prompt}</p>
        <p className="mt-row">
          <Status status={task.status} />
          <span className="text-dim">
            {" "}
            {task.kind ?? "unplanned"} · attempt {task.attempts}
            {task.repo && ` · ${task.repo}`}
          </span>
        </p>
        {task.pr_url && (
          <a href={task.pr_url} className="text-accent underline hover:bg-accent hover:text-bg">
            {task.pr_url}
          </a>
        )}
      </Panel>

      {pending.length > 0 && (
        <Panel title="needs you" className="text-warning">
          {pending.map((approval) => (
            <form key={approval.id} action={decideAction} className="flex flex-col">
              <input type="hidden" name="taskId" value={task.id} />
              <input type="hidden" name="approvalId" value={approval.id} />
              <p className="text-fg">{approval.summary}</p>
              <div className="flex gap-x-[2ch]">
                <Button type="submit" name="decision" value="approve">
                  approve
                </Button>
                <Button type="submit" name="decision" value="reject">
                  reject
                </Button>
              </div>
            </form>
          ))}
        </Panel>
      )}

      {task.plan && (
        <Panel title="plan">
          <p className="whitespace-pre-wrap">{task.plan}</p>
        </Panel>
      )}

      <Panel title="activity">
        <LiveEvents taskId={task.id} initialEvents={task.events} finished={finished} />
      </Panel>

      {task.grades.length > 0 && (
        <Panel title="reviews">
          <ul>
            {task.grades.map((grade) => (
              <li key={grade.attempt}>
                <span className={grade.passed ? "text-success" : "text-error"}>
                  #{grade.attempt} {grade.score}/5
                </span>{" "}
                {grade.feedback}
              </li>
            ))}
          </ul>
        </Panel>
      )}

      {task.result && (
        <Panel title="result">
          <p className="whitespace-pre-wrap">{task.result}</p>
        </Panel>
      )}

      {finished && (
        <Panel title="rate this result">
          <form action={feedbackAction} className="flex flex-col">
            {/* A disabled default button stops Enter in the text box from submitting a score. */}
            <button type="submit" disabled hidden aria-hidden />
            <input type="hidden" name="taskId" value={task.id} />
            <PromptInput
              name="feedback"
              aria-label="Feedback"
              placeholder="what to do differently..."
            />
            <div className="mt-row flex flex-wrap gap-x-[2ch]">
              {[1, 2, 3, 4, 5].map((score) => (
                <Button key={score} type="submit" name="score" value={score}>
                  {score}
                </Button>
              ))}
            </div>
          </form>
        </Panel>
      )}
    </>
  );
}
