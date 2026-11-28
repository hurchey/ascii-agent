import "server-only";
import { z } from "zod";

const ServerEnv = z.object({
  AGENT_API_URL: z.url(),
  AGENT_API_SECRET: z.string().min(32),
  OWNER_EMAIL: z.email(),
  GITHUB_CLIENT_ID: z.string().min(1),
  GITHUB_CLIENT_SECRET: z.string().min(1),
});

export const env = ServerEnv.parse(process.env);
