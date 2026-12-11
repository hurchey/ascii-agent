import type { Metadata } from "next";
import { Suspense } from "react";
import { Loading, Page, Section } from "@/components/ascii/page";
import { TextLink } from "@/components/ascii/text-link";
import { GoalStatusLabel } from "@/components/console/status";
import { TaskList } from "@/components/console/task-list";
import { getGoal } from "@/lib/agent-api";
import { requireOwner } from "@/lib/session";
import { GoalButtons } from "../../goal-buttons";

export const metadata: Metadata = {
  title: "goal | ascii-agent",
};

export default function GoalPage({ params }: PageProps<"/console/goals/[id]">) {
  return (
    <Page scene="GOAL">
      <TextLink href="/console" className="w-fit">
        &lt; back to console
      </TextLink>
      <Suspense fallback={<Loading />}>
        <GoalView params={params} />
      </Suspense>
    </Page>
  );
}

async function GoalView({ params }: Pick<PageProps<"/console/goals/[id]">, "params">) {
  await requireOwner();
  const { id } = await params;
  const goal = await getGoal(id);

  return (
    <>
      <Section level={1} title="Goal">
        <p className="whitespace-pre-wrap">{goal.prompt}</p>
        <p className="mt-row">
          <GoalStatusLabel status={goal.status} />
          <span className="text-dim"> {goal.schedule}</span>
        </p>
        <GoalButtons goalId={goal.id} status={goal.status} />
      </Section>

      <Section title="Runs">
        <TaskList tasks={goal.tasks} />
      </Section>
    </>
  );
}
