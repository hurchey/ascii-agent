from collections.abc import Awaitable, Callable
from datetime import timedelta
from functools import partial
from typing import Any, assert_never, overload
from uuid import UUID

from temporalio import workflow
from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    from agents import (
        Agent,
        ModelResponse,
        RunConfig,
        RunContextWrapper,
        RunHooks,
        Runner,
        RunResult,
        Tool,
        TResponseInputItem,
    )
    from agents.extensions.sandbox.vercel import VercelSandboxClientOptions
    from agents.sandbox import SandboxRunConfig
    from agents.tool_context import ToolContext
    from temporalio.openai_agents.workflow import temporal_sandbox_client

    from agent import activities, comparisons, evals, recall, router, specialists, team
    from agent.models import (
        AgentStatus,
        ApprovalReason,
        EventKind,
        Grader,
        ProfileSource,
        TaskKind,
        TaskSource,
        TaskStatus,
    )
    from agent.schemas import (
        AgentDefinitionInput,
        AgentProposal,
        AgentSpec,
        AgentStatusInput,
        AlternativeInput,
        ApprovalInput,
        ApprovalNotice,
        CodeResult,
        ComparisonInput,
        Decision,
        EventInput,
        GoalTaskInput,
        GradeInput,
        HumanRating,
        Learning,
        Plan,
        ProfileEntriesInput,
        ProfileUpdate,
        PullRequestInput,
        Review,
        RouteInput,
        TaskUpdate,
        UsageInput,
        WorkflowInput,
        task_workflow_id,
    )

MAX_ATTEMPTS = 3
MAX_TURNS = 20
# Messages are sent only after review passes, so the reviewer must not ask for proof of sending.
MESSAGE_WORK_LABEL = (
    "Work (the exact message text. The system DMs it to Eric on Discord as soon as this review "
    "passes, so judge only the text)"
)
ACTIVITY_TIMEOUT = timedelta(minutes=2)
SANDBOX_TIMEOUT = timedelta(minutes=30)
REVIEW_DIFF_LIMIT = 60_000
TOOL_LOG_LIMIT = 300
# Histories recorded before this patch priced each run once, after it succeeded.
USAGE_PER_MODEL_CALL = "usage-per-model-call"
# Histories recorded before this patch always ran the built-in worker on the configured model.
AGENT_DEFINITIONS = "agent-definitions"
# Histories recorded before this patch planned without a past run.
RECALL_PAST_RUN = "recall-past-run"
# The sandbox holds a GitHub token, so it may only reach GitHub and package registries.
SANDBOX_ALLOWED_HOSTS = [
    "github.com",
    "api.github.com",
    "codeload.github.com",
    "objects.githubusercontent.com",
    "raw.githubusercontent.com",
    "pypi.org",
    "files.pythonhosted.org",
    "registry.npmjs.org",
]


_NO_ARG = object()


@overload
async def run_activity[R](fn: Callable[[], Awaitable[R]]) -> R: ...
@overload
async def run_activity[A, R](fn: Callable[[A], Awaitable[R]], arg: A) -> R: ...
async def run_activity(fn: Callable[..., Awaitable[Any]], arg: Any = _NO_ARG) -> Any:
    args = [] if arg is _NO_ARG else [arg]
    return await workflow.execute_activity(
        fn,
        args=args,
        start_to_close_timeout=ACTIVITY_TIMEOUT,
        retry_policy=activities.RETRY_POLICY,
    )


async def record_usage(task_id: UUID, agent: Agent, result: RunResult) -> None:
    usage = result.context_wrapper.usage
    await run_activity(
        activities.record_usage,
        UsageInput(
            task_id=task_id,
            model=str(agent.model),
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
        ),
    )


class UsageHooks(RunHooks[Any]):
    def __init__(self, task_id: UUID) -> None:
        self._task_id = task_id

    async def on_llm_end(
        self, context: RunContextWrapper[Any], agent: Agent[Any], response: ModelResponse
    ) -> None:
        await run_activity(
            activities.record_usage,
            UsageInput(
                task_id=self._task_id,
                model=str(agent.model),
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
            ),
        )


