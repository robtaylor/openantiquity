"""Spike code on a trial branch, not part of the fix run: one real session, with both skills in reach.

    python3 infra/spike_real_session.py <claude binary> <work folder> <log file> <prompt> [turns]

A real model answers, so this spends money on the account the machine is signed in with.

The fix run's flags, with the two tools added and the session held to the two skills. Two things differ
from the run, because this laptop has no sandbox: edits are accepted inside the working folder alone
(`acceptEdits`, with no rule that allows Read, Edit or Write elsewhere), and Bash is held to a short list
of git commands and the scratch project's tests. Prints the session's result and what it started.
"""

import collections
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import agent_runner

OTHER_SKILLS = (
    "deep-research",
    "dataviz",
    "update-config",
    "verify",
    "debug",
    "batch",
    "fewer-permission-prompts",
    "doctor",
    "loop",
    "schedule",
    "claude-api",
    "workflow-authoring",
    "run",
    "run-skill-generator",
    "plugin-authoring",
)
BASH = (
    "git diff",
    "git diff *",
    "git log",
    "git log *",
    "git status",
    "git status *",
    "git show *",
    "git branch",
    "git branch *",
    "git add *",
    "git commit *",
    "git rev-parse *",
    "git ls-files",
    "git ls-files *",
    "python3 -m unittest",
    "python3 -m unittest *",
)

binary, workdir, logpath, prompt = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
turns = int(sys.argv[5]) if len(sys.argv) > 5 else 60
assert binary.is_file(), binary
flags = agent_runner.flags(turns)
values = {
    "--tools": [*agent_runner.TOOLS, "Skill", "Agent"],
    "--allowedTools": ["Skill(simplify)", "Skill(code-review)", "Agent", *(f"Bash({rule})" for rule in BASH)],
    "--disallowedTools": [*agent_runner.DISALLOWED_TOOLS, *(f"Skill({name})" for name in OTHER_SKILLS)],
    "--permission-mode": ["acceptEdits"],
}
for name, value in values.items():
    flags[flags.index(name) + 1] = ",".join(value)
env = dict(os.environ)
env["DISABLE_AUTOUPDATER"] = "1"
env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
env.update(json.loads(os.environ.get("SPIKE_ENV", "{}")))
started = time.monotonic()
done = subprocess.run(
    [str(binary), *flags],
    input=prompt,
    capture_output=True,
    text=True,
    cwd=workdir,
    env=env,
    timeout=1500,
    check=False,
)
elapsed = time.monotonic() - started
logpath.write_text(done.stdout, encoding="utf-8")
print(f"exit {done.returncode}, {elapsed:.0f} seconds by the clock")
requests: dict[str, str] = {}
by_model: collections.Counter[str] = collections.Counter()
calls: collections.Counter[str] = collections.Counter()
inits = 0
for line in done.stdout.splitlines():
    try:
        m = json.loads(line)
    except ValueError:
        continue
    if m.get("type") == "system" and m.get("subtype") == "init":
        inits += 1
    if m.get("type") == "system" and m.get("subtype") == "task_started":
        print(
            "  started:",
            m.get("task_type"),
            m.get("subagent_type"),
            "depth",
            m.get("spawn_depth"),
            "background",
            m.get("is_backgrounded"),
            "-",
            str(m.get("description"))[:70],
        )
    body = m.get("message") if isinstance(m.get("message"), dict) else {}
    if m.get("type") == "assistant" and body.get("id"):
        if body["id"] not in requests:
            requests[body["id"]] = body.get("model")
            by_model[str(body.get("model"))] += 1
    for block in body.get("content") if isinstance(body.get("content"), list) else ():
        if isinstance(block, dict) and block.get("type") == "tool_use":
            where = "sub" if m.get("parent_tool_use_id") else "session"
            given = block.get("input") if isinstance(block.get("input"), dict) else {}
            detail = (
                given.get("skill")
                or given.get("subagent_type")
                or (str(given.get("command"))[:60] if block.get("name") == "Bash" else "")
            )
            calls[
                f"{where}:{block.get('name')}"
                + (f"({detail})" if block.get("name") in ("Skill", "Agent") else "")
            ] += 1
            if block.get("name") == "Agent":
                print(
                    "  agent call:",
                    where,
                    json.dumps(
                        {k: given.get(k) for k in ("subagent_type", "model", "description") if k in given}
                    ),
                )
    if m.get("type") == "result":
        print(
            "  RESULT index", m.get("result_index"), "report", "yes" if m.get("structured_output") else "none"
        )
        print(
            "  result:",
            json.dumps(
                {
                    k: m.get(k)
                    for k in (
                        "subtype",
                        "is_error",
                        "num_turns",
                        "total_cost_usd",
                        "duration_ms",
                        "duration_api_ms",
                    )
                }
            ),
        )
        print(
            "  denials:",
            json.dumps(
                [
                    (d.get("tool_name"), str(d.get("tool_input"))[:90])
                    for d in m.get("permission_denials") or []
                ]
            )[:900],
        )
        for model, usage in (m.get("modelUsage") or {}).items():
            print(
                "  model",
                model,
                json.dumps(
                    {
                        k: usage.get(k)
                        for k in (
                            "inputTokens",
                            "outputTokens",
                            "cacheReadInputTokens",
                            "cacheCreationInputTokens",
                            "costUSD",
                        )
                    }
                ),
            )
        print("  subagent_stats:", json.dumps(m.get("subagent_stats"))[:400])
        report = m.get("structured_output") or {}
        print("  report outcome:", report.get("outcome"), "| title:", str(report.get("title"))[:80])
        print("  report summary:", str(report.get("summary"))[:1400].replace("\n", " | "))
print("  init messages:", inits, "| requests seen in the log:", len(requests), dict(by_model))
print("  tool calls:", dict(calls))
