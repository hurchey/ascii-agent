import type { Metadata } from "next";
import { Panel } from "@/components/ascii/panel";
import { SignInButton } from "@/components/console/auth-buttons";

export const metadata: Metadata = {
  title: "login | ascii-agent",
};

export default function LoginPage() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-[64ch] flex-col justify-center px-[2ch]">
      <Panel title="login">
        <p>The console is private. Only the owner can sign in.</p>
        <div className="mt-row">
          <SignInButton />
        </div>
      </Panel>
    </main>
  );
}
