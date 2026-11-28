import "server-only";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { auth } from "@/lib/auth";
import { env } from "@/lib/env";

export async function ownerSession() {
  const session = await auth.api.getSession({ headers: await headers() });
  const isOwner = session?.user.emailVerified && session.user.email === env.OWNER_EMAIL;
  return isOwner ? session : null;
}

export async function requireOwner() {
  const session = await ownerSession();
  if (!session) redirect("/login");
  return session;
}
