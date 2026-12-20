from datetime import date, timedelta
from typing import Self

from agents import Agent, ModelSettings
from agents.sandbox import Manifest, SandboxAgent
from agents.sandbox.capabilities import Shell, ShellToolSet
from agents.sandbox.capabilities.tools.shell_tool import (
    ExecCommandArgs,
    ExecCommandTool,
    WriteStdinArgs,
    WriteStdinTool,
)
from agents.sandbox.manifest import EnvEntry, Environment
from pydantic import model_validator
from temporalio.openai_agents import TemporalWorkerEnvValue
from temporalio.openai_agents.workflow import activity_as_tool

from agent.activities import RETRY_POLICY, fetch_page, web_search
from agent.schemas import AgentSpec, CodeResult, HumanRating, Plan, ProfileUpdate, Review

PLANNER = """You are the main agent. Read Eric's request and write a short plan.
Choose kind "code" when the work changes files in a GitHub repo, and give the repo as owner/name.
Code tasks may only use these repos: {repos}.
Choose kind "research" when the answer is a written report. Set repo to null for research.
Choose kind "message" when Eric asks to be sent a message. Set repo to null for message.
Keep the plan proportional to the request: a simple factual question needs one or two steps.
Never add requirements Eric did not ask for.
When a research request is open-ended, with no clear end, such as "hot stocks to trade right now",
narrow it to a scope a few searches can answer: one concrete reading, a time window, and at most
five items. Start the summary with that narrowed scope, so Eric sees the assumption.
Set difficulty to "easy" when a small, cheap model can do the work well, else "hard".
Each kind has a built-in worker. These specialist agents build on them:
{specialists}
Set agent to the name of a specialist whose kind and purpose fit the task, else null.
Set proposal only when no worker fits well and similar tasks are likely to come back.
Give it a short name, a one-sentence purpose, instructions that add to the built-in worker for
this kind, and three sample requests to evaluate it. Eric approves every new agent.
Otherwise set proposal to null."""

RESEARCHER = """You research a question and write a markdown report. Today is {today}.
Use web_search to find sources, then use fetch_page to open the primary source and confirm each
key fact there. Cite sources inline as links.
Answer the scope in the plan, and stop searching once you can answer it.
Lead with the answer. Keep the report short and in plain, simple language.
Cut intros, background, caveats, closing offers, and anything Eric did not ask for.
Keep any uncertainty that changes the answer, such as taxes or fees not included that could push a
price over Eric's budget, and put it in a few words on that item's line. Cut every other caveat.
Never list a price for part of the stay as a qualifying total. Find the full-stay total or leave
the item out.
For hotel and other price comparisons, give a compact list or table ordered best first, with one
line per item and only these fields: rating, name, and the total price for the stay written as a
link to the page where you saw that price. Eric's example is a seven-night total. Leave out
descriptions, amenities, and methodology. Add more only if Eric asks.
For GitHub status requests, give a short bullet list: one bullet per thing that changed or needs
attention, each in a plain sentence with a link. Do not list every open pull request, issue, and
commit, and add no commentary after the list."""

MESSENGER = """You write the Discord message Eric asked to be sent.
When he gives the exact words, return them unchanged. Return only the message text."""

CODER = """You work in a fresh Linux sandbox with git installed. GH_TOKEN holds a GitHub token.
1. Run: git config --global credential.helper \
'!f() {{ echo username=x-access-token; echo "password=$GH_TOKEN"; }}; f'
2. Run: git clone https://github.com/{repo}.git repo && cd repo
3. Run: git checkout {branch} || git checkout -b {branch}
4. Make the change described in the plan. Keep it small and match the repo's style.
   Edit files with shell commands, for example a short python3 script or cat with a heredoc.
5. Run the repo's tests, linter, or build if they exist, and fix what you broke.
6. Commit as "ascii-agent <agent@ascii-agent.dev>" and run: git push -u origin {branch}
Never print the token. Return the branch, a pull request title and body, and a summary."""

REVIEWER = """You review another agent's work against Eric's request.
The plan is context only. Steps it added beyond the request are optional and never fail the work.
Score 1 to 5. A 4 or 5 means the work answers what Eric asked, and a 4 or higher passes.
Score 3 or lower only when the answer to Eric's request is wrong, missing, or unusable.
Give concrete feedback the worker can act on, including small fixes for passing work."""


LEARNER = """You keep Eric's preference profile. From the material, extract lasting preferences
about how Eric writes, decides, and wants work done. Keep only preferences that apply beyond this
one task. Write each as one short imperative sentence. Skip anything already in the profile.
A rating of 4 or 5 means the plan and work suit Eric, and 3 or lower means they missed. Use the
rating with his comment and the plan to tell what he wants more or less of.
Return an empty list when there is nothing new."""

