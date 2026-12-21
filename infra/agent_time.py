"""Where a fix run's session spent its time.

`infra/agent_runner.py session` notes, on the runner's own clock, when each line of the session's log
arrives, and writes those times beside the log with `write_times`, where the agent can't write.
It notes no more than `TIMES_MAX`, so a session that floods its log with lines can't make the times cost
the runner its memory. `infra/agent_runner.py pack` reads them back with `read_times`, makes `summary` of
them, the log and `turns_of` the log's results, prints `shown` of it and records it.
`infra/agent_fix.py push` holds the record to `fits`.

The log is the session's to write, so nothing it says is let out: a summary holds lengths the runner
measured, a tool's name only when it fits `TOOL_NAME`, and for a command one word of `COMMAND_WORDS`.
The log decides which calls there were and how they pair. The times are the runner's alone.

Nothing here starts a process. Standard library only.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

# The file of times beside the session's log.
TIMES_NAME = "times.json"
# How many of the longest tool calls a summary gives.
LONGEST = 10
# No session outlasts the six hours GitHub gives a job, so no record says one did.
SECONDS_MAX = 6 * 60 * 60
# The most lines the runner notes a time for. A run that wrote 104 messages in 21 minutes would take
# about 15 days to reach it, so only a session flooding its log does, and its lines past it have none.
TIMES_MAX = 150_000
# The most turns a record may give: well past the session's `--max-turns`, which a test holds under it.
TURNS_MAX = 10_000
# The tool whose calls are commands, and the word for any name or command off the lists.
COMMAND_TOOL = "Bash"
OTHER = "other"
# A tool's name as Claude Code's own tools are named, and as no workflow command, path or sentence is.
TOOL_NAME = re.compile(r"[A-Z][A-Za-z]{0,31}")
# How a command is split into words: at white space, at what the shell reads between commands, and at
# quotes. Only the first `COMMAND_BYTES` characters and `COMMAND_WORDS_MAX` words are looked at.
SEPARATORS = frozenset(" \t\n\r\f\v;&|()<>'\"`")
COMMAND_BYTES = 4096
COMMAND_WORDS_MAX = 64
WORD = re.compile(r"[a-z][a-z0-9.-]*")
# The words that run a suite, a check or the fetcher, the first of which in a command is its word, so
# `cd backend && uv run pytest` says `pytest`. A suite's name in a message or an argument counts too.
SUITE_WORDS = (
    "pytest",
    "ruff",
    "pyright",
    "pnpm",
    "npm",
    "npx",
    "playwright",
    "vitest",
    "tsc",
    "actionlint",
    "psql",
    "web-fetch",
    "doctool.py",
    "build-book.py",
)
# The words a command's word can be: the suites' above, and what a command with none of them starts with,
# the interpreters, git, waiting, and the commands that read and move about the clone. What a word stands
# for is enough to say where the time went. Anything else is `OTHER`.
COMMAND_WORDS = (
    *SUITE_WORDS,
    "uv",
    "python",
    "python3",
    "node",
    "git",
    "sleep",
    "timeout",
    "date",
    "cd",
    "ls",
    "cat",
    "grep",
    "rg",
    "find",
    "sed",
    "head",
    "tail",
    "wc",
    "echo",
    "mkdir",
)
SUMMARY_FIELDS = ("seconds", "in_tools", "turns", "longest")
CALL_FIELDS = ("seconds", "tool", "command")


def write_times(path: Path, began: float, arrived: Sequence[float], ended: float) -> None:
    """Write the session's length and each line's time since `began`, all of them on one monotonic clock."""
    lines = [round(max(0.0, each - began), 3) for each in arrived]
    path.write_text(json.dumps({"seconds": round(max(0.0, ended - began), 3), "lines": lines}))


def number(found: Any) -> bool:
    return type(found) in (int, float) and math.isfinite(found) and found >= 0


def read_times(path: Path) -> tuple[float, list[float]] | None:
    """The session's length and its lines' times, or None when there is no file of them that can be read."""
    try:
        found = json.loads(path.read_text())
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(found, dict) or set(found) != {"seconds", "lines"}:
        return None
    seconds, lines = found["seconds"], found["lines"]
    if not number(seconds) or not isinstance(lines, list) or len(lines) > TIMES_MAX:
        return None
    if not all(number(each) for each in lines):
        return None
    return float(seconds), [float(each) for each in lines]


def tool_name(name: Any) -> str:
    return name if isinstance(name, str) and TOOL_NAME.fullmatch(name) else OTHER


def words_of(command: str) -> list[str]:
    """The command's first `COMMAND_WORDS_MAX` words in its first `COMMAND_BYTES` characters, each as the last
    part of its path. One pass over those characters, with no pattern."""
    found: list[str] = []
    word: list[str] = []
    for char in command[:COMMAND_BYTES]:
        if char not in SEPARATORS:
            word.append(char)
            continue
        if word:
            found.append("".join(word).rsplit("/", 1)[-1])
            word = []
            if len(found) == COMMAND_WORDS_MAX:
                return found
    if word:
        found.append("".join(word).rsplit("/", 1)[-1])
    return found[:COMMAND_WORDS_MAX]


def command_word(command: Any) -> str:
    """The first of a command's words that is one of `SUITE_WORDS`, or else its first word when that is one of
    `COMMAND_WORDS`, or else `OTHER`."""
    if not isinstance(command, str):
        return OTHER
    words = words_of(command)
    suite = next((word for word in words if word in SUITE_WORDS), None)
    if suite is not None:
        return suite
    return words[0] if words and words[0] in COMMAND_WORDS else OTHER


def turns_of(results: Sequence[Any]) -> int | None:
    """The turns Claude Code's last result message gives, when that is a whole number up to `TURNS_MAX`."""
    last = results[-1] if results else None
    turns = last.get("num_turns") if isinstance(last, dict) else None
    return turns if whole(turns, TURNS_MAX) else None


