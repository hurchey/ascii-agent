"use client";

import { Button } from "@/components/ascii/button";
import { Panel } from "@/components/ascii/panel";

export default function ConsoleError({ retry }: { error: unknown; retry: () => void }) {
  return (
    <main className="mx-auto flex max-w-[96ch] flex-col gap-row px-[2ch] py-row">
      <Panel title="something broke" className="text-error">
        <p className="text-fg">
          The agent service didn&apos;t respond. It may be restarting. Your last action may not have
          gone through.
        </p>
        <div className="mt-row">
          <Button type="button" onClick={retry}>
            try again
          </Button>
        </div>
      </Panel>
    </main>
  );
}
