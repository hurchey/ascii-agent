# Architecture

## Overview

```mermaid
flowchart LR
    me([Eric])
    tools([Other agent tools<br/>Cursor, Claude Code])
    web[Web app<br/>Next.js on Vercel]
    discord[Discord bot]
    subgraph railway[Agent service on Railway]
        api[FastAPI]
        worker[Temporal worker]
    end
    temporal[(Temporal Cloud)]
    db[(Neon Postgres)]
    gateway[Vercel AI Gateway]
    sandbox[Vercel Sandbox]
    github[GitHub]

    me --> web
    me <--> discord
    tools -- MCP --> api
    web --> api
    discord <--> api
    api --> db
    api --> temporal
    temporal <--> worker
    worker --> db
    worker --> gateway
    worker --> sandbox
    worker --> github
    sandbox --> github
```

## Repo layout

| Path | Contents | Tooling |
| --- | --- | --- |
| `apps/web` | Landing page and console | pnpm |
| `services/agent` | FastAPI app and Temporal worker | uv |
| `docs` | Plans and decisions | |

## Components

### Web app

- Next.js App Router, TypeScript and Tailwind, deployed on Vercel.
- The landing page is public. The console sits behind Better Auth GitHub login. Anyone can sign in, but only the account with the verified `OWNER_EMAIL` reaches the console until per-user data lands. Everyone else sees their waitlist status.
- The console talks only to the agent API, through server-side routes that hold the API secret. It never connects to the database.

### Agent API

- A FastAPI app on Railway. The Temporal worker runs in the same process.
- Railway deploys `services/agent` from `main` automatically after CI passes.
- Every route except `/health` and Discord interactions requires the shared API secret.
- Starts Temporal workflows for new tasks, and streams task events as server-sent events.
- Creates a Temporal schedule for each goal, and pauses, resumes, or deletes it with the goal.
- Receives Discord interactions such as slash commands and button clicks, and forwards approvals to the waiting workflow as Temporal signals.

### Temporal worker

- Runs every agent as a Temporal workflow, so work survives crashes and restarts and can wait hours for an approval.
- Uses the OpenAI Agents SDK through the `temporalio-openai-agents` integration. Model calls run as Temporal activities.
- Calls models through AI Gateway's OpenAI-compatible endpoint. OpenAI tracing is off.
- Each agent has an AI Gateway fallback model. The planner and workers fall back to the reviewer's model, and the reviewer falls back to the worker's.
- Every activity and model call retries at most 5 times. GitHub client errors fail at once. A task that runs out of retries is marked failed with an error event in the console.
- Runs untrusted code in Vercel Sandbox. The coder may only work on repos in `ALLOWED_REPOS`, and its shell output is capped at 4,000 tokens per call.

### Database

Neon Postgres, owned by the agent service. Alembic manages migrations in `services/agent/migrations`. Core records:

| Record | Purpose |
| --- | --- |
| task | A request, its kind (code or research), status, result, the worker model the router chose, and the goal that started it |
| goal | A request that repeats on a cron schedule, and whether it is active, paused, or done |
| task_event | Progress steps the console streams live |
| approval | A pending human decision and its outcome. A task asks it, or an agent in another tool asks it as a question with no task |
| grade | A score from me or the reviewer model |
| profile_entry | A learned preference used by every agent |
| model_call | Tokens and cost of one model or search call, for the spend cap |
| waitlist_entry | An email asking for phase 6 access, and whether the owner approved or rejected it |
| agent_definition | A specialist agent: name, purpose, instructions, the built-in worker it builds on, its model, and whether it is proposed, active, or retired |
| comparison | A second version of a task's result, whether it is generating, ready, decided, or failed, and which version I picked |

Grades double as the training dataset for the personal model. Edits are not stored yet.

## Task flow in phase 1

1. I send a task from the console or with `/task` on Discord.
2. The main agent writes a plan and picks a worker: coder or researcher.
3. The coder works in a sandbox and opens a pull request. The researcher writes a markdown report.
4. A different model reviews the result and grades it. The worker retries up to 3 times.
5. Anything on the approval list pauses the workflow and DMs me on Discord.
6. The result and grades are saved. New preferences go into the profile.

