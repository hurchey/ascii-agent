from agent.models import Task
from agent.recall import best_match, closest, recall_note


def task(prompt: str) -> Task:
    return Task(prompt=prompt)


def test_rephrased_request_matches_the_past_run() -> None:
    past = task("can you send a message to Qayden saying hello?")
    assert best_match("send a message to Qayden saying Hello", [past]) is past


def test_unrelated_request_matches_nothing() -> None:
    past = task("Security dedupe check: what is 2 + 2?")
    assert best_match("What is 9 * 9", [past]) is None


def test_equal_matches_prefer_the_first_candidate_which_is_the_newest() -> None:
    prompt = "Search when are the next Knicks NBA games"
    newest = task(prompt)
    assert best_match(prompt, [newest, task(prompt)]) is newest


def test_request_close_in_meaning_matches_the_past_run() -> None:
    knicks = task("Search when are the next Knicks NBA games")
    hotels = task("search hotels")
    assert closest([1.0, 0.1], [hotels, knicks], [[0.0, 1.0], [0.9, 0.2]]) is knicks


def test_request_far_in_meaning_matches_nothing() -> None:
    assert closest([1.0, 0.0], [task("write a haiku")], [[0.2, 1.0]]) is None


def test_note_gives_the_past_plan_and_no_tool_calls() -> None:
    past = Task(prompt="search hotels in Shanghai", plan="Find hotels\n1. search booking sites")
    note = recall_note(past)
    assert "Past plan:\nFind hotels\n1. search booking sites" in note
    assert "do not repeat the past run's searches" in note
    assert "Tool calls" not in note
