import { z } from "zod";

export const NOTE_MAX = 1_000;

export const WaitlistForm = z.object({
  email: z.email(),
  note: z.string().trim().max(NOTE_MAX),
});
