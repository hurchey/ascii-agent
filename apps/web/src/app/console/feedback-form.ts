import { z } from "zod";

export const PASS_SCORE = 4;

export const FeedbackForm = z
  .object({
    taskId: z.uuid(),
    score: z.coerce.number().int().min(1).max(5),
    feedback: z.string().trim().max(4_000),
  })
  .refine(({ score, feedback }) => score >= PASS_SCORE || feedback.length > 0, {
    message: `Scores below ${PASS_SCORE} need feedback`,
    path: ["feedback"],
  });
