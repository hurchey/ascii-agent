import { Button } from "@/components/ascii/button";
import { Panel } from "@/components/ascii/panel";
import { AutoRefresh } from "@/components/console/auto-refresh";
import { LinkedText } from "@/components/console/linked-text";
import type { DecidedComparisonOut, ReadyComparisonOut, TaskDetail } from "@/lib/api/generated";
import { chooseAction, compareAction } from "./actions";

type Comparison = TaskDetail["comparisons"][number];
type Shown = ReadyComparisonOut | DecidedComparisonOut;
type Version = { choice: "original" | "alternative"; text: string };

const LABELS = ["A", "B"];

function versions(original: string, comparison: Shown): Version[] {
  const first: Version = { choice: "original", text: original };
  const second: Version = { choice: "alternative", text: comparison.alternative };
  return comparison.alternative_first ? [second, first] : [first, second];
}

function pickedLabel(shown: Version[], comparison: DecidedComparisonOut): string {
  if (comparison.choice === "same") return "you said they are about the same";
  const index = shown.findIndex((version) => version.choice === comparison.choice);
  return `you picked ${LABELS[index]}`;
}

function CompareButton({ taskId }: { taskId: string }) {
  return (
    <form action={compareAction}>
      <input type="hidden" name="taskId" value={taskId} />
      <Button type="submit">show me another version</Button>
    </form>
  );
}

function Versions({ shown }: { shown: Version[] }) {
  return (
    <div className="grid gap-row md:grid-cols-2">
      {shown.map((version, index) => (
        <Panel key={version.choice} title={LABELS[index]}>
          <p className="whitespace-pre-wrap">
            <LinkedText text={version.text} />
          </p>
        </Panel>
      ))}
    </div>
  );
}

function ChoiceButtons({
  taskId,
  comparisonId,
  shown,
}: {
  taskId: string;
  comparisonId: string;
  shown: Version[];
}) {
  return (
    <form action={chooseAction} className="mt-row flex flex-wrap gap-x-[2ch]">
      <input type="hidden" name="taskId" value={taskId} />
      <input type="hidden" name="comparisonId" value={comparisonId} />
      {shown.map((version, index) => (
        <Button key={version.choice} type="submit" name="choice" value={version.choice}>
          {LABELS[index]} is better
        </Button>
      ))}
      <Button type="submit" name="choice" value="same">
        about the same
      </Button>
    </form>
  );
}

type ComparisonViewProps = {
  taskId: string;
  original: string;
  comparison: Comparison | undefined;
};

export function ComparisonView({ taskId, original, comparison }: ComparisonViewProps) {
  if (comparison === undefined) return <CompareButton taskId={taskId} />;
  switch (comparison.status) {
    case "generating":
      return (
        <p className="text-info">
          writing another version...
          <AutoRefresh />
        </p>
      );
    case "failed":
      return (
        <>
          <p className="text-error">the other version failed</p>
          <CompareButton taskId={taskId} />
        </>
      );
    case "ready": {
      const shown = versions(original, comparison);
      return (
        <>
          <Versions shown={shown} />
          <ChoiceButtons taskId={taskId} comparisonId={comparison.id} shown={shown} />
        </>
      );
    }
    case "decided": {
      const shown = versions(original, comparison);
      return (
        <>
          <Versions shown={shown} />
          <p className="mt-row text-success">{pickedLabel(shown, comparison)}</p>
          <CompareButton taskId={taskId} />
        </>
      );
    }
    default: {
      const unhandled: never = comparison;
      throw new Error(`Unhandled comparison ${JSON.stringify(unhandled)}`);
    }
  }
}