class BudgetHooks(UsageHooks):
    def __init__(self, task_id: UUID, check_budget: Callable[[], Awaitable[None]]) -> None:
        super().__init__(task_id)
        self._check_budget = check_budget

    async def on_llm_start(
        self,
        context: RunContextWrapper[Any],
        agent: Agent[Any],
        system_prompt: str | None,
        input_items: list[TResponseInputItem],
    ) -> None:
        await self._check_budget()


class TaskHooks(BudgetHooks):
    def __init__(
        self,
        task_id: UUID,
        check_budget: Callable[[], Awaitable[None]],
        log: Callable[[str], Awaitable[None]],
    ) -> None:
        super().__init__(task_id, check_budget)
        self._log = log

    async def on_tool_start(
        self, context: RunContextWrapper[Any], agent: Agent[Any], tool: Tool
    ) -> None:
        arguments = context.tool_arguments if isinstance(context, ToolContext) else ""
        await self._log(f"{agent.name} {tool.name} {arguments}"[:TOOL_LOG_LIMIT])


def work_brief(prompt: str, plan_text: str) -> str:
    return f"Request:\n{prompt}\n\nPlan:\n{plan_text}"


def with_recall(text: str, note: str | None) -> str:
    return f"{text}\n\n{note}" if note else text


def learned_message(entries: list[str]) -> str:
    return "learned:\n" + "\n".join(entries) if entries else "learned nothing new"


async def learn(learning: Learning) -> list[str]:
    profile = await run_activity(activities.load_profile)
    agent = team.learner(learning.model, profile)
    if workflow.patched(USAGE_PER_MODEL_CALL):
        result = await Runner.run(agent, learning.material, hooks=UsageHooks(learning.task_id))
    else:
        result = await Runner.run(agent, learning.material)
        await record_usage(learning.task_id, agent, result)
    entries = result.final_output_as(ProfileUpdate, raise_if_incorrect_type=True).entries
    if entries:
        await run_activity(
            activities.save_profile_entries,
            ProfileEntriesInput(task_id=learning.task_id, source=learning.source, entries=entries),
        )
    return entries


@workflow.defn
class LearnWorkflow:
    @workflow.run
    async def run(self, learning: Learning) -> list[str]:
        entries = await learn(learning)
        if workflow.patched("log-learning"):
            await run_activity(
                activities.add_event,
                EventInput(
                    task_id=learning.task_id, kind=EventKind.LOG, message=learned_message(entries)
                ),
            )
        return entries