def blocks(message: dict[str, Any]) -> list[Any]:
    inner = message.get("message")
    content = inner.get("content") if isinstance(inner, dict) else None
    return content if isinstance(content, list) else []


def calls(data: bytes, lines: Sequence[float]) -> list[tuple[float, float | None, str, str | None]]:
    """Each tool call the log shows: when the line that made it arrived, when the line with its result
    did or None, the tool's name and, for a command, its word. A call is known by its first line, and a
    line with no time noted is passed over."""
    started: dict[str, tuple[float, str, str | None]] = {}
    answered: dict[str, float] = {}
    for at, line in zip(lines, data.split(b"\n"), strict=False):
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(message, dict) or message.get("type") not in ("assistant", "user"):
            continue
        for block in blocks(message):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and isinstance(block.get("id"), str):
                if block["id"] not in started:
                    name = tool_name(block.get("name"))
                    given = block.get("input")
                    word = (
                        command_word(given.get("command") if isinstance(given, dict) else None)
                        if name == COMMAND_TOOL
                        else None
                    )
                    started[block["id"]] = (at, name, word)
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in started:
                # Only a call already made is answered, so a result written before it changes nothing.
                answered.setdefault(block["tool_use_id"], at)
    found = []
    for use, (at, name, word) in started.items():
        done = answered.get(use)
        found.append((at, done if done is not None and done >= at else None, name, word))
    return found


def summary(data: bytes, seconds: float, lines: Sequence[float], turns: int | None = None) -> dict[str, Any]:
    """The session's length, the time inside tool calls with overlapping calls counted once, its turns, and
    its `LONGEST` longest calls, each in whole seconds. A call with no result runs to the session's end."""
    spans = sorted(
        (
            (min(at, seconds), min(seconds if done is None else done, seconds), name, word)
            for at, done, name, word in calls(data, lines)
        ),
        key=lambda span: span[:2],
    )
    inside = 0.0
    reach = 0.0
    for start, end, _, _ in spans:
        if end > reach:
            inside += end - max(start, reach)
            reach = end
    # The longest first, and calls of one length in the order they started.
    longest = sorted(spans, key=lambda span: (-round(span[1] - span[0]), span[0]))[:LONGEST]
    return {
        "seconds": round(seconds),
        "in_tools": round(inside),
        "turns": turns,
        "longest": [
            {"seconds": round(end - start), "tool": name, "command": word}
            for start, end, name, word in longest
        ],
    }


def whole(found: Any, most: int) -> bool:
    return type(found) is int and 0 <= found <= most


def call_fits(call: Any, most: int) -> bool:
    if not isinstance(call, dict) or set(call) != set(CALL_FIELDS):
        return False
    tool, command = call["tool"], call["command"]
    if not isinstance(tool, str) or not (tool == OTHER or TOOL_NAME.fullmatch(tool)):
        return False
    if tool == COMMAND_TOOL:
        named = command == OTHER or command in COMMAND_WORDS
    else:
        named = command is None
    return named and whole(call["seconds"], most)


def fits(found: Any) -> bool:
    """Whether `found` is a summary `summary` can make: its keys and no others, whole seconds no more than
    `SECONDS_MAX`, no more inside tools than the session's length, and at most `LONGEST` calls, the longest
    first, each no longer than the time inside tools, with a name in the pattern and a word from the list
    for a command alone. Its turns are null or a whole number up to `TURNS_MAX`."""
    if not isinstance(found, dict) or set(found) != set(SUMMARY_FIELDS):
        return False
    seconds, inside, turns, longest = (found[field] for field in SUMMARY_FIELDS)
    if not whole(seconds, SECONDS_MAX) or not whole(inside, seconds):
        return False
    if turns is not None and not whole(turns, TURNS_MAX):
        return False
    if not isinstance(longest, list) or len(longest) > LONGEST:
        return False
    if not all(call_fits(call, inside) for call in longest):
        return False
    lengths = [call["seconds"] for call in longest]
    return lengths == sorted(lengths, reverse=True)


def length(seconds: int) -> str:
    return f"{seconds // 60} min {seconds % 60} s"


def shown(found: dict[str, Any]) -> list[str]:
    """The lines for the step's log, from a summary that fits. Every word is this module's or held to its
    pattern or list."""
    assert fits(found), "only a summary that fits is shown"
    said = [
        f"The session ran for {length(found['seconds'])}, {length(found['in_tools'])} of it inside tool "
        "calls, overlapping calls counted once.",
        "Claude Code's log gives no count of the session's turns."
        if found["turns"] is None
        else f"Claude Code's last result gives {found['turns']} turns.",
    ]
    if not found["longest"]:
        return [*said, "It made no tool call."]
    said.append(f"Its {len(found['longest'])} longest tool calls:")
    for call in found["longest"]:
        word = f", {call['command']}" if call["command"] is not None else ""
        said.append(f"  {length(call['seconds'])}: {call['tool']}{word}")
    return said
