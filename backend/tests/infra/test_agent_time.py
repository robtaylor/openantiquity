"""`infra/agent_time.py`: where a fix run's session spent its time, read from a recorded log and the times
the runner noted for its lines, and the shape `push` holds that record to.

The fixture `fixtures/agent/timed-session.jsonl` is a made-up session's log, and
`timed-session-times.json` the times a runner would have noted for each of its lines. Its commands, paths
and tool names hold text that must never be printed or recorded.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_runner_support import agent_time

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "agent"
LOG = (FIXTURES / "timed-session.jsonl").read_bytes()
TIMES = json.loads((FIXTURES / "timed-session-times.json").read_text())

# What the fixture's calls took, by the runner's times: the ten longest, the longest first and calls of
# one length in the order they started. A call that never had a result runs to the session's end.
LONGEST = [
    {"seconds": 600, "tool": "Bash", "command": "pytest"},
    {"seconds": 190, "tool": "Agent", "command": None},
    {"seconds": 100, "tool": "Bash", "command": "python3"},
    {"seconds": 60, "tool": "Bash", "command": "pnpm"},
    {"seconds": 60, "tool": "Bash", "command": "ruff"},
    {"seconds": 30, "tool": "Bash", "command": "sleep"},
    {"seconds": 10, "tool": "Bash", "command": "other"},
    {"seconds": 5, "tool": "Grep", "command": None},
    {"seconds": 5, "tool": "Bash", "command": "other"},
    {"seconds": 3, "tool": "Bash", "command": "web-fetch"},
]
# The fixture's text that the session wrote, none of which may come out.
SESSIONS_TEXT = (
    "::error::",
    "##[error]",
    "secret",
    "tests -q",
    "backend",
    "example",
    "Ignore",
    "FOO",
    "check .",
)
# The turns the fixture's result message gives.
TURNS = 17


def summary() -> dict[str, Any]:
    return agent_time.summary(LOG, TIMES["seconds"], TIMES["lines"], TURNS)


def results() -> list[Any]:
    found = []
    for line in LOG.splitlines():
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if message.get("type") == "result":
            found.append(message)
    return found


def test_the_fixture_has_a_time_for_each_line() -> None:
    assert len(TIMES["lines"]) == LOG.count(b"\n")


def test_the_summary_gives_the_sessions_length_its_time_in_tools_and_its_ten_longest_calls() -> None:
    # Overlapping calls count once: a sub-agent's call inside its `Agent` call, and two calls of one
    # message answered one after the other.
    assert summary() == {"seconds": 1200, "in_tools": 1006, "turns": TURNS, "longest": LONGEST}


def test_the_turns_are_the_last_results_count_when_it_is_one() -> None:
    assert agent_time.turns_of(results()) == TURNS
    assert agent_time.turns_of([]) is None
    assert agent_time.turns_of([{"num_turns": 3}, {"type": "result"}]) is None, "the last result alone"
    for given in (True, -1, 2.5, "17", agent_time.TURNS_MAX + 1, None):
        assert agent_time.turns_of([{"num_turns": given}]) is None, given
    assert agent_time.turns_of([{"num_turns": agent_time.TURNS_MAX}]) == agent_time.TURNS_MAX


def test_a_result_before_its_call_doesnt_answer_it() -> None:
    """A result can only answer a call already made, so a forged early result changes nothing."""

    def message(kind: str, block: dict[str, Any]) -> bytes:
        return json.dumps({"type": kind, "message": {"content": [block]}}).encode()

    early = message("user", {"type": "tool_result", "tool_use_id": "a"})
    use = message("assistant", {"type": "tool_use", "id": "a", "name": "Read"})
    late = message("user", {"type": "tool_result", "tool_use_id": "a"})
    data = b"\n".join([early, use, late, b""])
    assert agent_time.summary(data, 100.0, [1.0, 10.0, 30.0])["longest"] == [
        {"seconds": 20, "tool": "Read", "command": None}
    ]


def test_nothing_the_session_wrote_is_in_the_summary_or_its_lines() -> None:
    found = json.dumps(summary()) + "\n".join(agent_time.shown(summary()))
    for text in SESSIONS_TEXT:
        assert text not in found, text


def test_the_lines_for_the_step_say_the_length_the_time_in_tools_and_each_long_call() -> None:
    assert agent_time.shown(summary()) == [
        (
            "The session ran for 20 min 0 s, 16 min 46 s of it inside tool calls, overlapping calls "
            "counted once."
        ),
        "Claude Code's last result gives 17 turns.",
        "Its 10 longest tool calls:",
        "  10 min 0 s: Bash, pytest",
        "  3 min 10 s: Agent",
        "  1 min 40 s: Bash, python3",
        "  1 min 0 s: Bash, pnpm",
        "  1 min 0 s: Bash, ruff",
        "  0 min 30 s: Bash, sleep",
        "  0 min 10 s: Bash, other",
        "  0 min 5 s: Grep",
        "  0 min 5 s: Bash, other",
        "  0 min 3 s: Bash, web-fetch",
    ]


def test_a_session_with_no_tool_calls_says_so() -> None:
    found = agent_time.summary(b'{"type": "system"}\n', 12.4, [1.0])
    assert found == {"seconds": 12, "in_tools": 0, "turns": None, "longest": []}
    assert agent_time.shown(found) == [
        "The session ran for 0 min 12 s, 0 min 0 s of it inside tool calls, overlapping calls counted once.",
        "Claude Code's log gives no count of the session's turns.",
        "It made no tool call.",
    ]


def test_lines_past_the_times_noted_are_left_out() -> None:
    """The runner notes a time only for a line it wrote to the log, so a line past the cap has none. A call
    with no time is left out, and a result with no time leaves its call running to the session's end."""

    def use(name: str) -> bytes:
        block = {"type": "tool_use", "id": name, "name": "Read"}
        return json.dumps({"type": "assistant", "message": {"content": [block]}}).encode()

    answer = json.dumps(
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a"}]}}
    )
    data = b"\n".join([use("a"), answer.encode(), use("b"), b""])
    assert agent_time.summary(data, 50.0, [10.0]) == {
        "seconds": 50,
        "in_tools": 40,
        "turns": None,
        "longest": [{"seconds": 40, "tool": "Read", "command": None}],
    }