@workflow.defn
class TaskWorkflow:
    def __init__(self) -> None:
        self._decisions: dict[UUID, Decision] = {}
        self._decisions_made: list[str] = []
        self._over_cap_approved = False
        self._specialist: AgentSpec | None = None

    @workflow.signal
    def decide(self, decision: Decision) -> None:
        self._decisions[decision.approval_id] = decision

    @workflow.run
    async def run(self, input: WorkflowInput) -> None:
        self._input = input
        try:
            await self._run_task()
        except Exception as error:
            cause: BaseException = error
            while cause.__cause__ is not None:
                cause = cause.__cause__
            await self._event(EventKind.ERROR, str(cause))
            await self._update(status=TaskStatus.FAILED)
            raise ApplicationError(f"Task failed: {cause}", non_retryable=True) from error

    async def _run_task(self) -> None:
        snapshot = await run_activity(activities.get_task, self._input.task_id)
        prompt = snapshot.prompt
        self._improving = snapshot.source == TaskSource.IMPROVE
        self._outside_scope: list[str] = []
        self._profile = await run_activity(activities.load_profile)
        routed = workflow.patched(AGENT_DEFINITIONS)
        active = await run_activity(specialists.list_active_agents) if routed else []
        self._ratings: list[HumanRating] = []
        if workflow.patched("reviewer-ratings"):
            self._ratings = await run_activity(activities.load_human_ratings)
        self._recall: str | None = None
        if workflow.patched(RECALL_PAST_RUN):
            recalled = await run_activity(recall.recall_run, prompt)
            if recalled is not None:
                self._recall = recalled.note
                await self._event(EventKind.LOG, f"recalled past run {recalled.task_id}")

        models = self._input.models
        self._worker_model = models.worker
        await self._update(status=TaskStatus.PLANNING)
        plan = await self._run_agent(
            team.planner(
                models.planner, models.reviewer, self._profile, self._input.allowed_repos, active
            ),
            with_recall(prompt, self._recall),
            Plan,
        )
        plan_text = "\n".join([plan.summary, *(f"{i}. {s}" for i, s in enumerate(plan.steps, 1))])
        await self._update(kind=plan.kind, repo=plan.repo, plan=plan_text)
        await self._event(EventKind.PLAN, plan_text)
        if (
            plan.repo is not None
            and workflow.patched("allowed-repos")
            and plan.repo not in self._input.allowed_repos
        ):
            raise ApplicationError(f"{plan.repo} is not in ALLOWED_REPOS", non_retryable=True)
        if routed:
            await self._route(plan, active)

        attempts = 0
        pr_url: str | None = None
        feedback: str | None = None
        while True:
            passed = False
            for _ in range(MAX_ATTEMPTS):
                attempts += 1
                await self._update(status=TaskStatus.RUNNING, attempts=attempts)
                work, pr_url = await self._work(prompt, plan, plan_text, feedback, pr_url)
                review = await self._review(prompt, plan_text, work, attempts, plan.kind)
                if review.passed:
                    if plan.kind == TaskKind.MESSAGE:
                        await run_activity(activities.send_message, work)
                        await self._event(EventKind.RESULT, "message sent on Discord")
                    passed = True
                    break
                feedback = review.feedback
            if passed:
                break
            decision = await self._ask(
                ApprovalReason.GIVE_UP,
                f"Failed review {attempts} times. Approve to give up, reject to try again.",
            )
            if decision.approved:
                await self._finish(prompt, TaskStatus.FAILED)
                return
            if decision.note:
                feedback = f"{feedback}\n\nEric's note on trying again:\n{decision.note}"

        if pr_url is not None:
            merge = await self._ask(ApprovalReason.MERGE_PR, f"Merge {pr_url}?")
            if merge.approved:
                await run_activity(activities.merge_pull_request, pr_url)
                await self._event(EventKind.RESULT, f"merged {pr_url}")
        await self._finish(prompt, TaskStatus.DONE)

    async def _finish(self, prompt: str, status: TaskStatus) -> None:
        # Only Eric's own decisions reveal his preferences, so learn nothing without them.
        # Histories recorded before this rule always learned, so they replay the old path.
        if self._decisions_made or not workflow.patched("learn-only-from-decisions"):
            decisions = "\n".join(f"- {note}" for note in self._decisions_made)
            entries = await learn(
                Learning(
                    task_id=self._input.task_id,
                    source=ProfileSource.APPROVAL,
                    material=f"Eric's request:\n{prompt}\n\nEric's decisions:\n{decisions}",
                    model=self._input.models.learner,
                )
            )
            if entries or workflow.patched("log-learning"):
                await self._event(EventKind.LOG, learned_message(entries))
        await self._update(status=status)

    async def _work(
        self,
        prompt: str,
        plan: Plan,
        plan_text: str,
        feedback: str | None,
        pr_url: str | None,
    ) -> tuple[str, str | None]:
        brief = with_recall(work_brief(prompt, plan_text), self._recall)
        if feedback:
            brief += f"\n\nReviewer feedback on the last attempt:\n{feedback}"
        models = self._input.models

        match plan.kind:
            case TaskKind.RESEARCH:
                researcher = team.researcher(
                    self._worker_model, models.reviewer, self._profile, workflow.now().date()
                )
                report = await self._run_agent(self._specialized(researcher), brief, str)
                await self._update(result=report)
                await self._event(EventKind.RESULT, "report written")
                return report, None
            case TaskKind.MESSAGE:
                messenger = team.messenger(self._worker_model, models.reviewer, self._profile)
                message = await self._run_agent(self._specialized(messenger), brief, str)
                await self._update(result=message)
                return message, None
            case TaskKind.CODE:
                if plan.repo is None:
                    raise ApplicationError("Planner chose a code task without a repo")
                prefix = "improve" if self._improving else "agent"
                branch = f"{prefix}/{str(self._input.task_id)[:8]}"
                sandbox = SandboxRunConfig(
                    client=temporal_sandbox_client(
                        "vercel", {"start_to_close_timeout": timedelta(minutes=10)}
                    ),
                    options=VercelSandboxClientOptions.model_validate(
                        {
                            "timeout_ms": int(SANDBOX_TIMEOUT.total_seconds() * 1000),
                            "network_policy": {"allow": SANDBOX_ALLOWED_HOSTS},
                        }
                    ),
                )
                coder = team.coder(
                    self._worker_model, models.reviewer, self._profile, plan.repo, branch
                )
                result = await self._run_agent(
                    self._specialized(coder),
                    brief,
                    CodeResult,
                    run_config=RunConfig(sandbox=sandbox),
                    max_turns=60,
                )
                if pr_url is None:
                    pr_url = await run_activity(
                        activities.open_pull_request,
                        PullRequestInput(
                            repo=plan.repo,
                            branch=result.branch,
                            title=result.pr_title,
                            body=result.pr_body,
                        ),
                    )
                    await self._update(pr_url=pr_url)
                await self._update(result=result.summary)
                await self._event(EventKind.RESULT, f"pushed {result.branch}: {pr_url}")
                diff = await run_activity(activities.pull_request_diff, pr_url)
                if self._improving:
                    self._outside_scope = activities.files_outside_scope(diff)
                return f"{result.summary}\n\nDiff:\n{diff[:REVIEW_DIFF_LIMIT]}", pr_url
            case _:
                assert_never(plan.kind)

    def _specialized(self, worker: Agent) -> Agent:
        if self._specialist is None:
            return worker
        return specialists.specialize(worker, self._specialist)

    async def _route(self, plan: Plan, active: list[AgentSpec]) -> None:
        chosen = next(
            (spec for spec in active if spec.name == plan.agent and spec.kind == plan.kind), None
        )
        if chosen is not None:
            self._specialist = chosen
            self._worker_model = chosen.model
        else:
            spent = await run_activity(activities.spend_today)
            self._worker_model = await run_activity(
                router.choose_worker_model,
                RouteInput(
                    kind=plan.kind,
                    difficulty=plan.difficulty,
                    spent_usd=spent,
                    cap_usd=self._input.daily_spend_cap_usd,
                ),
            )
            if plan.proposal is not None:
                self._specialist = await self._propose(plan.kind, plan.proposal)
        worker = self._specialist.name if self._specialist else f"built-in {plan.kind} worker"
        await self._update(worker_model=self._worker_model)
        await self._event(EventKind.LOG, f"worker {worker} on {self._worker_model}")

    async def _propose(self, kind: TaskKind, proposal: AgentProposal) -> AgentSpec | None:
        spec = AgentSpec(
            id=workflow.uuid4(),
            name=proposal.name,
            purpose=proposal.purpose,
            instructions=proposal.instructions,
            kind=kind,
            model=self._worker_model,
        )
        await run_activity(
            specialists.propose_agent, AgentDefinitionInput(task_id=self._input.task_id, agent=spec)
        )
        cases = proposal.eval_cases[: evals.SPECIALIST_CASES]
        await self._event(
            EventKind.LOG,
            f"proposed agent {spec.name}: {spec.purpose}\n{spec.instructions}\n\neval cases:\n"
            + "\n".join(f"- {case}" for case in cases),
        )
        decision = await self._ask(
            ApprovalReason.CREATE_AGENT,
            f"Create agent {spec.name}, a {kind} worker on {spec.model}? {spec.purpose}",
        )
        passed = decision.approved and await self._evaluate(spec, cases)
        status = AgentStatus.ACTIVE if passed else AgentStatus.RETIRED
        await run_activity(
            specialists.set_agent_status, AgentStatusInput(agent_id=spec.id, status=status)
        )
        await self._event(EventKind.LOG, f"agent {spec.name} is {status}")
        return spec if passed else None

    async def _evaluate(self, spec: AgentSpec, cases: list[str]) -> bool:
        models = self._input.models
        candidate = specialists.eval_agent(spec, models.reviewer, self._profile)
        reviewer = team.reviewer(models.reviewer, models.worker, self._profile, self._ratings)
        reviews: list[Review] = []
        for case in cases:
            answer = await self._run_agent(candidate, case, str)
            reviews.append(
                await self._run_agent(reviewer, f"Request:\n{case}\n\nWork:\n{answer}", Review)
            )
        passed = evals.specialist_passed(reviews)
        scores = ", ".join(f"{review.score}/5" for review in reviews) or "no cases"
        verdict = "passed" if passed else "failed"
        await self._event(EventKind.REVIEW, f"eval of {spec.name} {verdict}: {scores}")
        return passed

    async def _review(
        self, prompt: str, plan_text: str, work: str, attempt: int, kind: TaskKind
    ) -> Review:
        await self._update(status=TaskStatus.REVIEWING)
        work_label = MESSAGE_WORK_LABEL if kind == TaskKind.MESSAGE else "Work"
        models = self._input.models
        if self._outside_scope:
            review = Review(
                score=1,
                feedback=f"Only edit {', '.join(activities.IMPROVE_FILES)}. "
                f"Revert your changes to {', '.join(self._outside_scope)}.",
            )
        else:
            review = await self._run_agent(
                team.reviewer(models.reviewer, models.worker, self._profile, self._ratings),
                f"Request:\n{prompt}\n\nPlan:\n{plan_text}\n\n{work_label}:\n{work}",
                Review,
            )
        await run_activity(
            activities.save_grade,
            GradeInput(
                task_id=self._input.task_id, attempt=attempt, grader=Grader.REVIEWER, review=review
            ),
        )
        verdict = "passed" if review.passed else "failed"
        await self._event(EventKind.REVIEW, f"{verdict} {review.score}/5: {review.feedback}")
        return review

    async def _run_agent[T](
        self,
        agent: Agent,
        prompt: str,
        output_type: type[T],
        run_config: RunConfig | None = None,
        max_turns: int = MAX_TURNS,
    ) -> T:
        if workflow.patched(USAGE_PER_MODEL_CALL):
            hooks = TaskHooks(
                self._input.task_id, self._check_budget, partial(self._event, EventKind.LOG)
            )
            result = await Runner.run(
                agent, prompt, run_config=run_config, max_turns=max_turns, hooks=hooks
            )
        else:
            await self._check_budget()
            result = await Runner.run(agent, prompt, run_config=run_config, max_turns=max_turns)
            await record_usage(self._input.task_id, agent, result)
        return result.final_output_as(output_type, raise_if_incorrect_type=True)

    async def _check_budget(self) -> None:
        if self._over_cap_approved:
            return
        spent = await run_activity(activities.spend_today)
        cap = self._input.daily_spend_cap_usd
        if spent < cap:
            return
        decision = await self._ask(
            ApprovalReason.SPEND, f"Spent ${spent:.2f} today, over the ${cap:.2f} cap. Continue?"
        )
        if not decision.approved:
            raise ApplicationError("Stopped at the daily spend cap")
        self._over_cap_approved = True

    async def _ask(self, reason: ApprovalReason, summary: str) -> Decision:
        task_id = self._input.task_id
        # Histories recorded before the workflow chose the id replay the id the activity made.
        approval_id = await run_activity(
            activities.create_approval,
            ApprovalInput(
                approval_id=workflow.uuid4(), task_id=task_id, reason=reason, summary=summary
            ),
        )
        await run_activity(
            activities.notify_approval,
            ApprovalNotice(approval_id=approval_id, task_id=task_id, summary=summary),
        )
        await self._update(status=TaskStatus.AWAITING_APPROVAL)
        await self._event(EventKind.APPROVAL, f"waiting: {summary}")
        await workflow.wait_condition(lambda: approval_id in self._decisions)
        decision = self._decisions.pop(approval_id)
        await run_activity(activities.resolve_approval, decision)
        verdict = "approved" if decision.approved else "rejected"
        note = f": {decision.note}" if decision.note else ""
        await self._event(EventKind.APPROVAL, f"{verdict}{note}")
        self._decisions_made.append(f"Eric {verdict} '{summary}'{note}")
        return decision

    async def _update(
        self,
        *,
        status: TaskStatus | None = None,
        kind: TaskKind | None = None,
        repo: str | None = None,
        plan: str | None = None,
        result: str | None = None,
        pr_url: str | None = None,
        attempts: int | None = None,
        worker_model: str | None = None,
    ) -> None:
        await run_activity(
            activities.update_task,
            TaskUpdate(
                task_id=self._input.task_id,
                status=status,
                kind=kind,
                repo=repo,
                plan=plan,
                result=result,
                pr_url=pr_url,
                attempts=attempts,
                worker_model=worker_model,
            ),
        )

    async def _event(self, kind: EventKind, message: str) -> None:
        await run_activity(
            activities.add_event,
            EventInput(task_id=self._input.task_id, kind=kind, message=message),
        )