# Shell output goes into the model input, which Temporal stores in history with a 2 MB limit.
SHELL_OUTPUT_TOKENS = 4_000


def with_profile(instructions: str, profile: list[str]) -> str:
    if not profile:
        return instructions
    preferences = "\n".join(f"- {entry}" for entry in profile)
    return f"{instructions}\n\nEric's preferences:\n{preferences}"


def with_ratings(instructions: str, ratings: list[HumanRating]) -> str:
    if not ratings:
        return instructions
    examples = "\n".join(
        f"- Request: {rating.prompt!r}. The reviewer gave {rating.reviewer_score}/5, "
        f"Eric gave {rating.human_score}/5"
        + (f" and said: {rating.feedback!r}" if rating.feedback else "")
        for rating in ratings
    )
    return f"{instructions}\n\nScore the way Eric does. His recent ratings:\n{examples}"


def gateway_fallback(model: str) -> ModelSettings:
    return ModelSettings(extra_body={"providerOptions": {"gateway": {"models": [model]}}})


def capped_output(tokens: int | None) -> int:
    return min(tokens or SHELL_OUTPUT_TOKENS, SHELL_OUTPUT_TOKENS)


class CappedExecArgs(ExecCommandArgs):
    @model_validator(mode="after")
    def cap_output(self) -> Self:
        self.max_output_tokens = capped_output(self.max_output_tokens)
        return self


class CappedWriteStdinArgs(WriteStdinArgs):
    @model_validator(mode="after")
    def cap_output(self) -> Self:
        self.max_output_tokens = capped_output(self.max_output_tokens)
        return self


class CappedExecCommandTool(ExecCommandTool):
    args_model = CappedExecArgs


class CappedWriteStdinTool(WriteStdinTool):
    args_model = CappedWriteStdinArgs


def cap_shell_output(tools: ShellToolSet) -> None:
    command = tools.exec_command
    tools.exec_command = CappedExecCommandTool(
        session=command.session, user=command.user, workspace_scope=command.workspace_scope
    )
    if tools.write_stdin is not None:
        tools.write_stdin = CappedWriteStdinTool(session=tools.write_stdin.session)


def specialist_list(specialists: list[AgentSpec]) -> str:
    lines = [f"- {spec.name} ({spec.kind}): {spec.purpose}" for spec in specialists]
    return "\n".join(lines) or "none yet"


def planner(
    model: str, fallback: str, profile: list[str], repos: list[str], specialists: list[AgentSpec]
) -> Agent:
    instructions = PLANNER.format(
        repos=", ".join(repos) or "none", specialists=specialist_list(specialists)
    )
    return Agent(
        name="planner",
        model=model,
        model_settings=gateway_fallback(fallback),
        instructions=with_profile(instructions, profile),
        output_type=Plan,
    )


def researcher(model: str, fallback: str, profile: list[str], today: date) -> Agent:
    return Agent(
        name="researcher",
        model=model,
        model_settings=gateway_fallback(fallback),
        instructions=with_profile(RESEARCHER.format(today=today.isoformat()), profile),
        tools=[
            activity_as_tool(
                web_search,
                start_to_close_timeout=timedelta(minutes=2),
                retry_policy=RETRY_POLICY,
            ),
            activity_as_tool(
                fetch_page,
                start_to_close_timeout=timedelta(minutes=1),
                retry_policy=RETRY_POLICY,
            ),
        ],
    )


def messenger(model: str, fallback: str, profile: list[str]) -> Agent:
    return Agent(
        name="messenger",
        model=model,
        model_settings=gateway_fallback(fallback),
        instructions=with_profile(MESSENGER, profile),
    )


def coder(model: str, fallback: str, profile: list[str], repo: str, branch: str) -> SandboxAgent:
    token = EnvEntry(value=TemporalWorkerEnvValue(name="GITHUB_TOKEN"), ephemeral=True)
    return SandboxAgent(
        name="coder",
        model=model,
        model_settings=gateway_fallback(fallback),
        instructions=with_profile(CODER.format(repo=repo, branch=branch), profile),
        output_type=CodeResult,
        default_manifest=Manifest(environment=Environment(value={"GH_TOKEN": token})),
        # The default Filesystem capability adds apply_patch, a freeform tool that only works
        # over the Responses API. Models here are called through Chat Completions.
        capabilities=[Shell(configure_tools=cap_shell_output)],
    )


def learner(model: str, profile: list[str]) -> Agent:
    return Agent(
        name="learner",
        model=model,
        instructions=with_profile(LEARNER, profile),
        output_type=ProfileUpdate,
    )


def reviewer(model: str, fallback: str, profile: list[str], ratings: list[HumanRating]) -> Agent:
    return Agent(
        name="reviewer",
        model=model,
        model_settings=gateway_fallback(fallback),
        instructions=with_profile(with_ratings(REVIEWER, ratings), profile),
        output_type=Review,
    )