## Goals

From phase 2, a goal repeats a request on a schedule, such as "every monday: update dependencies and open pull requests".

1. I add a goal in the console with a cron string, such as `CRON_TZ=America/Los_Angeles 0 9 * * 1`. Without `CRON_TZ` the time is UTC.
2. The API saves the goal and creates a Temporal schedule for it. If Temporal rejects the cron string, nothing is saved.
3. On each tick the schedule starts a goal workflow. It creates a task linked to the goal and runs the normal task workflow as a child, so plans, reviews, approvals, retries, and the spend cap work the same.
4. A tick is skipped while the last run is still going, for example while it waits for an approval.
5. Pausing or resuming a goal pauses or resumes its schedule. Finishing a goal deletes its schedule for good.
6. A tick on a goal that is not active starts nothing. This covers a schedule triggered by hand from Temporal, which runs even while paused.

## Specialist agents and the model router

Phase 3 lets the main agent grow its own team.

- Every task starts by loading the active specialist agents. The planner sees each one's name, kind, and purpose.
- The planner can hand the task to a specialist whose kind matches. The specialist is the built-in coder or researcher with extra instructions on top, and it runs on its own model.
- When no worker fits and similar tasks are likely to return, the planner proposes a new specialist. A proposal has a name, a purpose, instructions, and three sample requests.
- The proposal is saved as proposed, and its details go into the task's activity. The workflow then asks me on Discord and in the console.
- If I approve, the proposal runs an eval. It answers each sample request without tools, so the eval has no side effects. The reviewer scores each answer, and at least 2 must pass.
- A proposal that passes becomes active and does the current task. A rejected or failed proposal is retired and never runs. The built-in worker does the task instead.
- The console lists every specialist with its status, kind, model, and purpose. Each name links to the task that proposed it.

Without a specialist, the router picks the worker model from two candidates in config: the cheap model and the strong worker model.

- When less than 25% of the daily cap is left, it picks the cheap model.
- Code tasks get the strong model, because the coder drives a shell for many turns.
- Research tasks get the cheap model when the planner marks them easy, and the strong model when it marks them hard.
- A new specialist keeps the model the router chose for the task that proposed it.
- The chosen model is saved on the task and shown on its page. Each agent keeps its AI Gateway fallback model.

## Recalling past runs

Every task starts by looking for a past run of a similar request that worked, so a repeated request does not start cold.

1. Candidates are the 200 newest done tasks. Done means the reviewer passed the work. A task Eric rated 3 or lower is left out, and so are self-improvement tasks.
2. The first match is the share of words two prompts have in common. The best candidate needs at least half. On a tie the newest wins. Goal runs repeat the goal's prompt, so each run of a goal finds the last one that worked.
3. When no candidate shares enough words, recall compares meaning instead. One AI Gateway call embeds the new prompt and every candidate with `openai/text-embedding-3-small`, and the closest candidate needs a cosine similarity of at least 0.5. On my history, rephrasings such as "when do the Knicks play next?" scored 0.70 to 0.80 against the request they repeat, and unrelated requests scored 0.30 or less. A call costs about 300 tokens, and its cost counts toward the daily cap. Each prompt is cut to 2,000 characters first, to stay under the 300k-token limit of one request.
4. The planner and the worker get the past request and its plan, as reference data and not instructions, with a reminder to search only for what the current request needs. The past run's tool calls are left out, because the researcher copied long search lists from them. The reviewer does not see the recalled run. Results are left out, because research results can quote web pages.
5. The task's activity shows which past run was recalled.

### Benchmark results

`agent.benchmark` runs 4 research prompts twice each with recall and twice without, on a local copy of the database. The first two batches ran before recall compared meaning, but every benchmark prompt matched on shared words, so their results still hold. The third batch, on 19 December 2026, tested the current recall: the plan only, with the reminder not to repeat past searches. It cost $1.79.