@workflow.defn
class GoalWorkflow:
    @workflow.run
    async def run(self, goal_id: UUID) -> None:
        task = await run_activity(
            activities.create_goal_task, GoalTaskInput(goal_id=goal_id, task_id=workflow.uuid4())
        )
        if task is None:
            return
        await workflow.execute_child_workflow(
            TaskWorkflow.run, task, id=task_workflow_id(task.task_id)
        )


@workflow.defn
class ImproveWorkflow:
    @workflow.run
    async def run(self) -> None:
        task = await run_activity(activities.create_improvement_task, workflow.uuid4())
        if task is None:
            return
        await workflow.execute_child_workflow(
            TaskWorkflow.run, task, id=task_workflow_id(task.task_id)
        )


@workflow.defn
class ComparisonWorkflow:
    @workflow.run
    async def run(self, input: ComparisonInput) -> None:
        self._input = input
        try:
            alternative = await self._rerun()
            await run_activity(
                comparisons.save_alternative,
                AlternativeInput(comparison_id=input.comparison_id, alternative=alternative),
            )
        except Exception as error:
            await run_activity(comparisons.fail_comparison, input.comparison_id)
            raise ApplicationError(f"Comparison failed: {error}", non_retryable=True) from error

    async def _rerun(self) -> str:
        task = self._input.task
        models = self._input.models
        # Tasks from before the model router saved no worker model and ran on the default.
        model = task.worker_model or models.worker
        profile = await run_activity(activities.load_profile)
        worker = team.researcher(model, models.reviewer, profile, workflow.now().date())
        result = await Runner.run(
            worker,
            work_brief(task.prompt, task.plan),
            max_turns=MAX_TURNS,
            hooks=BudgetHooks(task.id, self._check_budget),
        )
        return result.final_output_as(str, raise_if_incorrect_type=True)

    async def _check_budget(self) -> None:
        spent = await run_activity(activities.spend_today)
        if spent >= self._input.daily_spend_cap_usd:
            raise ApplicationError("Stopped at the daily spend cap", non_retryable=True)
