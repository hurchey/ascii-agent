import type { Metadata } from "next";
import { Suspense } from "react";
import { Button } from "@/components/ascii/button";
import { LoadingPanel, Page } from "@/components/ascii/page";
import { Panel } from "@/components/ascii/panel";
import { PromptInput } from "@/components/ascii/prompt-input";
import { TextLink } from "@/components/ascii/text-link";
import { joinWaitlistAction } from "./actions";

export const metadata: Metadata = {
  title: "waitlist | ascii-agent",
};

export default function WaitlistPage({ searchParams }: PageProps<"/waitlist">) {
  return (
    <Page scene="WAITLIST">
      <TextLink href="/" className="w-fit">
        &lt; back home
      </TextLink>
      <Suspense fallback={<LoadingPanel title="join the waitlist" />}>
        <WaitlistForm searchParams={searchParams} />
      </Suspense>
    </Page>
  );
}

async function WaitlistForm({ searchParams }: Pick<PageProps<"/waitlist">, "searchParams">) {
  const { joined } = await searchParams;
  if (joined) {
    return (
      <Panel title="you're on the list">
        <p>Thanks. Invites go out by hand during the beta, to the email you entered.</p>
      </Panel>
    );
  }
  return (
    <Panel title="join the waitlist">
      <p>ascii-agent is invite-only while it&apos;s in beta. Leave your email to get an invite.</p>
      <form action={joinWaitlistAction} className="mt-row flex flex-col">
        <PromptInput
          name="email"
          type="email"
          aria-label="Email"
          placeholder="you@example.com"
          required
        />
        <PromptInput
          name="note"
          aria-label="Note"
          placeholder="what would you use it for? (optional)"
        />
        <div className="mt-row">
          <Button type="submit" variant="primary">
            join the waitlist
          </Button>
        </div>
      </form>
    </Panel>
  );
}
