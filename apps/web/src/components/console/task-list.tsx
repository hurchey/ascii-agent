import Link from "next/link";
import { Status } from "@/components/console/status";
import type { TaskSummary } from "@/lib/api/generated";

export function TaskList({ tasks }: { tasks: TaskSummary[] }) {
  if (tasks.length === 0) return <p className="text-dim">no tasks yet</p>;
  return (
    <ul>
      {tasks.map((task) => (
        <li key={task.id}>
          <Link
            href={`/console/tasks/${task.id}`}
            className="flex gap-col hover:bg-fg hover:text-bg"
          >
            <span className="w-[20ch] shrink-0">
              <Status status={task.status} />
            </span>
            <span className="truncate">{task.prompt}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