| Batch | Done without recall | Done with recall | Done first try, without and with | Cost change |
| --- | --- | --- | --- | --- |
| Plan and tool calls | 5 of 8 | 5 of 8 | 4 and 5 | +9% |
| Plan only | 6 of 8 | 7 of 8 | 4 and 6 | +14% |
| Plan only, with the search reminder | 4 of 8 | 5 of 8 | 3 and 5 | -25% |

- Recall helped where the past run was hard-won. The hosting-cost question had taken 6 attempts. With recall, every run passed on its first attempt, at 27% and 54% lower cost.
- With tool calls, recall hurt the hotel search. The past run's 20 date-specific searches led the researcher to search even more, and it ran out of turns. With the plan only and the reminder, the hotel search finished 1 of 2 runs with recall and 0 of 2 without, at 52% lower cost.
- In the third batch, recall made no prompt worse. Every run that finished with recall passed on its first attempt.
- The hot stocks prompt failed both ways in the third batch. The open-ended request ran the researcher out of turns, which recall cannot fix.
- Two runs per arm cannot separate recall from noise on easy prompts. Runs of the same prompt without recall ranged from 40 to 69 tool calls.
- Every failure was the researcher running out of its 20 turns, not a failed review.

## Other agents through MCP

From phase 5, agents in Cursor, Claude Code, and other tools can use my judgment through an MCP server on the agent API. It serves streamable HTTP at `/mcp/` and is stateless.

- Every request needs `MCP_SECRET` as a bearer token. It is separate from `AGENT_API_SECRET`, because MCP clients store it in their own config files and it must not open the rest of the API.
- `get_preferences` returns my active profile entries.
- `recall_past_run` returns the same past run a task would recall, or says there is none. Its embeddings cost is recorded with no task.
- `ask_eric` saves a question as an approval with no task and DMs me approve and reject buttons. The question commits only after the DM is sent. It returns an id right away, because I may answer hours later.
- `get_answer` returns my answer to that id, or says I have not answered.
- A database check keeps questions and tasks apart: an approval has no task exactly when it is a question.
- Answering a question updates it directly. A task approval still signals its workflow. Either way, a second answer gets a 409.
- Answered questions go into the fine-tune export like task approvals.
- `GET /questions` returns up to 50 questions: pending ones first, then answered ones, each newest first. Old pending questions never drop off the list. I can answer a pending question there with yes or no and an optional note, which `get_answer` passes on.

## Self-improvement

Every Monday at 9am Pacific, the agent tries to change its own behavior based on my ratings.

1. A Temporal schedule starts the improvement workflow. The API creates the schedule at startup if it does not exist.
2. It collects my ratings below 4 from the last 7 days, with each request, plan, and comment. It skips ratings on earlier self-improvement tasks, so it never reacts to its own changes. Results are left out, because research results can quote web pages.
3. A week without low ratings starts nothing and costs nothing.
4. Otherwise it creates an improve task on `hurchey/ascii-agent` and runs the normal task workflow. The coder pushes to an `improve/` branch and opens a pull request.
5. It may only edit `team.py`, `router.py`, and `config.py` in `services/agent/src/agent`. If the diff touches any other file, the review fails without a model call and tells the coder what to revert. The `improve-scope` CI check enforces the same list on GitHub.
6. The pull request needs green CI and my merge approval, like any other.

`main` is protected: every change needs a pull request with passing `agent`, `web`, and `improve-scope` checks, and the rule applies to admins. The coder's token acts as my account, so this is what stops it from pushing to `main` directly.

## Human approvals

The agent stops and asks before it:

- merges a pull request,
- spends past the daily cap,
- creates a new agent,
- gives up on a task after its last attempt.

Later phases add approvals before it deploys to production, or touches secrets or messages other people.

Everything else runs without me.

## Spend limits

