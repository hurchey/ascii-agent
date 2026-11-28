from datetime import timedelta
from typing import assert_never

from temporalio import workflow
from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    from agents import Agent, RunConfig, Runner, RunResult
    from agents.extensions.sandbox.vercel import VercelSandboxClientOptions
    from agents.sandbox import SandboxRunConfig
    from temporalio.openai_agents.workflow import temporal_sandbox_client

    from agent import activities, team
    from agent.models import (
        ApprovalReason,
        EventKind,
        Grader,
        ProfileSource,
        TaskKind,
        TaskStatus,
    )
    from agent.schemas import (
        ApprovalInput,
        ApprovalNotice,
        CodeResult,
        Decision,
        EventInput,
        GradeInput,
        Learning,
        Plan,
        ProfileEntriesInput,
        ProfileUpdate,
        PullRequestInput,
        Review,
        TaskSnapshot,
        TaskUpdate,
        UsageInput,
        WorkflowInput,
    )

MAX_ATTEMPTS = 3
ACTIVITY_TIMEOUT = timedelta(minutes=2)
SANDBOX_TIMEOUT = timedelta(minutes=30)
REVIEW_DIFF_LIMIT = 60_000


async def record_usage(task_id: str, agent: Agent, result: RunResult) -> None:
    usage = result.context_wrapper.usage
    await workflow.execute_activity(
        activities.record_usage,
        UsageInput(
            task_id=task_id,
            model=str(agent.model),
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
        ),
        start_to_close_timeout=ACTIVITY_TIMEOUT,
    )


async def learn(learning: Learning) -> list[str]:
    profile = await workflow.execute_activity(
        activities.load_profile, start_to_close_timeout=ACTIVITY_TIMEOUT
    )
    agent = team.learner(learning.model, profile)
    result = await Runner.run(agent, learning.material)
    await record_usage(learning.task_id, agent, result)
    entries = result.final_output_as(ProfileUpdate, raise_if_incorrect_type=True).entries
    if entries:
        await workflow.execute_activity(
            activities.save_profile_entries,
            ProfileEntriesInput(task_id=learning.task_id, source=learning.source, entries=entries),
            start_to_close_timeout=ACTIVITY_TIMEOUT,
        )
    return entries


@workflow.defn
class LearnWorkflow:
    @workflow.run
    async def run(self, learning: Learning) -> list[str]:
        return await learn(learning)


