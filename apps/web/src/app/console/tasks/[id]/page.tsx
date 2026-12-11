import type { Metadata } from "next";
import { Suspense } from "react";
import { Button } from "@/components/ascii/button";
import { Loading, Page, Section } from "@/components/ascii/page";
import { PromptInput } from "@/components/ascii/prompt-input";
import { TextLink } from "@/components/ascii/text-link";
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
    <Page scene="TASK">
      <TextLink href="/console" className="w-fit">
        &lt; back to console
      </TextLink>
      <Suspense fallback={<Loading />}>
        <TaskView params={params} />
      </Suspense>
    </Page>
  );
}

async function TaskView({ params }: Pick<PageProps<"/console/tasks/[id]">, "params">) {
  await requireOwner();
  const { id } = await params;
  const task = await getTask(id);
  const pending = task.approvals.filter((approval) => approval.status === "pending");
  const finished = task.status === "done" || task.status === "failed";
  const rated = task.grades.some((grade) => grade.grader === "human");

  return (
    <>
      <Section level={1} title="Task">
        <p className="whitespace-pre-wrap">{task.prompt}</p>
        <p className="mt-row">
          <Status status={task.status} />
          <span className="text-dim">
            {" "}
            {task.kind ?? "unplanned"} · attempt {task.attempts}
            {task.repo && ` · ${task.repo}`}
            {task.worker_model && ` · ${task.worker_model}`}
          </span>
        </p>
        {task.pr_url && <TextLink href={task.pr_url}>{task.pr_url}</TextLink>}
      </Section>

      {pending.length > 0 && (
        <Section title="Needs you" className="text-warning">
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
        </Section>
      )}

      {task.plan && (
        <Section title="Plan">
          <p className="whitespace-pre-wrap">{task.plan}</p>
        </Section>
      )}

      <Section title="Activity">
        <LiveEvents taskId={task.id} initialEvents={task.events} finished={finished} />
      </Section>

      {task.grades.length > 0 && (
        <Section title="Reviews">
          <ul>
            {task.grades.map((grade) => (
              <li key={grade.id}>
                <span className={grade.passed ? "text-success" : "text-error"}>
                  {grade.grader === "human" ? "you" : `#${grade.attempt}`} {grade.score}/5
                </span>{" "}
                {grade.feedback}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {task.result && (
        <Section title="Result">
          <p className="whitespace-pre-wrap">{task.result}</p>
        </Section>
      )}

      {finished && !rated && (
        <Section title="Rate this result">
          <form action={feedbackAction} className="flex flex-col">
            <input type="hidden" name="taskId" value={task.id} />
            <PromptInput
              name="feedback"
              aria-label="Feedback"
              placeholder="what to do differently..."
            />
            <fieldset className="mt-row flex flex-wrap gap-x-[2ch]">
              <legend className="sr-only">Score</legend>
              {[1, 2, 3, 4, 5].map((score) => (
                <label key={score}>
                  <input type="radio" name="score" value={score} required className="peer sr-only" />
                  <span className="inline-block h-row outline-accent peer-checked:bg-accent peer-checked:text-bg peer-focus-visible:outline-1 peer-focus-visible:outline-dashed hover:bg-fg hover:text-bg">
                    [ {score} ]
                  </span>
                </label>
              ))}
            </fieldset>
            <div className="mt-row">
              <Button type="submit" variant="primary">
                save rating
              </Button>
            </div>
          </form>
        </Section>
      )}
    </>
  );
}
