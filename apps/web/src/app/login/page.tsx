import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { Loading, Page, Section } from "@/components/ascii/page";
import { TextLink } from "@/components/ascii/text-link";
import { SignInButton, SignOutButton } from "@/components/console/auth-buttons";
import { getWaitlistStatus } from "@/lib/agent-api";
import type { WaitlistStatus } from "@/lib/api/generated";
import { currentSession, isOwner } from "@/lib/session";

export const metadata: Metadata = {
  title: "login | ascii-agent",
};

const STATUS_MESSAGE: Record<WaitlistStatus, string> = {
  pending: "is on the waitlist. You can use the console once your invite is approved.",
  approved: "is approved. Invited users get the console in the next release.",
  rejected: "wasn't approved for the beta.",
};

export default function LoginPage() {
  return (
    <Page scene="LOGIN">
      <Section level={1} title="Sign in">
        <Suspense fallback={<Loading />}>
          <Access />
        </Suspense>
      </Section>
    </Page>
  );
}

async function Access() {
  const session = await currentSession();
  if (!session) {
    return (
      <>
        <p>The console is invite-only. Sign in with the GitHub account whose email is on the waitlist.</p>
        <div className="mt-row">
          <SignInButton />
        </div>
      </>
    );
  }
  if (isOwner(session.user)) redirect("/console");
  return (
    <>
      <AccessMessage email={session.user.email} verified={session.user.emailVerified} />
      <div className="mt-row">
        <SignOutButton />
      </div>
    </>
  );
}

async function AccessMessage({ email, verified }: { email: string; verified: boolean }) {
  if (!verified) {
    return <p>GitHub hasn&apos;t verified {email}. Verify it on GitHub, then sign in again.</p>;
  }
  const status = await getWaitlistStatus(email);
  if (!status) {
    return (
      <p>
        {email} isn&apos;t on the waitlist. <TextLink href="/waitlist">Join the waitlist</TextLink>{" "}
        with this email.
      </p>
    );
  }
  return (
    <p>
      {email} {STATUS_MESSAGE[status]}
    </p>
  );
}
