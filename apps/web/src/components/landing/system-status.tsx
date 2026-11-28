import { agentIsHealthy } from "@/lib/agent-api";

export async function SystemStatus() {
  const healthy = await agentIsHealthy();
  return healthy ? (
    <span className="text-success">● all systems operational</span>
  ) : (
    <span className="text-error">○ agent service offline</span>
  );
}
