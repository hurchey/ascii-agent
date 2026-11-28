"use client";

import { Button } from "@/components/ascii/button";
import { Page, Section } from "@/components/ascii/page";

export default function ConsoleError({ retry }: { error: unknown; retry: () => void }) {
  return (
    <Page scene="ERROR">
      <Section level={1} title="Something broke" className="text-error">
        <p className="text-fg">
          The agent service didn&apos;t respond. It may be restarting. Your last action may not have
          gone through.
        </p>
        <div className="mt-row">
          <Button type="button" onClick={retry}>
            try again
          </Button>
        </div>
      </Section>
    </Page>
  );
}
