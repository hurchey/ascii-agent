```
   ___   _____ _____ _____ _____      ___   _____ _____ _   _ _____
  / _ \ /  ___/  __ \_   _|_   _|    / _ \ |  __ \  ___| \ | |_   _|
 / /_\ \\ `--.| /  \/ | |   | |     / /_\ \| |  \/ |__ |  \| | | |
 |  _  | `--. \ |     | |   | |     |  _  || | __|  __|| . ` | | |
 | | | |/\__/ / \__/\_| |_ _| |_    | | | || |_\ \ |___| |\  | | |
 \_| |_/\____/ \____/\___/ \___/    \_| |_/ \____|____/\_| \_/ \_/
```

A personal multi-agent system with a website built entirely from ASCII. That includes the background, the cursor, and the interface.

A main agent takes my tasks and goals, runs a team of agents that research and write code, and keeps working while I'm away. It asks me on Discord when a decision needs a human. Over time it learns how I write and decide, and trains a personal model on that.

Built in public.

## What it is

- Public landing page: an ASCII "frontier lab" home page that introduces the project.
- Private console: a terminal UI behind GitHub login where I send tasks, watch agents work live, and browse past tasks and results.
- Main agent: plans each task, hands it to a coder, a researcher, or a specialist agent it created, picks a cheap or strong model for the work, and has a different model review the result.
- Discord bot: sends me approval requests with Approve and Reject buttons, and takes quick commands like `/task` and `/status`. `/say` shows me a private preview, then posts the message as the bot in that chat when I press send.
- Personal model: a profile of my preferences that every agent uses, and later a fine-tuned model that writes and judges like me.
- MCP server: agents in Cursor, Claude Code, and other tools can read my preferences, recall past runs that worked, and ask me questions that I answer on Discord or in the console. My answers become training data.

## Direction

Large teams already build general agents that run tasks, so ascii-agent does not compete on that. Its own task runner is the testbed. The product is my judgment: the profile, a reviewer that scores like me, and later a model that predicts my decisions. Any agent tool can use it through MCP. The number that shows whether it works is how often the reviewer agrees with me, shown in the console.

## ASCII style

The site combines two rendering approaches:

- Grid UI: real HTML in a monospace font on a fixed character grid, with box-drawing panels like `┌─┐ │ └─┘`. Inputs, text selection, and screen readers keep working.
- Canvas scenes: full-screen character canvases for the background, the hero, and transitions, plus an ASCII cursor that replaces the mouse pointer.

## Stack

| Part | Tech |
| --- | --- |
| Web | Next.js, TypeScript, Tailwind, Better Auth on Vercel |
| Agent service | Python, FastAPI, OpenAI Agents SDK on Railway |
| Durable execution | Temporal Cloud |
| Models | Vercel AI Gateway |
| Code execution | Vercel Sandbox |
| Database | Neon Postgres |
| Notifications | Discord bot |
| Fine-tuning | Together AI, served from Modal |

See [docs/architecture.md](docs/architecture.md) for how the parts fit together.

## Roadmap

- [x] Phase 0: plan the stack and agent design
- [x] Phase 1: first version
  - [x] ASCII design system: grid, panels, cursor, canvas background
  - [x] Public landing page
  - [x] Console behind GitHub login
  - [x] Main agent with one coder or researcher worker and a reviewer model
  - [x] Discord approvals and commands
  - [x] Task history with grades, and the personal profile
- [x] Phase 2: goals and the autonomous loop
  - [x] Goals that run a task on a cron schedule through Temporal Schedules
  - [x] Pause, resume, and finish goals from the console, with each goal's runs
  - [x] Daily spend cap raised to $20
- [x] Phase 3: main agent creates new agents, with evals and a model router
  - [x] Specialist agents the planner proposes, approved on Discord or in the console
  - [x] An eval the reviewer scores before a new agent goes live
  - [x] A rule-based router that picks the worker model from the plan and the day's spend
  - [x] Weekly pull requests that adjust agent behavior from my low ratings
- [ ] Phase 4: fine-tune the personal model
  - [x] Export my writing and decisions as training data
  - [x] Train command for SFT then DPO on Together AI
  - [ ] First training run
  - [ ] Serve from Modal through AI Gateway Private Inference
  - [ ] Predict which approvals I'd accept
- [ ] Phase 5: my judgment for other agents
  - [x] Recall past runs of similar requests that passed
  - [x] Match by meaning when the words differ
  - [x] Reviewer agreement with my ratings in the console
  - [x] MCP server: preferences, recall, and questions answered on Discord
  - [x] Recall benchmark on a local copy of the database
  - [ ] Recall that helps on every benchmark prompt
  - [x] Show questions from other agents in the console
- [ ] Phase 6: multi-user product
  - [x] Landing page redesign and waitlist
  - [x] GitHub sign-in for everyone, with invites approved from Discord
  - [ ] Per-user data, encrypted AI Gateway keys, and spend caps
  - [ ] GitHub App for repo access and Discord account linking

## Run locally

Requires Node 22 or later, pnpm, [uv](https://docs.astral.sh/uv/), and the [Temporal CLI](https://docs.temporal.io/cli).

```sh
pnpm install
pnpm dev
```

Open http://localhost:3001. The design system lives at `/design`.

The console also needs the agent service and a local Temporal server:

```sh
temporal server start-dev
cd services/agent
uv run alembic upgrade head
uv run uvicorn agent.api:app --env-file .env --port 8000
```

`services/agent/.env` needs `DATABASE_URL`, `AI_GATEWAY_API_KEY`, `GITHUB_TOKEN`, `AGENT_API_SECRET`, `MCP_SECRET`, `ALLOWED_REPOS`, the Vercel Sandbox values `VERCEL_TOKEN`, `VERCEL_PROJECT_ID`, and `VERCEL_TEAM_ID`, and the Discord values `DISCORD_APPLICATION_ID`, `DISCORD_PUBLIC_KEY`, `DISCORD_BOT_TOKEN`, and `DISCORD_OWNER_ID`. Register the Discord commands once with `uv run python -m agent.discord`.

`ALLOWED_REPOS` is a JSON list such as `["hurchey/ascii-agent"]`. Code tasks on any other repo fail. Make `GITHUB_TOKEN` a fine-grained token limited to those repos, and protect their default branches, because the coder holds the token inside the sandbox.

`TOGETHER_API_KEY` is optional. Only the fine-tuning train and status commands need it.

Run the evals with `uv run python -m agent.evals`. They report how often the reviewer agrees with my ratings and run the planner on fixed cases. The planner cases call AI Gateway and cost a few cents. New specialist agents get their own eval inside the task that proposes them.

The recall benchmark runs fixed research prompts with recall and without it, and compares attempts, tool calls, tokens, and cost. It answers approvals itself, so it refuses any database that is not on localhost. Copy the database into a local Postgres first, then point `DATABASE_URL` at the copy:

```sh
uv run --env-file <env file with a localhost DATABASE_URL> python -m agent.benchmark
```

A full run is 16 research tasks and cost about $1.40 in December 2026.

### Use from other agent tools

The agent service serves MCP at `/mcp/`, with the trailing slash. Every request needs `MCP_SECRET` as a bearer token, so give it a different value from `AGENT_API_SECRET`. In Cursor, add this to `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "ascii-agent": {
      "url": "https://<agent service>/mcp/",
      "headers": { "Authorization": "Bearer <MCP_SECRET>" }
    }
  }
}
```

In Claude Code:

```sh
claude mcp add --transport http ascii-agent https://<agent service>/mcp/ --header "Authorization: Bearer <MCP_SECRET>"
```

Any other client that supports streamable HTTP and custom headers works the same way.

Fine-tune the personal model with three commands. The directory must be outside the repo.

```sh
uv run python -m agent.finetune export ~/ascii-agent-training
uv run python -m agent.finetune train ~/ascii-agent-training
uv run python -m agent.finetune status <job id>
```

`export` reads the database and needs no Together key. `train` costs money on Together AI.

Add `--github` to also export your commit messages, pull request descriptions, and review comments from repos you own:

```sh
GH_TOKEN=$(gh auth token) uv run python -m agent.finetune export ~/ascii-agent-training --github
```

`apps/web/.env.development.local` needs `BETTER_AUTH_SECRET`, `BETTER_AUTH_URL`, `OWNER_EMAIL`, `AGENT_API_URL`, `AGENT_API_SECRET`, `GITHUB_CLIENT_ID`, and `GITHUB_CLIENT_SECRET`.

## Status

Building phases 4 and 5.

## License

[MIT](LICENSE)
