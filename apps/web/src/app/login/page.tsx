import type { Metadata } from "next";
import { Page, Section } from "@/components/ascii/page";
import { SignInButton } from "@/components/console/auth-buttons";

export const metadata: Metadata = {
  title: "login | ascii-agent",
};

export default function LoginPage() {
  return (
    <Page scene="LOGIN">
      <Section level={1} title="Sign in">
        <p>The console is private. Only the owner can sign in.</p>
        <div className="mt-row">
          <SignInButton />
        </div>
      </Section>
    </Page>
  );
}
