"use client";

import { useRouter } from "next/navigation";
import { Button } from "@/components/ascii/button";
import { authClient } from "@/lib/auth-client";

export function SignInButton() {
  return (
    <Button
      type="button"
      onClick={() => authClient.signIn.social({ provider: "github", callbackURL: "/console" })}
    >
      sign in with github
    </Button>
  );
}

export function SignOutButton() {
  const router = useRouter();
  return (
    <Button
      type="button"
      onClick={async () => {
        await authClient.signOut();
        router.push("/");
      }}
    >
      sign out
    </Button>
  );
}
