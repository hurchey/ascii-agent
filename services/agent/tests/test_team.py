import pytest

from agent import team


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
