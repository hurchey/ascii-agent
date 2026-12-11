from agent.activities import (
    GOAL_RUN_NOTE,
    files_outside_scope,
    goal_run_prompt,
    improvement_prompt,
)
from agent.schemas import ImprovementFeedback

DIFF = """diff --git a/services/agent/src/agent/team.py b/services/agent/src/agent/team.py
index 1..2 100644
--- a/services/agent/src/agent/team.py
+++ b/services/agent/src/agent/team.py
@@ -1 +1 @@
-old
+new
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
index 3..4 100644
"""


def test_scope_allows_behavior_files_and_flags_the_rest() -> None:
    assert files_outside_scope(DIFF) == [".github/workflows/ci.yml"]


def test_scope_flags_a_file_renamed_out_of_the_allowed_list() -> None:
    renamed = "diff --git a/services/agent/src/agent/team.py b/services/agent/src/agent/crew.py\n"
    assert files_outside_scope(renamed) == ["services/agent/src/agent/crew.py"]


def test_prompt_targets_the_repo_and_quotes_each_rating() -> None:
    prompt = improvement_prompt(
        [
            ImprovementFeedback(
                prompt="Compare Neon and Supabase.", plan=None, score=2, feedback="Too long."
            ),
            ImprovementFeedback(
                prompt="Fix the README typo.",
                plan="Edit README.md",
                score=3,
                feedback="Wrong file.",
            ),
        ]
    )

    assert prompt.startswith("In the GitHub repo hurchey/ascii-agent,")
    assert "services/agent/src/agent/team.py" in prompt
    assert (
        "Request: Compare Neon and Supabase.\nPlan: (none)\nRating: 2/5. Eric said: Too long."
        in prompt
    )
    assert "Plan: Edit README.md\nRating: 3/5. Eric said: Wrong file." in prompt


def test_goal_run_prompt_keeps_the_goal_first_and_scopes_it_to_one_run() -> None:
    prompt = goal_run_prompt("Send me a good morning text every day at 9:00 AM.")

    assert prompt.startswith("Send me a good morning text every day at 9:00 AM.\n\n")
    assert prompt.endswith(GOAL_RUN_NOTE)
