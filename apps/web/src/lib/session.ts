import "server-only";
import type { User } from "better-auth";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { auth } from "@/lib/auth";
import { env } from "@/lib/env";

export async function currentSession() {
  return auth.api.getSession({ headers: await headers() });
}

export function isOwner(user: User) {
  return user.emailVerified && user.email === env.OWNER_EMAIL;
}

export async function ownerSession() {
  const session = await currentSession();
  return session && isOwner(session.user) ? session : null;
}

export async function requireOwner() {
  const session = await ownerSession();
  if (!session) redirect("/login");
  return session;
}
