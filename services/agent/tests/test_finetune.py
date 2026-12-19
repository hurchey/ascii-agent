import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from agent import finetune
from agent.models import (
    Approval,
    ApprovalReason,
    ApprovalStatus,
    Grade,
    Grader,
    Task,
    TaskKind,
    TaskSource,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
WEB = "text quoted from a web page"
SYSTEM = {"role": "system", "content": finetune.SYSTEM}


def grade(grader: Grader, score: int, feedback: str) -> Grade:
    return Grade(attempt=1, grader=grader, score=score, passed=score >= 4, feedback=feedback)


def approval(reason: ApprovalReason, status: ApprovalStatus, note: str | None = None) -> Approval:
    return Approval(reason=reason, summary=f"{reason} summary", status=status, note=note)


def task(
    prompt: str, kind: TaskKind | None, grades: list[Grade], approvals: list[Approval]
) -> Task:
    return Task(
        prompt=prompt,
        kind=kind,
        plan=f"Plan with {WEB}",
        result=f"Report with {WEB}",
        grades=grades,
        approvals=approvals,
    )


TASKS = [
    task(
        "Compare Neon and Supabase free tiers.",
        TaskKind.RESEARCH,
        [grade(Grader.REVIEWER, 4, f"Cites {WEB}"), grade(Grader.HUMAN, 5, "Short and sourced.")],
        [approval(ApprovalReason.GIVE_UP, ApprovalStatus.REJECTED, "Use the pricing pages.")],
    ),
    task(
        "Fix the typo in the README.",
        TaskKind.CODE,
        [grade(Grader.HUMAN, 2, "Changed the wrong file.")],
        [
            approval(ApprovalReason.MERGE_PR, ApprovalStatus.APPROVED),
            approval(ApprovalReason.SPEND, ApprovalStatus.PENDING),
        ],
    ),
    task("Add a test for /health.", TaskKind.CODE, [grade(Grader.HUMAN, 4, "")], []),
    task("Do the thing.", None, [], []),
]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_export_writes_owner_text_in_together_formats(tmp_path: Path) -> None:
    finetune.write_datasets(tmp_path, TASKS)

    sft = read_jsonl(tmp_path / "sft.jsonl")
    assert [example["messages"][-1]["content"] for example in sft] == [
        "Compare Neon and Supabase free tiers.",
        "5/5. Short and sourced.",
        "Reject. Use the pricing pages.",
        "Fix the typo in the README.",
        "2/5. Changed the wrong file.",
        "Add a test for /health.",
        "Do the thing.",
    ]
    assert sft[0]["messages"] == [
        SYSTEM,
        {"role": "user", "content": "Write a research task for your agent."},
        {"role": "assistant", "content": "Compare Neon and Supabase free tiers."},
    ]

    dpo = read_jsonl(tmp_path / "dpo.jsonl")
    assert dpo == [
        {
            "input": {
                "messages": [
                    SYSTEM,
                    {
                        "role": "user",
                        "content": "Your agent asks: give_up summary\n\n"
                        "The request was:\nCompare Neon and Supabase free tiers.",
                    },
                ]
            },
            "preferred_output": [{"role": "assistant", "content": "Reject."}],
            "non_preferred_output": [{"role": "assistant", "content": "Approve."}],
        },
        {
            "input": {
                "messages": [
                    SYSTEM,
                    {
                        "role": "user",
                        "content": "Your agent asks: merge_pr summary\n\n"
                        "The request was:\nFix the typo in the README.",
                    },
                ]
            },
            "preferred_output": [{"role": "assistant", "content": "Approve."}],
            "non_preferred_output": [{"role": "assistant", "content": "Reject."}],
        },
        {
            "input": {
                "messages": [
                    SYSTEM,
                    {"role": "user", "content": "Write a code task for your agent."},
                ]
            },
            "preferred_output": [{"role": "assistant", "content": "Add a test for /health."}],
            "non_preferred_output": [
                {"role": "assistant", "content": "Fix the typo in the README."}
            ],
        },
    ]


def test_export_learns_from_questions_eric_answered(tmp_path: Path) -> None:
    answered = Approval(
        reason=ApprovalReason.QUESTION,
        summary="Use Postgres for the cache?",
        status=ApprovalStatus.REJECTED,
        note="Use Redis.",
    )
    pending = approval(ApprovalReason.QUESTION, ApprovalStatus.PENDING)
    finetune.write_datasets(tmp_path, [], questions=[answered, pending])

    sft = read_jsonl(tmp_path / "sft.jsonl")
    assert [example["messages"][1:] for example in sft] == [
        [
            {
                "role": "user",
                "content": "An agent working for you asks: Use Postgres for the cache?",
            },
            {"role": "assistant", "content": "Reject. Use Redis."},
        ]
    ]
    dpo = read_jsonl(tmp_path / "dpo.jsonl")
    assert [pair["preferred_output"][0]["content"] for pair in dpo] == ["Reject."]


def test_export_leaves_out_results_plans_and_reviewer_feedback(tmp_path: Path) -> None:
    finetune.write_datasets(tmp_path, TASKS)

    for name in ("sft.jsonl", "dpo.jsonl"):
        assert WEB not in (tmp_path / name).read_text()


def test_export_uses_a_goal_task_for_decisions_but_not_its_repeated_prompt(tmp_path: Path) -> None:
    goal_task = task(
        "Update dependencies.",
        TaskKind.CODE,
        [grade(Grader.HUMAN, 2, "Too many at once.")],
        [approval(ApprovalReason.MERGE_PR, ApprovalStatus.APPROVED)],
    )
    goal_task.source = TaskSource.GOAL
    finetune.write_datasets(tmp_path, [goal_task, TASKS[2]])

    sft = read_jsonl(tmp_path / "sft.jsonl")
    assert [example["messages"][-1]["content"] for example in sft] == [
        "2/5. Too many at once.",
        "Add a test for /health.",
    ]
    dpo = read_jsonl(tmp_path / "dpo.jsonl")
    assert [pair["preferred_output"][0]["content"] for pair in dpo] == ["Approve."]


@pytest.mark.parametrize("inside", [REPO_ROOT / "training", REPO_ROOT / "services/agent/../data"])
async def test_export_refuses_a_directory_inside_the_repo(inside: Path) -> None:
    with pytest.raises(SystemExit, match="inside the repo"):
        await finetune.export(inside, github=False)
    assert not inside.exists()


async def test_export_without_github_needs_no_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def load_tasks() -> list[Task]:
        return TASKS

    async def load_questions() -> list[Approval]:
        return []

    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setattr(finetune, "load_tasks", load_tasks)
    monkeypatch.setattr(finetune, "load_questions", load_questions)
    await finetune.export(tmp_path, github=False)

    sft = read_jsonl(tmp_path / "sft.jsonl")
    assert len(sft) == 7
    assert sft[-1]["messages"][-1]["content"] == "Do the thing."


async def test_export_with_github_fails_clearly_without_a_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GH_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="Set GH_TOKEN"):
        await finetune.export(tmp_path / "out", github=True)
    assert not (tmp_path / "out").exists()


