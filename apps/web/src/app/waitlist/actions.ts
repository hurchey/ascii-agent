"use server";

import { redirect } from "next/navigation";
import { z } from "zod";
import { joinWaitlist } from "@/lib/agent-api";

const WaitlistForm = z.object({
  email: z.email(),
  note: z.string().trim().max(1_000),
});

export async function joinWaitlistAction(formData: FormData) {
  const { email, note } = WaitlistForm.parse(Object.fromEntries(formData));
  await joinWaitlist(email, note);
  redirect("/waitlist?joined=1");
}