@pytest.mark.parametrize(
    ("command", "word"),
    [
        pytest.param("uv run pytest", "pytest", id="a suite's word after the first"),
        pytest.param("cd backend && uv run pytest -n 4", "pytest", id="after a cd"),
        pytest.param("FOO=1 uv run ruff check .", "ruff", id="after an assignment"),
        pytest.param("(cd frontend && pnpm e2e)", "pnpm", id="in a subshell"),
        pytest.param("uv run python -m pytest", "pytest", id="as a module"),
        pytest.param("uv run docs/scripts/doctool.py lint", "doctool.py", id="a script by its path"),
        pytest.param("cd backend;uv run pyright|tail", "pyright", id="between separators"),
        # The rule's known cost: a suite's name in a message or an argument counts.
        pytest.param('git commit -m "pytest passes"', "pytest", id="a suite named in a message"),
        pytest.param("  git status", "git", id="no suite word, the first word"),
        pytest.param("/opt/agent-tools/bin/uv sync", "uv", id="a full path first"),
        pytest.param("git;ls", "git", id="before a semicolon"),
        pytest.param("make all", "other", id="a first word off the list"),
        pytest.param("FOO=1 uv run", "other", id="an assignment first and no suite"),
        pytest.param("::error::pytest ##[error]ruff", "other", id="workflow commands"),
        pytest.param("PYTEST", "other", id="another case"),
        pytest.param("x " * 64 + "pytest", "other", id="past the 64th word"),
        pytest.param("x" * 4096 + " pytest", "other", id="past the first 4 kB"),
        pytest.param("", "other", id="empty"),
        pytest.param(5, "other", id="not text"),
        pytest.param(None, "other", id="none"),
    ],
)
def test_a_commands_word_is_its_first_suite_word_or_its_first_word_or_other(command: Any, word: str) -> None:
    assert agent_time.command_word(command) == word


def test_a_huge_command_is_read_no_further_than_its_first_4_kb() -> None:
    import time

    command = "cd x && " + ";" * (10 * 1024 * 1024) + " pytest"
    began = time.monotonic()
    assert agent_time.command_word(command) == "cd"
    assert time.monotonic() - began < 1


def test_every_suite_word_is_one_of_the_command_words() -> None:
    assert set(agent_time.SUITE_WORDS) <= set(agent_time.COMMAND_WORDS)


def test_the_command_words_are_plain_and_other_isnt_one() -> None:
    assert len(set(agent_time.COMMAND_WORDS)) == len(agent_time.COMMAND_WORDS)
    assert agent_time.OTHER not in agent_time.COMMAND_WORDS
    for word in agent_time.COMMAND_WORDS:
        assert agent_time.WORD.fullmatch(word), word


@pytest.mark.parametrize(
    ("name", "kept"),
    [
        pytest.param("Bash", "Bash", id="a tool"),
        pytest.param("StructuredOutput", "StructuredOutput", id="a long name"),
        pytest.param("mcp__server__tool", "other", id="an MCP tool"),
        pytest.param("Read me", "other", id="a space"),
        pytest.param("A" * 33, "other", id="too long"),
        pytest.param("::error::", "other", id="a workflow command"),
        pytest.param(7, "other", id="not text"),
    ],
)
def test_a_tools_name_is_kept_only_in_the_fixed_pattern(name: Any, kept: str) -> None:
    assert agent_time.tool_name(name) == kept


# --- the times the runner notes -------------------------------------------------------------------


def test_more_times_than_the_runner_notes_cant_be_read(tmp_path: Path) -> None:
    path = tmp_path / agent_time.TIMES_NAME
    agent_time.write_times(path, 0.0, [1.0] * agent_time.TIMES_MAX, 2.0)
    assert agent_time.read_times(path) is not None
    agent_time.write_times(path, 0.0, [1.0] * (agent_time.TIMES_MAX + 1), 2.0)
    assert agent_time.read_times(path) is None