DIFF = "@@ -1 +1 @@ secret_source_code()"
NOTES = "/repos/hurchey/notes"
COMMIT = "Add a weekly summary to the notes page"
PULL_BODY = "Moves the summary into its own page so the index loads faster."
COMMENT = "Name this after what it returns, not how it works."


def commit(sha: str, message: str, login: str = "hurchey", parents: int = 1) -> dict[str, Any]:
    return {
        "sha": sha,
        "author": {"login": login},
        "commit": {"message": message},
        "parents": [{"sha": f"parent{n}"} for n in range(parents)],
    }


BEFORE_AGENTS = "2026-03-01T09:00:00Z"
AFTER_AGENTS = "2026-11-20T09:00:00Z"


def pull(login: str, body: str | None, created: str = BEFORE_AGENTS) -> dict[str, Any]:
    return {
        "user": {"login": login},
        "title": "Add weekly summary",
        "body": body,
        "created_at": created,
    }


def comment(login: str, body: str, created: str = BEFORE_AGENTS) -> dict[str, Any]:
    return {
        "user": {"login": login},
        "path": "src/notes.py",
        "body": body,
        "diff_hunk": DIFF,
        "created_at": created,
    }


GITHUB: dict[str, Any] = {
    "/user/repos": [
        {"full_name": "hurchey/notes", "created_at": BEFORE_AGENTS},
        {"full_name": "hurchey/empty", "created_at": BEFORE_AGENTS},
        {"full_name": "hurchey/prediq", "created_at": "2026-11-16T09:00:00Z"},
        {"full_name": "hurchey/ascii-agent", "created_at": "2026-11-27T09:00:00Z"},
    ],
    f"{NOTES}/commits": [
        commit("c1", COMMIT),
        commit("c2", "Merge pull request #3 from hurchey/summary", parents=2),
        commit("c3", "wip"),
    ],
    f"{NOTES}/commits?page=2": [
        commit("c4", "Split the parser\n\nCo-authored-by: Cursor Agent <cursoragent@cursor.com>"),
        commit("c5", COMMIT),
        commit("c6", "Someone else's long commit message", login="octocat"),
        commit("c7", "Update README.md"),
    ],
    f"{NOTES}/commits/c1": {"files": [{"filename": "web/summary.ts", "patch": DIFF}]},
    f"{NOTES}/pulls": [
        pull("hurchey", PULL_BODY),
        pull("hurchey", None),
        pull("hurchey", "Splits the parser.\n\nGenerated with [Claude Code](https://claude.ai)"),
        pull("dependabot[bot]", "Bumps httpx from 0.28.0 to 0.29.0."),
        pull("hurchey", "A long description an agent wrote after November.", AFTER_AGENTS),
    ],
    f"{NOTES}/pulls/comments": [
        comment("hurchey", COMMENT),
        comment("hurchey", "```suggestion\nreturn summary()\n```"),
        comment("octocat", "Looks good to me, ship it."),
        comment("hurchey", "A long review comment from after November.", AFTER_AGENTS),
    ],
    "/repos/hurchey/empty/pulls": [],
    "/repos/hurchey/empty/pulls/comments": [],
}


