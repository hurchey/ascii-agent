import pytest

from agent import team
from agent.schemas import HumanRating


@pytest.mark.parametrize(
    ("requested", "capped"),
    [(None, team.SHELL_OUTPUT_TOKENS), (100, 100), (1_000_000, team.SHELL_OUTPUT_TOKENS)],
)
def test_shell_output_is_capped(requested: int | None, capped: int) -> None:
    args = team.CappedExecArgs(cmd="npm install", max_output_tokens=requested)
    assert args.max_output_tokens == capped


def test_coder_keeps_the_token_out_of_the_clone_url() -> None:
    coder = team.coder("worker", "fallback", [], "eric/site", "agent/1234")
    assert isinstance(coder.instructions, str)
    assert "git clone https://github.com/eric/site.git" in coder.instructions
    assert "@github.com" not in coder.instructions
    assert '!f() { echo username=x-access-token; echo "password=$GH_TOKEN"; }; f' in (
        coder.instructions
    )


def test_reviewer_sees_erics_recent_ratings() -> None:
    rating = HumanRating(
        prompt="Compare Neon and Supabase", reviewer_score=5, human_score=2, feedback="too long"
    )
    reviewer = team.reviewer("reviewer", "fallback", [], [rating])
    assert isinstance(reviewer.instructions, str)
    assert (
        "- Request: 'Compare Neon and Supabase'. The reviewer gave 5/5, Eric gave 2/5 "
        "and said: 'too long'"
    ) in reviewer.instructions


def test_reviewer_without_ratings_keeps_its_prompt() -> None:
    assert team.reviewer("reviewer", "fallback", [], []).instructions == team.REVIEWER