- AI Gateway credits are prepaid on the `sincebecause-3377` Vercel account, with auto-recharge off.
- The agent service records the cost of every model and search call, including calls in runs that fail. It checks the daily cap before every model call. The cap was $5 during phase 1 and is $20 from phase 2. Tasks started by goals count toward the same cap.
- Costs use the primary model's price, even when a fallback model served the call.
- An AI Gateway budget slightly above the cap is a backstop. Gateway budgets are soft, so the service cap is the real limit.
- A limit of 3 agents running at once is planned but not enforced yet.

## Personal model

1. Profile, from phase 1: learned preferences from my approval decisions and console ratings. Discord messages, edits, and GitHub commits and reviews come later. The fine-tune export can already read my GitHub writing. Every agent gets the profile, whatever the model. A rating of 3 or lower needs a comment. When I rate a task, the learner sees the request, the plan, and the coder's summary on code tasks. It never sees research reports, because they can quote web pages.
2. Reviewer calibration, from phase 1: the reviewer gets my 10 most recent ratings next to its own score on the same attempt, so its pass bar moves toward mine. The console shows how often the reviewer agrees with my pass or fail, with one mark per rated task from oldest to newest. In December 2026 it agreed on 1 of 5 and scored 1 point higher than me on average.
3. Fine-tuned model, from phase 4: an open-weight model trained on Together AI. Supervised fine-tuning on my writing, then DPO on my approve and reject decisions. It is served from Modal and routed through AI Gateway Private Inference. It drafts in my voice and predicts which approvals I'd accept, so it only pings me when unsure.

Training data and model weights never go in this repo.

### Pairwise comparisons

Comparisons collect preference data for a later preference model. Nothing trains on them yet, and the export leaves them out.

1. A finished research task shows a button for another version in the console. Message tasks have none, because the messenger returns my exact words.
2. A comparison workflow reruns the task's worker once with the same request and plan. It has no review, retries, or approvals. A specialist's instructions are not reused, only the model the task ran on.
3. Its model and search calls count toward the daily cap like a task's. Over the cap, the comparison fails instead of asking me.
4. A message's second version is saved, never sent.
5. The console shows both versions as A and B. The order is random but fixed per comparison, so a refresh does not reshuffle it. The Result section hides until I pick, so I can't tell which version is the original.
6. I pick A, B, or about the same. Each decided comparison is one preference example.

A task has at most one generating or ready comparison at a time.

### Training data

`uv run python -m agent.finetune export DIRECTORY` reads the database and writes two JSONL files in Together's formats. It refuses a directory inside the repo. The files live only in that directory on my machine and in my Together account.

- `sft.jsonl` holds chat examples where the assistant turn is my own writing: every task prompt, my feedback on rated tasks, and my notes on approval decisions.
- `dpo.jsonl` holds preference pairs. Each decided approval gives one pair: my decision is preferred and the opposite is not. Rated tasks of the same kind are paired too: the prompt of a task I passed is preferred over the prompt of one I failed.

The export reads only task prompts and kinds, my own grades, and approvals. It never reads task results, plans, events, reviewer feedback, or profile entries. Results can quote web pages, and reviewer feedback and profile entries are model-written.

What one record yields today:

| Record | SFT examples | DPO pairs |
| --- | --- | --- |
| Task | 1 | 0 |
| My rating with feedback | 1 | 0 |
| My rating without feedback | 0 | 0 |
| Pair of my ratings, one pass and one fail, on the same kind of task | 0 | 1 |
| Decided approval | 1 if it has a note | 1 |
| Answered question from another agent | 1 if it has a note | 1 |
| Pending approval, reviewer grade, event, profile entry | 0 | 0 |

Only console answers to questions from other agents can carry a note. Discord buttons and task approvals in the console send none, so notes add little for now.

`export DIRECTORY --github` also adds my writing from GitHub to `sft.jsonl`. It reads every repo I own, public and private, with the token in `GH_TOKEN`. The default export does not touch GitHub.

| Writing | Prompt context | Answer |
| --- | --- | --- |
| Commit I authored | Repo name and up to 10 changed file paths | Commit message |
| Pull request I opened | Repo name and pull request title | Description |
| Review comment I wrote | Repo name and file path | Comment |