def test_the_times_noted_are_written_and_read_back(tmp_path: Path) -> None:
    path = tmp_path / agent_time.TIMES_NAME
    agent_time.write_times(path, 100.0, [100.5, 101.25, 103.0], 110.0)
    assert agent_time.read_times(path) == (10.0, [0.5, 1.25, 3.0])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="no file"),
        pytest.param("not json", id="not json"),
        pytest.param('{"seconds": 1}', id="no lines"),
        pytest.param('{"seconds": -1, "lines": []}', id="a negative length"),
        pytest.param('{"seconds": NaN, "lines": []}', id="not a number"),
        pytest.param('{"seconds": true, "lines": []}', id="a boolean"),
        pytest.param('{"seconds": 5, "lines": [1, "2"]}', id="a time that is text"),
        pytest.param('{"seconds": 5, "lines": [], "more": 1}', id="a key more"),
    ],
)
def test_times_that_cant_be_read_are_none(tmp_path: Path, text: str | None) -> None:
    path = tmp_path / agent_time.TIMES_NAME
    if text is not None:
        path.write_text(text)
    assert agent_time.read_times(path) is None


# --- what push holds the record to ----------------------------------------------------------------


def test_the_summary_pack_makes_fits() -> None:
    assert agent_time.fits(summary())
    assert agent_time.fits({"seconds": 0, "in_tools": 0, "turns": None, "longest": []})
    assert agent_time.fits({"seconds": agent_time.SECONDS_MAX, "in_tools": 0, "turns": 0, "longest": []})
    assert agent_time.fits({"seconds": 0, "in_tools": 0, "turns": agent_time.TURNS_MAX, "longest": []})


def changed(path: tuple[Any, ...], value: Any) -> dict[str, Any]:
    """The fixture's summary with the value at `path` set, or the key removed when `value` is `...`."""
    found = copy.deepcopy(summary())
    where: Any = found
    for key in path[:-1]:
        where = where[key]
    if value is ...:
        del where[path[-1]]
    else:
        where[path[-1]] = value
    return found


@pytest.mark.parametrize(
    "found",
    [
        pytest.param("1200", id="text"),
        pytest.param([1200, 1006, []], id="a list"),
        pytest.param(changed(("more",), 1), id="a key more"),
        pytest.param(changed(("in_tools",), ...), id="a key fewer"),
        pytest.param(changed(("seconds",), 1200.0), id="a length that isn't whole"),
        pytest.param(changed(("seconds",), True), id="a boolean"),
        pytest.param(changed(("seconds",), -1), id="a negative length"),
        pytest.param(changed(("seconds",), agent_time.SECONDS_MAX + 1), id="past the job's longest"),
        pytest.param(changed(("in_tools",), 1201), id="more in tools than the session"),
        pytest.param(changed(("in_tools",), -1), id="less than nothing in tools"),
        pytest.param(changed(("turns",), ...), id="no turns"),
        pytest.param(changed(("turns",), True), id="turns as a boolean"),
        pytest.param(changed(("turns",), 17.0), id="turns not whole"),
        pytest.param(changed(("turns",), -1), id="turns below nought"),
        pytest.param(changed(("turns",), agent_time.TURNS_MAX + 1), id="more turns than any session"),
        pytest.param(changed(("turns",), "17"), id="turns as text"),
        pytest.param(changed(("longest",), {}), id="calls not a list"),
        pytest.param(changed(("longest",), [*LONGEST, LONGEST[-1]]), id="eleven calls"),
        pytest.param(changed(("longest", 0), "600"), id="a call that isn't an object"),
        pytest.param(changed(("longest", 0, "more"), 1), id="a call with a key more"),
        pytest.param(changed(("longest", 0, "command"), ...), id="a call with a key fewer"),
        pytest.param(changed(("longest", 0, "seconds"), 1007), id="a call longer than the time in tools"),
        pytest.param(changed(("longest", 0, "seconds"), -1), id="a call of less than nothing"),
        pytest.param(changed(("longest", 0, "seconds"), 600.0), id="a call that isn't whole"),
        pytest.param(changed(("longest", 1, "seconds"), 601), id="out of order"),
        pytest.param(changed(("longest", 0, "tool"), "Read me"), id="a name off the pattern"),
        pytest.param(changed(("longest", 0, "tool"), None), id="no name"),
        pytest.param(changed(("longest", 0, "command"), "make"), id="a word off the list"),
        pytest.param(changed(("longest", 0, "command"), None), id="a command with no word"),
        pytest.param(changed(("longest", 1, "command"), "uv"), id="a word for a tool that isn't Bash"),
    ],
)
def test_a_summary_pack_doesnt_make_doesnt_fit(found: Any) -> None:
    assert not agent_time.fits(found)


def test_the_longest_session_allowed_is_past_the_fix_jobs_own_limit() -> None:
    from tests.infra.agent_runner_support import step_seconds
    from tests.infra.support import load_workflow

    job = load_workflow("agent-fix.yml")["jobs"]["fix"]["timeout-minutes"] * 60
    assert step_seconds("session") <= job <= agent_time.SECONDS_MAX
