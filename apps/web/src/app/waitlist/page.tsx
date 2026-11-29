import type { Metadata } from "next";
import { Suspense } from "react";
import { Button } from "@/components/ascii/button";
import { Loading, Page, Section } from "@/components/ascii/page";
import { PromptInput } from "@/components/ascii/prompt-input";
import { TextLink } from "@/components/ascii/text-link";
import { joinWaitlistAction } from "./actions";
import { NOTE_MAX } from "./form";

export const metadata: Metadata = {
  title: "waitlist | ascii-agent",
};

export default function WaitlistPage({ searchParams }: PageProps<"/waitlist">) {
  return (
    <Page scene="WAITLIST">
      <TextLink href="/" className="w-fit">
        &lt; back home
      </TextLink>
      <Suspense fallback={<Loading />}>
        <WaitlistForm searchParams={searchParams} />
      </Suspense>
    </Page>
  );
}

async function WaitlistForm({ searchParams }: Pick<PageProps<"/waitlist">, "searchParams">) {
  const { joined, invalid } = await searchParams;
  if (joined) {
    return (
      <Section level={1} title="You're on the list">
        <p>Thanks. Invites go out by hand during the beta, to the email you entered.</p>
      </Section>
    );
  }
  return (
    <Section level={1} title="Join the waitlist">
      <p>ascii-agent is invite-only while it&apos;s in beta. Leave your email to get an invite.</p>
      {invalid && (
        <p role="alert" className="mt-row text-error">
          That email doesn&apos;t look complete. Check it and try again.
        </p>
      )}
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
          maxLength={NOTE_MAX}
          placeholder="what would you use it for? (optional)"
        />
        <div className="mt-row">
          <Button type="submit" variant="primary">
            join the waitlist
          </Button>
        </div>
      </form>
    </Section>
  );
}