def fake_github(routes: dict[str, Any]) -> tuple[httpx.AsyncClient, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        requests.append(request)
        if path == "/repos/hurchey/empty/commits":
            return httpx.Response(409, json={"message": "Git Repository is empty."})
        if request.url.params.get("page") == "2":
            return httpx.Response(200, json=routes[f"{path}?page=2"])
        headers = {}
        if f"{path}?page=2" in routes:
            headers["Link"] = f'<{finetune.GITHUB_API}{path}?page=2>; rel="next"'
        return httpx.Response(200, json=routes[path], headers=headers)

    transport = httpx.MockTransport(handle)
    return httpx.AsyncClient(base_url=finetune.GITHUB_API, transport=transport), requests


async def test_github_export_keeps_only_erics_own_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    client, _ = fake_github(GITHUB)
    async with client:
        finetune.write_datasets(tmp_path, [], await finetune.github_writing(client))

    sft = read_jsonl(tmp_path / "sft.jsonl")
    assert [example["messages"][1:] for example in sft] == [
        [
            {
                "role": "user",
                "content": "Write a commit message for hurchey/notes. Changed files:\n"
                "web/summary.ts",
            },
            {"role": "assistant", "content": COMMIT},
        ],
        [
            {
                "role": "user",
                "content": "Write the description of your pull request to hurchey/notes "
                "titled: Add weekly summary",
            },
            {"role": "assistant", "content": PULL_BODY},
        ],
        [
            {
                "role": "user",
                "content": "Write a review comment on src/notes.py in a pull request to "
                "hurchey/notes.",
            },
            {"role": "assistant", "content": COMMENT},
        ],
    ]
    out = capsys.readouterr().out
    assert "added 1 commit messages, 1 pull request descriptions, and 1 review comments" in out
    assert (
        "skipped 2 agent, 2 agent era, 1 code, 1 duplicate, 1 merge, 3 not mine, 3 trivial" in out
    )


async def test_github_export_skips_repos_created_after_agents() -> None:
    client, requests = fake_github(GITHUB)
    async with client:
        await finetune.github_writing(client)

    paths = [request.url.path for request in requests]
    assert not [
        path
        for path in paths
        if path.startswith(("/repos/hurchey/prediq", "/repos/hurchey/ascii-agent"))
    ]
    commit_lists = [r for r in requests if r.url.path == f"{NOTES}/commits"]
    assert commit_lists[0].url.params["until"] == "2026-11-15T00:00:00Z"


async def test_github_export_never_writes_diffs(tmp_path: Path) -> None:
    client, _ = fake_github(GITHUB)
    async with client:
        finetune.write_datasets(tmp_path, [], await finetune.github_writing(client))

    assert "secret_source_code" not in (tmp_path / "sft.jsonl").read_text()


async def test_github_export_stops_on_the_rate_limit() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0"})

    transport = httpx.MockTransport(handle)
    async with httpx.AsyncClient(base_url=finetune.GITHUB_API, transport=transport) as client:
        with pytest.raises(SystemExit, match="rate limit"):
            await finetune.github_writing(client)


def fake_together(sft_states: list[str]) -> tuple[httpx.AsyncClient, list[httpx.Request]]:
    requests: list[httpx.Request] = []
    states = iter(sft_states)

    def handle(request: httpx.Request) -> httpx.Response:
        request.read()
        requests.append(request)
        match request.method, request.url.path:
            case "POST", "/v1/files/upload":
                name = "sft" if b"sft.jsonl" in request.content else "dpo"
                return httpx.Response(200, json={"id": f"file-{name}"})
            case "GET", "/v1/files/file-sft" | "/v1/files/file-dpo":
                return httpx.Response(200, json={"processing_status": "COMPLETED"})
            case "POST", "/v1/fine-tunes":
                method = json.loads(request.content)["training_method"]["method"]
                return httpx.Response(200, json={"id": f"ft-{method}", "status": "pending"})
            case "GET", "/v1/fine-tunes/ft-sft":
                return httpx.Response(200, json={"status": next(states)})
        return httpx.Response(404)

    transport = httpx.MockTransport(handle)
    return httpx.AsyncClient(base_url=finetune.TOGETHER_API, transport=transport), requests


def calls(requests: list[httpx.Request]) -> list[str]:
    return [f"{request.method} {request.url.path}" for request in requests]


async def test_train_runs_dpo_from_the_finished_sft_job(tmp_path: Path) -> None:
    finetune.write_datasets(tmp_path, TASKS)
    client, requests = fake_together(["queued", "running", "completed"])

    async with client:
        await finetune.train(client, tmp_path, poll_seconds=0)

    assert calls(requests) == [
        "POST /v1/files/upload",
        "POST /v1/files/upload",
        "GET /v1/files/file-sft",
        "GET /v1/files/file-dpo",
        "POST /v1/fine-tunes",
        "GET /v1/fine-tunes/ft-sft",
        "GET /v1/fine-tunes/ft-sft",
        "GET /v1/fine-tunes/ft-sft",
        "POST /v1/fine-tunes",
    ]
    assert (tmp_path / "sft.jsonl").read_bytes() in requests[0].content
    assert (tmp_path / "dpo.jsonl").read_bytes() in requests[1].content
    assert b'name="purpose"\r\n\r\nfine-tune' in requests[0].content
    jobs = [json.loads(r.content) for r in requests if r.url.path == "/v1/fine-tunes"]
    assert jobs == [
        {
            "training_file": "file-sft",
            "model": finetune.BASE_MODEL,
            "training_method": {"method": "sft"},
            "suffix": "eric-sft",
        },
        {
            "training_file": "file-dpo",
            "from_checkpoint": "ft-sft",
            "training_method": {"method": "dpo"},
            "suffix": "eric-dpo",
        },
    ]


async def test_train_starts_no_dpo_job_when_sft_fails(tmp_path: Path) -> None:
    finetune.write_datasets(tmp_path, TASKS)
    client, requests = fake_together(["running", "error"])

    async with client:
        with pytest.raises(RuntimeError, match="ft-sft ended as error"):
            await finetune.train(client, tmp_path, poll_seconds=0)

    assert calls(requests).count("POST /v1/fine-tunes") == 1
