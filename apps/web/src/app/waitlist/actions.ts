"use server";

import { redirect } from "next/navigation";
import { joinWaitlist } from "@/lib/agent-api";
import { WaitlistForm } from "./form";

export async function joinWaitlistAction(formData: FormData) {
  // Browsers accept addresses like "eric@gmail" that the stricter server check rejects.
  const form = WaitlistForm.safeParse(Object.fromEntries(formData));
  if (!form.success) redirect("/waitlist?invalid=1");
  await joinWaitlist(form.data.email, form.data.note);
  redirect("/waitlist?joined=1");
}
