import { Button } from "@/components/ascii/button";
import type { GoalStatus } from "@/lib/api/generated";
import { goalStatusAction } from "./actions";

const CHANGES: Record<GoalStatus, GoalStatus[]> = {
  active: ["paused", "done"],
  paused: ["active", "done"],
  done: [],
};

const LABEL: Record<GoalStatus, string> = {
  active: "resume",
  paused: "pause",
  done: "finish",
};

export function GoalButtons({ goalId, status }: { goalId: string; status: GoalStatus }) {
  return (
    <form action={goalStatusAction} className="flex shrink-0 gap-x-[2ch]">
      <input type="hidden" name="goalId" value={goalId} />
      {CHANGES[status].map((change) => (
        <Button key={change} type="submit" name="status" value={change}>
          {LABEL[change]}
        </Button>
      ))}
    </form>
  );
}
