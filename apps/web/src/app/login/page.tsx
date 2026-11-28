import type { Metadata } from "next";
import { Page } from "@/components/ascii/page";
import { Panel } from "@/components/ascii/panel";
import { SignInButton } from "@/components/console/auth-buttons";

export const metadata: Metadata = {
  title: "login | ascii-agent",
};

export default function LoginPage() {
  return (
    <Page scene="LOGIN">
      <Panel title="login">
        <p>The console is private. Only the owner can sign in.</p>
        <div className="mt-row">
          <SignInButton />
        </div>
      </Panel>
    </Page>
  );
}
