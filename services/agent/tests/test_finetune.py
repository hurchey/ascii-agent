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
        await finetune.export(inside)
    assert not inside.exists()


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
