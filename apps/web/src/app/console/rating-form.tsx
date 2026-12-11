"use client";

import { useState } from "react";
import { Button } from "@/components/ascii/button";
import { PromptInput } from "@/components/ascii/prompt-input";
import { feedbackAction } from "./actions";
import { PASS_SCORE } from "./feedback-form";

export function RatingForm({ taskId }: { taskId: string }) {
  const [score, setScore] = useState<number | null>(null);
  const needsFeedback = score !== null && score < PASS_SCORE;

  return (
    <form action={feedbackAction} className="flex flex-col">
      <input type="hidden" name="taskId" value={taskId} />
      <PromptInput
        name="feedback"
        aria-label="Feedback"
        required={needsFeedback}
        placeholder={needsFeedback ? "what went wrong? (required)" : "what to do differently..."}
      />
      <fieldset className="mt-row flex flex-wrap gap-x-[2ch]">
        <legend className="sr-only">Score</legend>
        {[1, 2, 3, 4, 5].map((value) => (
          <label key={value}>
            <input
              type="radio"
              name="score"
              value={value}
              required
              onChange={() => setScore(value)}
              className="peer sr-only"
            />
            <span className="inline-block h-row outline-accent peer-checked:bg-accent peer-checked:text-bg peer-focus-visible:outline-1 peer-focus-visible:outline-dashed hover:bg-fg hover:text-bg">
              [ {value} ]
            </span>
          </label>
        ))}
      </fieldset>
      <div className="mt-row">
        <Button type="submit" variant="primary">
          save rating
        </Button>
      </div>
    </form>
  );
}