@workflow.defn
class TaskWorkflow:
    def __init__(self) -> None:
        self._decisions: dict[str, Decision] = {}
        self._decisions_made: list[str] = []
        self._over_cap_approved = False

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
        task = await workflow.execute_activity(
            activities.get_task, self._input.task_id, start_to_close_timeout=ACTIVITY_TIMEOUT
        )
        self._profile = await workflow.execute_activity(
            activities.load_profile, start_to_close_timeout=ACTIVITY_TIMEOUT
        )

        await self._update(status=TaskStatus.PLANNING)
        plan = await self._run_agent(
            team.planner(self._input.models.planner, self._profile), task.prompt, Plan
        )
        plan_text = "\n".join([plan.summary, *(f"{i}. {s}" for i, s in enumerate(plan.steps, 1))])
        await self._update(kind=plan.kind, repo=plan.repo, plan=plan_text)
        await self._event(EventKind.PLAN, plan_text)

        attempts = 0
        pr_url: str | None = None
        while True:
            passed = False
            feedback: str | None = None
            for _ in range(MAX_ATTEMPTS):
                attempts += 1
                await self._update(status=TaskStatus.RUNNING, attempts=attempts)
                work, pr_url = await self._work(task, plan, plan_text, feedback, pr_url)
                review = await self._review(task, plan_text, work, attempts)
                if review.passed:
                    passed = True
                    break
                feedback = review.feedback
            if passed:
                break
            gave_up = await self._ask(
                ApprovalReason.GIVE_UP,
                f"Failed review {attempts} times. Approve to give up, reject to try again.",
            )
            if gave_up:
                await self._finish(task, TaskStatus.FAILED)
                return

        if pr_url is not None and await self._ask(ApprovalReason.MERGE_PR, f"Merge {pr_url}?"):
            await workflow.execute_activity(
                activities.merge_pull_request, pr_url, start_to_close_timeout=ACTIVITY_TIMEOUT
            )
            await self._event(EventKind.RESULT, f"merged {pr_url}")
        await self._finish(task, TaskStatus.DONE)

    async def _finish(self, task: TaskSnapshot, status: TaskStatus) -> None:
        # Only Eric's own decisions reveal his preferences, so learn nothing without them.
        if self._decisions_made:
            decisions = "\n".join(f"- {note}" for note in self._decisions_made)
            entries = await learn(
                Learning(
                    task_id=self._input.task_id,
                    source=ProfileSource.APPROVAL,
                    material=f"Eric's request:\n{task.prompt}\n\nEric's decisions:\n{decisions}",
                    model=self._input.models.learner,
                )
            )
            if entries:
                await self._event(EventKind.LOG, "learned:\n" + "\n".join(entries))
        await self._update(status=status)

    async def _work(
        self,
        task: TaskSnapshot,
        plan: Plan,
        plan_text: str,
        feedback: str | None,
        pr_url: str | None,
    ) -> tuple[str, str | None]:
        prompt = f"Request:\n{task.prompt}\n\nPlan:\n{plan_text}"
        if feedback:
            prompt += f"\n\nReviewer feedback on the last attempt:\n{feedback}"
        models = self._input.models

        match plan.kind:
            case TaskKind.RESEARCH:
                report = await self._run_agent(
                    team.researcher(models.worker, self._profile, workflow.now().date()),
                    prompt,
                    str,
                )
                await self._update(result=report)
                await self._event(EventKind.RESULT, "report written")
                return report, None
            case TaskKind.CODE:
                if plan.repo is None:
                    raise ApplicationError("Planner chose a code task without a repo")
                branch = f"agent/{self._input.task_id[:8]}"
                sandbox = SandboxRunConfig(
                    client=temporal_sandbox_client(
                        "vercel", {"start_to_close_timeout": timedelta(minutes=10)}
                    ),
                    options=VercelSandboxClientOptions(
                        timeout_ms=int(SANDBOX_TIMEOUT.total_seconds() * 1000)
                    ),
                )
                result = await self._run_agent(
                    team.coder(models.worker, self._profile, plan.repo, branch),
                    prompt,
                    CodeResult,
                    run_config=RunConfig(sandbox=sandbox),
                    max_turns=60,
                )
                if pr_url is None:
                    pr_url = await workflow.execute_activity(
                        activities.open_pull_request,
                        PullRequestInput(
                            repo=plan.repo,
                            branch=result.branch,
                            title=result.pr_title,
                            body=result.pr_body,
                        ),
                        start_to_close_timeout=ACTIVITY_TIMEOUT,
                    )
                    await self._update(pr_url=pr_url)
                await self._update(result=result.summary)
                await self._event(EventKind.RESULT, f"pushed {result.branch}: {pr_url}")
                diff = await workflow.execute_activity(
                    activities.pull_request_diff, pr_url, start_to_close_timeout=ACTIVITY_TIMEOUT
                )
                return f"{result.summary}\n\nDiff:\n{diff[:REVIEW_DIFF_LIMIT]}", pr_url
            case _:
                assert_never(plan.kind)

    async def _review(self, task: TaskSnapshot, plan_text: str, work: str, attempt: int) -> Review:
        await self._update(status=TaskStatus.REVIEWING)
        review = await self._run_agent(
            team.reviewer(self._input.models.reviewer, self._profile),
            f"Request:\n{task.prompt}\n\nPlan:\n{plan_text}\n\nWork:\n{work}",
            Review,
        )
        await workflow.execute_activity(
            activities.save_grade,
            GradeInput(
                task_id=self._input.task_id, attempt=attempt, grader=Grader.REVIEWER, review=review
            ),
            start_to_close_timeout=ACTIVITY_TIMEOUT,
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
        max_turns: int = 20,
    ) -> T:
        await self._check_budget()
        result = await Runner.run(agent, prompt, run_config=run_config, max_turns=max_turns)
        await record_usage(self._input.task_id, agent, result)
        return result.final_output_as(output_type, raise_if_incorrect_type=True)

    async def _check_budget(self) -> None:
        if self._over_cap_approved:
            return
        spent = await workflow.execute_activity(
            activities.spend_today, start_to_close_timeout=ACTIVITY_TIMEOUT
        )
        cap = self._input.daily_spend_cap_usd
        if spent < cap:
            return
        if not await self._ask(
            ApprovalReason.SPEND, f"Spent ${spent:.2f} today, over the ${cap:.2f} cap. Continue?"
        ):
            raise ApplicationError("Stopped at the daily spend cap")
        self._over_cap_approved = True

    async def _ask(self, reason: ApprovalReason, summary: str) -> bool:
        approval_id = await workflow.execute_activity(
            activities.create_approval,
            ApprovalInput(task_id=self._input.task_id, reason=reason, summary=summary),
            start_to_close_timeout=ACTIVITY_TIMEOUT,
        )
        await workflow.execute_activity(
            activities.notify_approval,
            ApprovalNotice(approval_id=approval_id, task_id=self._input.task_id, summary=summary),
            start_to_close_timeout=ACTIVITY_TIMEOUT,
        )
        await self._update(status=TaskStatus.AWAITING_APPROVAL)
        await self._event(EventKind.APPROVAL, f"waiting: {summary}")
        await workflow.wait_condition(lambda: approval_id in self._decisions)
        decision = self._decisions.pop(approval_id)
        await workflow.execute_activity(
            activities.resolve_approval, decision, start_to_close_timeout=ACTIVITY_TIMEOUT
        )
        verdict = "approved" if decision.approved else "rejected"
        note = f": {decision.note}" if decision.note else ""
        await self._event(EventKind.APPROVAL, f"{verdict}{note}")
        self._decisions_made.append(f"Eric {verdict} '{summary}'{note}")
        return decision.approved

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
    ) -> None:
        update = TaskUpdate(
            task_id=self._input.task_id,
            status=status,
            kind=kind,
            repo=repo,
            plan=plan,
            result=result,
            pr_url=pr_url,
            attempts=attempts,
        )
        await workflow.execute_activity(
            activities.update_task, update, start_to_close_timeout=ACTIVITY_TIMEOUT
        )

    async def _event(self, kind: EventKind, message: str) -> None:
        await workflow.execute_activity(
            activities.add_event,
            EventInput(task_id=self._input.task_id, kind=kind, message=message),
            start_to_close_timeout=ACTIVITY_TIMEOUT,
        )
