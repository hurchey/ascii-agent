import type { Metadata } from "next";
import { Suspense } from "react";
import { Button } from "@/components/ascii/button";
import { Loading, Page, Section } from "@/components/ascii/page";
import { TextLink } from "@/components/ascii/text-link";
import { LinkedText } from "@/components/console/linked-text";
import { LiveEvents } from "@/components/console/live-events";
import { Status } from "@/components/console/status";
import { getTask } from "@/lib/agent-api";
import { requireOwner } from "@/lib/session";
import { decideAction } from "../../actions";
import { ComparisonView } from "../../comparison";
import { RatingForm } from "../../rating-form";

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
  const comparable = task.status === "done" && task.kind === "research";
  const comparison = task.comparisons.at(-1);
  // Showing the original next to A and B would reveal which one it is.
  const picking = comparison?.status === "ready";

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
        <details className="group mt-row">
          <summary className="w-fit cursor-pointer list-none text-dim hover:text-fg">
            <span className="group-open:hidden">[+]</span>
            <span className="hidden group-open:inline">[-]</span> activity
          </summary>
          <div className="mt-row">
            <LiveEvents taskId={task.id} initialEvents={task.events} finished={finished} />
          </div>
        </details>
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

      {task.result && !picking && (
        <Section title="Result">
          <p className="whitespace-pre-wrap">
            <LinkedText text={task.result} />
          </p>
        </Section>
      )}

      {comparable && task.result && (
        <Section title="Another version">
          <ComparisonView
            taskId={task.id}
            original={task.result}
            comparison={comparison}
          />
        </Section>
      )}

      {finished && !rated && (
        <Section title="Rate this result">
          <RatingForm taskId={task.id} />
        </Section>
      )}
    </>
  );
}