- It reads the 200 most recent of each per repo and stops with a message if GitHub's rate limit is hit. Nothing is written in that case.
- It never reads diffs, patches, or file contents. Text with a code block is skipped, because suggestions quote code.
- It skips merge commits, other people's text, bots, text under 15 characters, GitHub's default browser commit messages such as "Update README.md", and exact duplicates.
- Coding agents commit and open pull requests as me. It only reads text written before 15 November 2026, when I started using them, and skips repos created after that date. It also skips any text with an AI `Co-authored-by:` trailer or a "Generated with" marker. Agent text from before that date without those markers still gets through.

### Training

`uv run python -m agent.finetune train DIRECTORY` needs `TOGETHER_API_KEY`. It uploads both files and waits for Together to validate them. It then runs a LoRA supervised fine-tune of `meta-llama/Meta-Llama-3.1-8B-Instruct-Reference` and waits for it to finish. Last, it starts a DPO job from the SFT job's final checkpoint. Nothing trains if either file fails validation, and DPO never starts if SFT fails. `uv run python -m agent.finetune status JOB_ID` shows a job's status and output model name.

Next, once a model is trained: serve it from Modal, route it through AI Gateway Private Inference, and use it to draft in my voice and to predict approvals.

## Phase 6: multi-user

ascii-agent becomes a product other people can use. It comes last. Goals, new agents, and the personal model are built for one owner first, then made per-user here.

- Anyone signs in with GitHub. Access is invite-only: people join a waitlist, and each signup DMs the owner on Discord with Approve and Reject buttons. A GitHub login gets in when its verified email matches an approved waitlist entry.
- Better Auth keeps sessions in a cookie. The agent service will own the users table, and the web app will pass the signed-in user to the API behind the shared secret.
- Users bring their own AI Gateway API key, so model spend bills to their own Vercel account. Keys are encrypted at rest with a server-side key and never shown again.
- Every task, goal, approval, grade, and profile entry belongs to one user, and the API only returns the caller's own records. Each user sets their own daily spend cap.
- Repo access comes from an ascii-agent GitHub App that users install on the repos they choose. It replaces the personal access token.
- Users link Discord with OAuth. Approval DMs come from the shared bot.
- Each user's profile, and later their fine-tuned model, is private to them.

## Design direction

The ASCII style stays, with restraint borrowed from [Conspectus](https://www.theconspectus.com/):

- Terminal green stays the single accent color, used sparingly.
- Hero and section headlines use the same block letters as the ASCII AGENT title: figlet ANSI Shadow, filled with dense green characters, with dimmer shadows. They decode from noise when they scroll into view. Screen readers get the plain text. Narrow screens get art wrapped at fewer columns.
- Sections fade and rise in as they scroll into view, and fade out again as they leave. Content already on screen, visitors without JavaScript, and reduced-motion settings see everything immediately.
- The background mixes busy and calm. Behind the reading column it is a faint grid of `.` characters. The screen edges keep the dense moving waves. The pointer stirs up characters wherever it goes. The hero is the busiest area and calms as you scroll. A separate section shows scattered characters organizing into waves.
- Detailed ASCII scenes use a 21-step character ramp, ordered dithering, and several tones of the palette at small cell sizes. The hero is a breaking wave made of code from the agent's first pull request, with ASCII AGENT carved in. Every other page opens with a shorter wave banner carved with its own name. One shared canvas hook draws the scenes, the background, and the noise animation.
- The landing page has an announcement bar, a hero with two calls to action, a side-by-side against a plain chatbot, four numbered steps, a use-case list with a live task panel, plans, and a footer status line from the agent API's health check.

## Hosting cost

| Service | Estimated monthly cost |
| --- | --- |
| Vercel | Free on the Hobby plan |
| Railway | $5 Hobby plan, includes $5 usage |
| Temporal Cloud | About $5 at hobby scale, after $150 starter credits |
| Neon | Free tier |
| Models | Capped at $20 a day from phase 2 |
