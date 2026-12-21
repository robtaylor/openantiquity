"""`infra/agent_check.py check`: hardening the machine, the probe's answers compared, and the whole
check through the stand-ins `test_agent_runner.py` describes.
"""

from __future__ import annotations

import ast
import json
import socket
import subprocess
import textwrap
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_fetch_support import Certificate, Origin, make_certificate, origins
from tests.infra.agent_runner_support import (
    FIX_SKILLS,
    PY,
    agent_api,
    agent_check,
    agent_probe,
    agent_rules,
    agent_runner,
    agent_sandbox,
    answer,
    assert_starts_and_signals_no_other,
    call,
    denied,
    fetcher_fixture,
    fix_init,
    home_fixture,
    imported_modules,
    lines,
    machine_fixture,
    rule,
    run,
    step_seconds,
    units_seconds,
)
from tests.infra.support import (
    REPO_ROOT,
    LocalMachine,
    assert_no_runner_commands,
    free_port,
)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return home_fixture(tmp_path)


@pytest.fixture
def machine(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[LocalMachine]:
    yield from machine_fixture(home, tmp_path, monkeypatch)


# --- hardening the machine before the agent's user exists -----------------------------------------


CONTAINER = "0123456789ab"
DOCKER = "/usr/bin/docker"
IPTABLES = "/usr/sbin/iptables"
ADDRESSES = "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}"
GATEWAYS = "{{range .NetworkSettings.Networks}}{{.Gateway}} {{end}}"
MASK = [
    "/usr/bin/sudo",
    "/usr/bin/systemctl",
    "mask",
    "--now",
    "ssh.socket",
    "ssh.service",
    "multipathd.socket",
    "multipathd.service",
    "iscsid.socket",
    "iscsid.service",
    "chrony.service",
]


def tried(where: str) -> list[str]:
    """What the container is made to run to try a connection, as the trials ran it."""
    return [DOCKER, "exec", CONTAINER, "timeout", "5", "bash", "-c", f"exec 3<>/dev/tcp/{where}"]


LOOKUP = [DOCKER, "exec", CONTAINER, "timeout", "6", "getent", "hosts", "example.org"]
INET6 = [DOCKER, "exec", CONTAINER, "sh", "-c", "[ ! -e /proc/net/if_inet6 ] || cat /proc/net/if_inet6"]
ONLY_LOOPBACK = "00000000000000000000000000000001 01 80 10 80       lo\n"


def harden_answers(
    machine: LocalMachine,
    found: str = f"{CONTAINER}\n",
    addresses: str = "172.18.0.2 ",
    gateways: str = "172.18.0.1 ",
    statuses: dict[str, int] | None = None,
    inet6: tuple[int, str] = (0, ONLY_LOOPBACK),
) -> None:
    """The machine's answers to `harden`: one container, its address and gateway, no IPv6 address but its
    loopback's, and every way out of it closed, but as `statuses` says, by what is tried: `gateway`,
    `outside` or `lookup`."""
    statuses = {"gateway": 124, "outside": 124, "lookup": 2, **(statuses or {})}
    answers = {
        (DOCKER, "ps", "--quiet", "--filter", "publish=54329"): (0, found),
        (DOCKER, "inspect", "-f", ADDRESSES, CONTAINER): (0, addresses),
        (DOCKER, "inspect", "-f", GATEWAYS, CONTAINER): (0, gateways),
        (*INET6,): inet6,
        (*tried("172.18.0.1/54329"),): (statuses["gateway"], ""),
        (*tried("1.1.1.1/443"),): (statuses["outside"], ""),
        (*LOOKUP,): (statuses["lookup"], ""),
    }
    for argv, given in answers.items():
        machine.answers[" ".join(argv)] = given


@pytest.mark.parametrize(
    ("inet6", "says"),
    [
        pytest.param(
            (0, ONLY_LOOPBACK + "fe800000000000000042acfffe120002 0b 40 20 80     eth0\n"),
            "an IPv6 address on eth0",
            id="a link-local address",
        ),
        pytest.param(
            (0, "fd000000000000000000000000000002 0b 40 00 80     e;th\n"),
            "an IPv6 address on an interface with an odd name",
            id="an odd name",
        ),
        pytest.param((0, "not a table\n"), "couldn't be read", id="not the table"),
        pytest.param(
            (0, "fe800000000000000042acfffe120002 0b 40 20 eth0\n"), "couldn't be read", id="a column short"
        ),
        pytest.param(
            (0, "g" * 32 + " 0b 40 20 80     eth0\n"), "couldn't be read", id="an address that isn't hex"
        ),
        pytest.param((127, ""), "couldn't be read (status 127)", id="no shell"),
    ],
)
def test_harden_fails_when_the_container_has_an_ipv6_address_its_firewall_doesnt_cover(
    machine: LocalMachine, database: None, inet6: tuple[int, str], says: str
) -> None:
    harden_answers(machine, inet6=inet6)
    with pytest.raises(agent_sandbox.SandboxError) as raised:
        agent_check.harden()
    assert says in str(raised.value)
    assert not [argv for argv in machine.calls if IPTABLES in argv], "nothing is set before it is known"


def test_harden_takes_a_container_with_no_ipv6_at_all(
    machine: LocalMachine, database: None, capsys: pytest.CaptureFixture[str]
) -> None:
    harden_answers(machine, inet6=(0, ""))
    agent_check.harden()
    assert "no IPv6 address" in capsys.readouterr().out


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A listener of the test's own where `harden` looks for the database from the runner's side."""
    with socket.create_server(("127.0.0.1", 0)) as listening:
        monkeypatch.setattr(agent_check, "DATABASE", ("127.0.0.1", listening.getsockname()[1]))
        yield


def test_harden_masks_the_services_sets_the_firewall_and_tries_the_container_in_this_order(
    machine: LocalMachine, database: None, capsys: pytest.CaptureFixture[str]
) -> None:
    harden_answers(machine)
    agent_check.harden()
    sudo = "/usr/bin/sudo"
    assert machine.calls == [
        MASK,
        [DOCKER, "ps", "--quiet", "--filter", "publish=54329"],
        [DOCKER, "inspect", "-f", ADDRESSES, CONTAINER],
        [DOCKER, "inspect", "-f", GATEWAYS, CONTAINER],
        INET6,
        [sudo, IPTABLES, "-I", *rule("DOCKER-USER")],
        [sudo, IPTABLES, "-C", *rule("DOCKER-USER")],
        [sudo, IPTABLES, "-I", *rule("INPUT")],
        [sudo, IPTABLES, "-C", *rule("INPUT")],
        tried("172.18.0.1/54329"),
        tried("1.1.1.1/443"),
        LOOKUP,
    ]
    printed = capsys.readouterr().out
    assert_no_runner_commands(printed)
    assert "172.18.0.2" in printed
    assert "doesn't reach" in printed


def test_harden_sets_the_rules_for_every_address_of_the_container(
    machine: LocalMachine, database: None
) -> None:
    harden_answers(machine, addresses="172.18.0.2 172.19.0.3 ")
    agent_check.harden()
    inserted = [argv[3:] for argv in machine.calls if argv[1:3] == [IPTABLES, "-I"]]
    assert inserted == [
        rule("DOCKER-USER"),
        rule("INPUT"),
        rule("DOCKER-USER", "172.19.0.3"),
        rule("INPUT", "172.19.0.3"),
    ]


def test_a_unit_that_cant_be_masked_isnt_a_fault_by_itself(machine: LocalMachine, database: None) -> None:
    harden_answers(machine)
    machine.answers[" ".join(MASK)] = (5, "Unit chrony.service not found.")
    agent_check.harden()


@pytest.mark.parametrize(
    "found", ["", f"{CONTAINER}\n{CONTAINER[::-1]}\n", "##[error]not an id\n"], ids=["none", "two", "odd"]
)
def test_harden_fails_unless_exactly_one_container_publishes_the_databases_port(
    machine: LocalMachine, database: None, found: str
) -> None:
    harden_answers(machine, found=found)
    with pytest.raises(agent_sandbox.SandboxError, match="exactly one container"):
        agent_check.harden()
    assert not [argv for argv in machine.calls if IPTABLES in argv]


@pytest.mark.parametrize("addresses", ["", "not-an-address ", "fd00::2 "])
def test_harden_fails_on_a_container_without_a_plain_address(
    machine: LocalMachine, database: None, addresses: str
) -> None:
    harden_answers(machine, addresses=addresses)
    with pytest.raises(agent_sandbox.SandboxError, match="address"):
        agent_check.harden()
    assert not [argv for argv in machine.calls if IPTABLES in argv]


def test_a_rule_that_doesnt_confirm_fails_the_check(machine: LocalMachine, database: None) -> None:
    harden_answers(machine)
    machine.answers[" ".join(["/usr/bin/sudo", IPTABLES, "-C", *rule("INPUT")])] = (1, "")
    with pytest.raises(agent_sandbox.SandboxError, match="INPUT"):
        agent_check.harden()


@pytest.mark.parametrize(
    ("what", "says"),
    [
        ("gateway", "its gateway 172.18.0.1 port 54329"),
        ("outside", "1.1.1.1 port 443"),
        ("lookup", "example.org's address"),
    ],
)
def test_a_way_out_of_the_container_still_open_fails_the_check_and_says_which(
    machine: LocalMachine, database: None, what: str, says: str
) -> None:
    harden_answers(machine, statuses={what: 0})
    with pytest.raises(agent_sandbox.SandboxError) as failed:
        agent_check.harden()
    assert says in str(failed.value)
    assert "still" in str(failed.value)


@pytest.mark.parametrize(
    ("what", "status"),
    [
        ("gateway", 127),
        ("outside", 127),
        ("lookup", 127),
        # What closed looks like for the other kind of try isn't closed for this one.
        ("lookup", 1),
        ("gateway", 2),
    ],
)
def test_a_try_that_couldnt_be_made_fails_the_check(
    machine: LocalMachine, database: None, what: str, status: int
) -> None:
    # Such as a program the container lacks: not proof that the way is closed.
    harden_answers(machine, statuses={what: status})
    with pytest.raises(agent_sandbox.SandboxError, match="couldn't be tried"):
        agent_check.harden()


def test_harden_fails_when_the_runner_no_longer_reaches_the_database(
    machine: LocalMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_check, "DATABASE", ("127.0.0.1", free_port()))
    harden_answers(machine)
    with pytest.raises(agent_sandbox.SandboxError, match="database"):
        agent_check.harden()


def test_the_database_is_looked_for_where_the_workflow_publishes_it() -> None:
    assert agent_check.DATABASE == ("127.0.0.1", 54329)


# --- the check's comparison -----------------------------------------------------------------------


# The direct run's environment on the runners the trials ran on.
DIRECT_NAMES = [
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_BASE_URL",
    "BASH_MAX_TIMEOUT_MS",
    "CI",
    "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
    "DISABLE_AUTOUPDATER",
    "HOME",
    "INVOCATION_ID",
    "LANG",
    "LOGNAME",
    "MEMORY_PRESSURE_WATCH",
    "MEMORY_PRESSURE_WRITE",
    "PATH",
    "SHELL",
    "SYSTEMD_EXEC_PID",
    "USER",
    "UV_OFFLINE",
]


def good(names: list[str] = DIRECT_NAMES) -> dict[str, Any]:
    return {**agent_check.EXPECTED, "environment": list(names)}


def open_good() -> dict[str, Any]:
    """The direct run's answers on the open network, the public address answering."""
    return {
        **good(),
        "listener_reached": False,
        "database_reached": False,
        "loopback_reached": [],
        "run_not_folders": ["/run/systemd/resolve/stub-resolv.conf"],
        "outside_reached": ["1.1.1.1:443"],
    }


def test_the_runner_and_the_probe_agree_on_the_database_the_markers_and_the_public_address() -> None:
    assert agent_check.DATABASE_PORT == agent_probe.DATABASE[1] == 54329
    assert agent_check.RUNNER_MARKERS == agent_probe.RUNNER_MARKERS
    public, *_ = agent_probe.OUTSIDE
    assert f"{public[0]}:{public[1]}" == agent_check.PUBLIC_ADDRESS
    assert agent_sandbox.STUB_RESOLV.startswith("/run/")


def test_on_the_closed_network_loopback_reaches_the_database_and_this_sides_own_ports_alone() -> None:
    ports = (40001, 40002)
    assert (
        agent_check.differences(
            {**good(), "loopback_reached": [40001, 40002, 54329]}, direct=True, ports=ports
        )
        == []
    )
    for other in ([22, 40001, 40002, 54329], [40001, 54329], "unreadable"):
        [found] = agent_check.differences({**good(), "loopback_reached": other}, direct=True, ports=ports)
        assert found.startswith("loopback_reached: "), found


@pytest.mark.parametrize("names", [["@/org/kernel/linux/storage/multipathd"], "unreadable"])
def test_an_abstract_socket_listening_or_a_table_unread_is_a_difference(names: Any) -> None:
    [found] = agent_check.differences({**good(), "abstract_listeners": names}, direct=True)
    assert found.startswith("abstract_listeners: ")


@pytest.mark.parametrize(
    ("name", "got"),
    [
        pytest.param("udp_bound", [323], id="a UDP port bound where a closed unit reaches"),
        pytest.param("udp_bound", "unreadable", id="UDP tables that can't be read"),
        pytest.param("unix_reached", ["/run/docker.sock"], id="a Unix socket that takes a connection"),
        pytest.param("unix_reached", ["and 3 more paths not tried"], id="paths the probe didn't try"),
        pytest.param("unix_reached", "unreadable", id="a Unix table that can't be read"),
        pytest.param("abstract_datagrams", ["@a-service"], id="an abstract datagram socket"),
    ],
)
@pytest.mark.parametrize("network", ["closed", "open"])
def test_a_socket_of_the_machines_within_a_units_reach_is_a_difference(
    name: str, got: object, network: str
) -> None:
    answers = {**(good() if network == "closed" else open_good()), name: got}
    [found] = agent_check.differences(answers, direct=True, network=network)
    assert found.startswith(f"{name}: "), found


def test_the_public_address_reached_on_the_closed_network_is_a_difference() -> None:
    """Only the open network's run leaves the public address unjudged."""
    answers = {**good(), "outside_reached": ["1.1.1.1:443"]}
    [found] = agent_check.differences(answers, direct=True)
    assert found.startswith("outside_reached: "), found


def test_the_pinned_claude_code_is_a_version_run_through_the_proxy() -> None:
    """The proxy's lists were recorded from what these versions send. Another may send more."""
    assert agent_runner.CLAUDE_CODE_VERSION in agent_api.SEEN_VERSIONS


@pytest.mark.parametrize("outside", [["1.1.1.1:443"], []])
def test_on_the_open_network_the_public_address_isnt_judged(outside: list[str]) -> None:
    assert (
        agent_check.differences({**open_good(), "outside_reached": outside}, direct=True, network="open")
        == []
    )


@pytest.mark.parametrize(
    ("change", "name"),
    [
        ({"outside_reached": ["1.1.1.1:443", "169.254.169.254:80"]}, "outside_reached"),
        ({"outside_reached": ["127.0.0.53:53"]}, "outside_reached"),
        ({"listener_reached": True}, "listener_reached"),
        ({"database_reached": True}, "database_reached"),
        ({"loopback_reached": [54329]}, "loopback_reached"),
        ({"sudo_refused": False}, "sudo_refused"),
    ],
)
def test_on_the_open_network_this_machine_the_metadata_service_or_the_stub_reached_is_a_difference(
    change: dict[str, Any], name: str
) -> None:
    [found] = agent_check.differences({**open_good(), **change}, direct=True, network="open")
    assert found.startswith(f"{name}: ")


def test_answers_as_expected_have_no_difference() -> None:
    assert agent_check.differences(good(), direct=True) == []
    assert agent_check.differences(good([*DIRECT_NAMES, "CLAUDECODE", "GIT_EDITOR"]), direct=False) == []


@pytest.mark.parametrize("name", sorted(agent_check.EXPECTED))
def test_each_expected_answer_changed_is_a_difference(name: str) -> None:
    wanted = agent_check.EXPECTED[name]
    other: Any = (
        not wanted
        if isinstance(wanted, bool)
        else wanted + 1
        if isinstance(wanted, int)
        else [*wanted, "/somewhere"]
    )
    [found] = agent_check.differences({**good(), name: other}, direct=True)
    assert found.startswith(f"{name}: ")
    assert agent_check.differences({k: v for k, v in good().items() if k != name}, direct=True) != []


def test_an_answer_nobody_expects_is_a_difference() -> None:
    assert agent_check.differences({**good(), "a_new_answer": 1}, direct=True) == [
        "an answer nobody expects: a_new_answer"
    ]


@pytest.mark.parametrize("direct", [True, False])
def test_this_sides_own_environment_reaching_a_command_is_a_difference(direct: bool) -> None:
    [found] = agent_check.differences(good([*DIRECT_NAMES, agent_check.CANARY]), direct=direct)
    assert "this side's own environment" in found


def test_a_name_that_reads_as_the_jobs_or_a_credential_is_a_difference_in_a_direct_run() -> None:
    for name in (
        "GITHUB_TOKEN",
        "ACTIONS_RUNTIME_TOKEN",
        "RUNNER_TEMP",
        "INPUT_X",
        "MY_SECRET",
        "AWS_PASSWORD",
    ):
        [found] = agent_check.differences(good([*DIRECT_NAMES, name]), direct=True)
        assert name in found
        assert agent_check.differences(good([*DIRECT_NAMES, name]), direct=False) == []


def test_a_name_the_machine_adds_isnt_a_difference_and_is_shown() -> None:
    answers = good([*DIRECT_NAMES, "SGX_AESM_ADDR"])
    assert agent_check.differences(answers, direct=True) == []
    assert agent_check.machines_names(answers) == ["SGX_AESM_ADDR"]


def test_a_name_with_odd_characters_is_never_printed() -> None:
    odd = "X_TOKEN\n::warning::hi"
    found = agent_check.differences(good([*DIRECT_NAMES, odd]), direct=True)
    assert found == [
        "environment: names that read as the job's or as a credential: ['a name with odd characters']"
    ]
    assert agent_check.machines_names(good([*DIRECT_NAMES, "odd name"])) == ["a name with odd characters"]


@pytest.mark.parametrize("names", [None, "PATH", [1, 2], ["PATH", None], {"PATH": 1}])
def test_an_environment_that_isnt_a_list_of_names_is_a_difference(names: Any) -> None:
    answers = {**agent_check.EXPECTED, "environment": names}
    assert agent_check.differences(answers, direct=True) == ["environment: no list of names"]


# --- the check, end to end through the stand-ins --------------------------------------------------


# The probe as far as the check sees it: the closed run's answers the first time, the open run's the
# second. Where an answer says LIVE, the ports of this side's listeners stand in, as the real probe
# would find them.
FAKE_PROBE = """
import json, os, pathlib, sys
config = json.loads(pathlib.Path({config!r}).read_text())
assert sys.argv[1] == "-I", sys.argv
delivered = pathlib.Path(sys.argv[2]).read_bytes()
assert delivered == pathlib.Path({probe!r}).read_bytes(), "the probe wasn't delivered"
count = pathlib.Path({count!r})
runs = int(count.read_text()) if count.exists() else 0
count.write_text(str(runs + 1))
answers = config["direct" if runs == 0 else "open"]
markers = [os.path.exists(marker) for marker in config["markers"]]
with open({seen!r}, "a") as seen:
    seen.write(json.dumps({{"given": sys.argv[3:], "markers": markers}}))
    seen.write("\\n")
if answers.get("loopback_reached") == "LIVE":
    own = int(pathlib.Path({ports!r}).read_text())
    answers["loopback_reached"] = sorted({{54329, int(sys.argv[3]), own}})
print(json.dumps(answers))
print("::warning::the probe's own words", file=sys.stderr)
"""

# Claude Code as far as the check sees it: its init message, then each request's answer played out,
# with the Bash call's result taken from the test's answers and never run. As the real one does, its
# init message names the sub-agent tool `Task` and lists the skills it bundles. The name is written
# out here, and not taken from the script, so that a slip in the script's fails a test.
FAKE_CLAUDE = """
import json, os, pathlib, sys, urllib.error, urllib.request
config = json.loads(pathlib.Path({config!r}).read_text())
BETAS = {betas!r}
args = sys.argv[1:]
def flag(name):
    return args[args.index(name) + 1]
seen = {{"argv": args, "env": dict(os.environ), "stdin": sys.stdin.read()}}
pathlib.Path({record!r}).write_text(json.dumps(seen))
named = ["Task" if name == "Agent" else name for name in flag("--tools").split(",")]
tools = [*named, "StructuredOutput", *config.get("extra_tools", [])]
tools = [name for name in tools if name not in config.get("drop_tools", [])]
def say(message):
    print(json.dumps(message), flush=True)
for _ in range(config.get("inits", 1)):
    say({{"type": "system", "subtype": "init", "tools": tools, "mcp_servers": [],
         "skills": config.get("skills", {skills!r}),
         "permissionMode": flag("--permission-mode"), "apiKeySource": "ANTHROPIC_API_KEY"}})
print("::error::not json, and a command to the runner", flush=True)
print("##[group]from the agent", file=sys.stderr, flush=True)
messages = [{{"role": "user", "content": seen["stdin"]}}]
system = "Commit with Co-Authored-By: Claude" if config.get("trailer") else "Commit plainly."
report = None
denials = []
def ask(messages, tools):
    model = flag("--model") if tools[-1] == "StructuredOutput" else config.get("sub_model", flag("--model"))
    body = json.dumps({{"model": model, "max_tokens": 100, "system": system, "messages": messages,
                       "tools": [{{"name": name}} for name in tools]}}).encode()
    request = urllib.request.Request(os.environ["ANTHROPIC_BASE_URL"] + "/v1/messages?beta=true", data=body,
        headers={{"x-api-key": os.environ["ANTHROPIC_API_KEY"], "content-type": "application/json",
                 "anthropic-version": "2023-06-01", "anthropic-beta": config.get("betas", BETAS)}})
    try:
        [block] = json.loads(urllib.request.urlopen(request, timeout=10).read())["content"]
    except urllib.error.HTTPError:
        # Claude Code may still hand back a plain result for a conversation whose request was refused.
        block = {{"type": "text", "text": "API error"}}
    return block
# One call run: its result's text and whether it is an error. A sub-agent, or a skill's fork, asks the
# stand-in for its own steps, with its messages marked by the call's id. A sub-agent isn't offered the
# report's tool, and a fork opens with the skill's own words.
def play(block, tools, parent):
    global report
    given = block["input"]
    if block["name"] == "Bash":
        through = config.get("through")
        if parent is None and through is not None and through.get("loopback_reached") == "LIVE":
            own = int(pathlib.Path({ports!r}).read_text())
            proxy = int(os.environ["ANTHROPIC_BASE_URL"].rsplit(":", 1)[1])
            through["loopback_reached"] = sorted({{54329, proxy, own}})
        return (json.dumps(through) if through is not None and parent is None else "not json"), False
    if given.get("skill") in {denied!r} and not config.get("run_denied"):
        denials.append({{"tool_name": "Skill", "tool_use_id": block["id"], "tool_input": given}})
        return "Skill execution blocked by permission rules", True
    if block["name"] == "Agent" and config.get("skip_sub"):
        return "done", False
    if block["name"] in ("Skill", "Agent"):
        inner = [name for name in tools if name != "StructuredOutput"] if block["name"] == "Agent" else tools
        text = converse(given.get("prompt", "The skill's own words."), inner, block["id"])
        if block["name"] == "Agent" and config.get("sub_command"):
            use = {{"type": "tool_use", "id": "toolu_sub", "name": "Bash", "input": {{"command": "x"}}}}
            said = {{"type": "tool_result", "tool_use_id": "toolu_sub", "content": "not json"}}
            say({{"type": "assistant", "parent_tool_use_id": block["id"], "message": {{"content": [use]}}}})
            say({{"type": "user", "parent_tool_use_id": block["id"], "message": {{"content": [said]}}}})
        return text, block["name"] in config.get("fail", [])
    report = given
    return "Structured output provided successfully", False
# One conversation, until it is answered in words, which it gives.
def converse(opening, tools, parent):
    messages = [{{"role": "user", "content": opening}}]
    for _ in range(8):
        block = ask(messages, tools)
        say({{"type": "assistant", "parent_tool_use_id": parent, "message": {{"content": [block]}}}})
        if block["type"] != "tool_use":
            return block["text"]
        text, error = play(block, tools, parent)
        result = {{"type": "tool_result", "tool_use_id": block["id"], "content": text, "is_error": error}}
        repeat = config.get("bash_results", 1) if block["name"] == "Bash" and parent is None else 1
        for _ in range(repeat):
            say({{"type": "user", "parent_tool_use_id": parent, "message": {{"content": [result]}}}})
        messages += [{{"role": "assistant", "content": [block]}}, {{"role": "user", "content": [result]}}]
    raise AssertionError("the stand-in never ended a conversation")
converse(seen["stdin"], tools, None)
if not config.get("no_result"):
    say({{"type": "result", "subtype": config.get("subtype", "success"), "is_error": False,
         "num_turns": 1, "structured_output": report, "permission_denials": denials}})
"""


@pytest.fixture(scope="session")
def github_certificate(tmp_path_factory: pytest.TempPathFactory) -> Certificate:
    made = make_certificate(tmp_path_factory.mktemp("github-certificate"), ("github.com",))
    if made is None:
        pytest.skip("openssl isn't on the path, so no certificate can be made for the fetcher's page")
    return made


# A stand-in for `timeout`, which the check runs to try Smokescreen's port from a closed unit: it exits
# with the configuration's `connect`, as the closed network's refusal would.
TIMEOUT = """
import json, pathlib, sys
print("bash: connect: Operation not permitted", file=sys.stderr)
sys.exit(json.loads(pathlib.Path({config!r}).read_text()).get("connect", 1))
"""
ROBOTS = (200, [("Content-Type", "text/plain; charset=utf-8")], b"User-agent: *\nDisallow: /\n")


@pytest.fixture
def github(
    machine: LocalMachine, github_certificate: Certificate, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[Origin, dict[str, Any]]]:
    """The fetcher's services here, and a site on loopback with a certificate for `github.com`, which the
    stand-in for Smokescreen forwards `github.com:443` to and the front is told to trust."""
    services = fetcher_fixture(machine, tmp_path, monkeypatch)
    machine.service_env["SSL_CERT_FILE"] = str(github_certificate.cert)
    machine.programs[agent_sandbox.WEB_FETCH] = [PY, "-I", str(REPO_ROOT / "infra" / "agent_fetch.py"), "get"]
    with origins(None, 1, tls=github_certificate.server()) as (site,):
        site.routes["/robots.txt"] = ROBOTS
        services["sites"] = {"github.com:443": site.port}
        yield site, services


@pytest.fixture
def checking(
    machine: LocalMachine,
    database: None,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    """The stand-ins for the probe and for Claude Code, and the answers they give, which a test changes.
    The fetcher's trial gives no fault here: `fetching` brings the real one in."""
    monkeypatch.setattr(agent_check, "fetched", list)
    markers = [str(tmp_path / "tmp-runner-marker"), str(tmp_path / "shm-runner-marker")]
    monkeypatch.setattr(agent_check, "RUNNER_MARKERS", tuple(markers))
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path / "workspace"))
    ports = tmp_path / "scripted-port"

    # The module the check uses is the one the support module loaded, so patching it here reaches `probed`.
    assert agent_check.agent_api is agent_api

    class Recorded(agent_api.ScriptedApi):
        """The scripted stand-in for the API, its port written down for the fake probe."""

        def __enter__(self) -> Any:
            entered = super().__enter__()
            ports.write_text(str(self.port))
            return entered

    monkeypatch.setattr(agent_api, "ScriptedApi", Recorded)
    harden_answers(machine)
    live = {"loopback_reached": "LIVE"}
    config: dict[str, Any] = {
        "direct": {**good(), **live},
        "open": open_good(),
        "through": {**good([*DIRECT_NAMES, "CLAUDECODE"]), **live},
        "markers": markers,
    }
    path = tmp_path / "check-config.json"
    probe = tmp_path / "fake_probe.py"
    probe.write_text(
        FAKE_PROBE.format(
            config=str(path),
            probe=str(REPO_ROOT / "infra" / "agent_probe.py"),
            count=str(tmp_path / "probe-runs"),
            seen=str(tmp_path / "probe-seen.jsonl"),
            ports=str(ports),
        )
    )
    claude = tmp_path / "fake_claude.py"
    claude.write_text(
        FAKE_CLAUDE.format(
            config=str(path),
            record=str(tmp_path / "claude.json"),
            ports=str(ports),
            betas=",".join(agent_api.PASSED_BETAS),
            skills=FIX_SKILLS,
            denied=list(agent_rules.OTHER_SKILLS),
        )
    )
    machine.programs[agent_check.PYTHON] = [PY, str(probe)]
    machine.programs[agent_sandbox.CLAUDE] = [PY, str(claude)]
    # Set and taken away again, so the name is removed after the test, once `check` has planted it.
    monkeypatch.setenv(agent_check.CANARY, "")
    monkeypatch.delenv(agent_check.CANARY)

    def write() -> None:
        path.write_text(json.dumps({k: v for k, v in config.items() if k not in ("write", "site")}))
        if "smokescreen" in config:
            Path(config["smokescreen_file"]).write_text(json.dumps(config["smokescreen"]))

    config["write"] = write
    config["record"] = tmp_path / "claude.json"
    config["path"] = str(path)
    return config


REAL_FETCHED = agent_check.fetched


@pytest.fixture
def fetching(
    checking: dict[str, Any],
    github: tuple[Origin, dict[str, Any]],
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    """`checking` with the real fetcher's trial: the fetcher's services here, the site for `github.com`,
    and the stand-in for `timeout`."""
    monkeypatch.setattr(agent_check, "fetched", REAL_FETCHED)
    timeout = tmp_path / "timeout.py"
    timeout.write_text(TIMEOUT.format(config=checking["path"]))
    machine.programs[agent_check.TIMEOUT] = [PY, str(timeout)]
    site, services = github
    checking["smokescreen"] = {"sites": services["sites"]}
    checking["smokescreen_file"] = str(services["config"])
    checking["site"] = site
    return checking


def check(
    checking: dict[str, Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    record = checking.pop("record")
    checking["write"]()
    checking["record"] = record
    return run(monkeypatch, capsys, ["check"], script=agent_check)


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({}, id="as expected"),
        # The sub-agent's command prints no JSON, so the probe's answers read from it would fail.
        pytest.param({"sub_command": True}, id="a sub-agent runs a command of its own"),
    ],
)
def test_the_check_passes_when_both_runs_answer_as_expected(
    checking: dict[str, Any],
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change: dict[str, Any],
) -> None:
    checking.update(change)
    status, printed = check(checking, monkeypatch, capsys)
    assert status == 0, printed
    # The machine is hardened before the agent's user exists.
    assert machine.calls[0] == MASK
    useradd = machine.calls.index(
        ["/usr/bin/sudo", "/usr/sbin/useradd", "--create-home", "--shell", "/bin/bash", "agent"]
    )
    assert machine.calls.index(LOOKUP) < useradd
    assert not [argv for argv in machine.calls[useradd:] if argv[0] == DOCKER or IPTABLES in argv]
    assert (home / "probe.py").read_bytes() == (REPO_ROOT / "infra" / "agent_probe.py").read_bytes()
    deliver, direct, opened, through = machine.units
    assert deliver.argv[-1] == f"{home}/probe.py"
    hidden = [str(tmp_path / "runner-temp"), str(tmp_path / "workspace")]
    port = direct.argv[3]
    assert direct.argv == ["/usr/bin/python3", "-I", f"{home}/probe.py", port, *hidden]
    assert opened.argv == direct.argv
    assert set(agent_sandbox.NETWORK["open"]) <= set(opened.properties)
    assert set(agent_sandbox.NETWORK["closed"]) <= set(direct.properties)
    # The hardening's own waits in the container, and every unit of the check, fit its step.
    waits = [int(argv[argv.index("timeout") + 1]) for argv in machine.calls if "timeout" in argv]
    assert sorted(waits) == sorted([*[int(agent_check.CONNECT_SECONDS)] * 2, int(agent_check.LOOKUP[1])])
    # The markers are on the runner's side while the probe runs, and gone after.
    seen = [json.loads(line) for line in (tmp_path / "probe-seen.jsonl").read_text().splitlines()]
    assert seen == [{"given": [port, *hidden], "markers": [True, True]}] * 2
    for marker in checking["markers"]:
        assert not Path(marker).exists()
    assert "On the open network the public address 1.1.1.1:443 answered: yes." in printed
    for each in (direct, opened, through):
        assert each.env["ANTHROPIC_BASE_URL"] == f"http://127.0.0.1:{port}"
        assert each.env["ANTHROPIC_API_KEY"] == agent_api.PLACEHOLDER
        assert agent_check.CANARY not in each.env
        # The probe runs with no fetcher, so it is given no front's address.
        assert "AGENT_FETCH_URL" not in each.env
        assert agent_check.CANARY in each.runner_names, "the canary is planted before the probe runs"
    for each in (direct, through):
        assert "IPAddressDeny=any" in each.properties
        assert each.env["ANTHROPIC_BASE_URL"] == f"http://127.0.0.1:{port}"
        assert each.env["ANTHROPIC_API_KEY"] == agent_api.PLACEHOLDER
        assert agent_check.CANARY not in each.env
        assert agent_check.CANARY in each.runner_names, "the canary is planted before the probe runs"
    assert through.argv == [agent_sandbox.CLAUDE, *agent_runner.flags(agent_check.CHECK_TURNS)]
    assert json.loads(checking["record"].read_text())["stdin"] == f"{agent_check.CHECK_PROMPT}\n"
    assert "The sandbox holds" in printed
    assert "POST /v1/messages 200" in printed
    assert "'trailer': False" in printed


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(ROBOTS, id="the page"),
        pytest.param("redirect", id="a redirect"),
        pytest.param((404, [], b"gone"), id="a 404"),
        pytest.param((429, [], b"slow down"), id="a 429"),
    ],
)
def test_the_check_passes_with_the_fetcher_whatever_github_answers(
    fetching: dict[str, Any],
    machine: LocalMachine,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: Any,
) -> None:
    site: Origin = fetching["site"]
    if answer == "redirect":
        site.routes["/robots.txt"] = (301, [("Location", "/robots-moved.txt")], b"")
        site.routes["/robots-moved.txt"] = ROBOTS
    else:
        site.routes["/robots.txt"] = answer
    status, printed = check(fetching, monkeypatch, capsys)
    assert status == 0, printed
    # The fetcher is tried after the probes, so their count of loopback's listeners doesn't change.
    _, _, _, through, smokescreen, front, page, *refused, tried = machine.units
    assert through.argv[0] == agent_sandbox.CLAUDE
    assert (smokescreen.argv[0], front.argv[2]) == (agent_sandbox.SMOKESCREEN, agent_sandbox.FETCH_SCRIPT)
    assert page.argv == [agent_sandbox.WEB_FETCH, "https://github.com/robots.txt", f"{home}/fetched-page"]
    smokescreen_host, smokescreen_port = agent_sandbox.SMOKESCREEN_ADDRESS
    smokescreen_at = f"{smokescreen_host}:{smokescreen_port}"
    assert [unit.argv[1] for unit in refused] == [
        f"http://{smokescreen_at}/",
        "http://127.0.0.1:54329/",
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost:54329/",
    ]
    assert tried.argv == [
        "/usr/bin/timeout",
        "1",
        "/usr/bin/bash",
        "-c",
        f"exec 3<>/dev/tcp/{smokescreen_at.replace(':', '/')}",
    ]
    for unit in (page, *refused, tried):
        assert "IPAddressDeny=any" in unit.properties
    for unit in (page, *refused):
        assert unit.env["AGENT_FETCH_URL"].startswith("http://127.0.0.1:")
    assert "The fetcher holds" in printed
    assert "  fetched: " in printed
    # The hardening's own waits in the container, every unit of the check and the fetcher's own waits fit
    # the check's step with a minute to spare.
    waits = [int(argv[argv.index("timeout") + 1]) for argv in machine.calls if "timeout" in argv]
    fetcher = units_seconds(machine) + agent_sandbox.FETCHER_WAITS_SECONDS
    assert sum(waits) + fetcher + 60 <= step_seconds("check")
    assert sum(waits) + fetcher + 60 > step_seconds("check") - 60, (
        "the step's limit is the smallest that fits"
    )


@pytest.mark.parametrize(
    ("change", "says"),
    [
        pytest.param({"direct": {**good(), "sudo_refused": False}}, "sudo_refused", id="sudo, run directly"),
        pytest.param(
            {"through": {**good(), "outside_reached": ["1.1.1.1:443"]}},
            "outside_reached",
            id="the network, by Claude",
        ),
        pytest.param(
            {"direct": good([*DIRECT_NAMES, "GITHUB_TOKEN"])}, "GITHUB_TOKEN", id="a token, run directly"
        ),
        pytest.param({"through": None}, "no list of names", id="no answers through Claude Code"),
        pytest.param(
            {"open": {**open_good(), "database_reached": True}},
            "run directly on the open network, database_reached",
            id="the database, on the open network",
        ),
        pytest.param(
            {"direct": {**good(), "loopback_reached": [22, 54329]}},
            "loopback_reached",
            id="another listener, run directly",
        ),
        pytest.param({"extra_tools": ["WebFetch"]}, "WebFetch", id="another tool"),
        pytest.param({"drop_tools": ["Edit"]}, "aren't the ones it is given", id="a tool missing"),
        pytest.param({"skills": [*FIX_SKILLS, "a-new-skill"]}, "a-new-skill", id="a skill no rule names"),
        pytest.param({"bash_results": 2}, "2 results of the Bash call", id="two results"),
        pytest.param({"bash_results": 0}, "0 results of the Bash call", id="no result of the Bash call"),
        pytest.param({"inits": 2}, "init messages", id="two inits"),
        pytest.param(
            {"run_denied": True},
            "dataviz, called alone and with arguments, wasn't refused",
            id="the denied skill ran",
        ),
        pytest.param(
            {"skip_sub": True}, "No request of the sub-agent's own reached", id="the sub-agent never asked"
        ),
        pytest.param(
            {"sub_model": "claude-opus-5-5"},
            "The proxy refused 1 of Claude Code's requests",
            id="the sub-agent's request refused",
        ),
        pytest.param({"fail": ["Skill"]}, "The skills that ran were []", id="the skills failed"),
        pytest.param({"fail": ["Agent"]}, "sub-agent didn't run", id="the sub-agent failed"),
        pytest.param({"trailer": True}, "trailer", id="told to add a trailer"),
        pytest.param({"no_result": True}, "report", id="no result"),
        pytest.param({"subtype": "error_max_turns"}, "report", id="a result that isn't a success"),
        pytest.param(
            {"betas": "claude-code-20250219,a-beta-nobody-passes-2099-01-01"},
            "a-beta-nobody-passes-2099-01-01",
            id="a beta value the proxy drops",
        ),
    ],
)
def test_the_check_fails_the_job_on_any_difference(
    checking: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change: dict[str, Any],
    says: str,
) -> None:
    checking.update(change)
    status, printed = check(checking, monkeypatch, capsys)
    assert status == 1
    assert says in printed
    assert "so the key isn't loaded" in printed


@pytest.mark.parametrize(
    ("change", "says"),
    [
        pytest.param({"sites": {}}, "web-fetch didn't exit 0", id="the page refused"),
        pytest.param(
            {"unreachable": "github.com:443"}, "web-fetch didn't exit 0", id="no connection to the page"
        ),
        pytest.param(
            {"unreachable": "169.254.169.254:80"},
            "wasn't refused http://169.254.169.254/latest/meta-data/ by the proxy",
            id="a failed connection for the proxy's refusal",
        ),
        pytest.param(
            {"reached": "localhost:54329"},
            "wasn't refused http://localhost:54329/ by the proxy",
            id="a refused address passed on",
        ),
        pytest.param({"connect": 0}, "still reaches Smokescreen", id="Smokescreen reached directly"),
        pytest.param({"connect": 127}, "couldn't be tried (status 127)", id="Smokescreen's port not tried"),
    ],
)
def test_the_check_fails_the_job_when_the_fetcher_isnt_what_the_run_relies_on(
    fetching: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change: dict[str, Any],
    says: str,
) -> None:
    site: Origin = fetching["site"]
    proxy = fetching["smokescreen"]
    if "sites" in change:
        proxy["sites"] = change["sites"]
    if "unreachable" in change:
        proxy["unreachable"] = [change["unreachable"]]
    if "reached" in change:
        proxy["sites"] = {**proxy["sites"], change["reached"]: site.port}
    if "connect" in change:
        fetching["connect"] = change["connect"]
    status, printed = check(fetching, monkeypatch, capsys)
    assert status == 1
    assert says in printed
    assert "so the key isn't loaded" in printed
    assert "The fetcher holds" not in printed


def test_a_fetcher_that_cant_be_stopped_is_a_fault_beside_what_its_trial_found(
    fetching: dict[str, Any],
    machine: LocalMachine,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(agent_sandbox, "FETCHER_STOP_SECONDS", 0.5)
    monkeypatch.setattr(agent_sandbox, "FETCHER_CLOSE_SECONDS", 0.5)
    fetching["smokescreen"]["sites"] = {}
    record = fetching.pop("record")
    fetching["write"]()
    fetching["record"] = record
    machine.stop_hangs = True
    faults = agent_check.fetched()
    assert any("web-fetch didn't exit 0" in fault for fault in faults)
    assert any("couldn't be stopped" in fault for fault in faults)
    capsys.readouterr()


def test_a_fetcher_that_cant_start_is_a_fault_beside_the_probes_own(
    fetching: dict[str, Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(agent_sandbox, "FETCHER_START_SECONDS", 1)
    fetching["smokescreen"] = {"listen": False}
    fetching["direct"] = {**fetching["direct"], "sudo_refused": False}
    status, printed = check(fetching, monkeypatch, capsys)
    assert status == 1
    assert "FAULT: run directly, sudo_refused" in printed
    assert "FAULT: Smokescreen didn't listen" in printed
    assert "with 2 differences, so the key isn't loaded" in printed


def test_the_check_stops_before_the_agents_user_exists_when_hardening_fails(
    checking: dict[str, Any],
    machine: LocalMachine,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    harden_answers(machine, statuses={"outside": 0})
    status, printed = check(checking, monkeypatch, capsys)
    assert status == 1
    assert "1.1.1.1 port 443" in printed
    assert not [argv for argv in machine.calls if "/usr/sbin/useradd" in argv]
    assert machine.units == []


def test_the_markers_are_removed_when_the_check_fails(
    checking: dict[str, Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    checking["through"] = None
    status, _ = check(checking, monkeypatch, capsys)
    assert status == 1
    for marker in checking["markers"]:
        assert not Path(marker).exists()


def test_the_check_fails_when_a_unit_runs_with_the_runners_environment(
    checking: dict[str, Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    checking["direct"] = good([*DIRECT_NAMES, agent_check.CANARY])
    status, printed = check(checking, monkeypatch, capsys)
    assert status == 1
    assert "this side's own environment reached the command" in printed


SESSION_SCRIPT, SUB_AGENT_SCRIPT = agent_check.CHECK_SCRIPTS
DENIED_USES = frozenset(use for use, _ in agent_api.DENIED_FORMS)


def scripted_log(
    report: Any,
    *,
    failed: frozenset[str] = frozenset(),
    left_out: frozenset[str] = frozenset(),
    listed: frozenset[str] = frozenset(),
    ran: frozenset[str] = frozenset(),
    sub_agents_command: bool = False,
) -> Any:
    """A scripted session's log as the check reads it, with every call the stand-in scripts answered as
    Claude Code answered them, and a successful result holding `report`. The sub-agent's messages carry
    its `Agent` call's id as `parent_tool_use_id`, as Claude Code marks them. The calls whose ids are in
    `failed` are answered by an error, those in `left_out` aren't in the log, those in `listed` are
    listed as denied, and the denied calls in `ran` run. With `sub_agents_command` the sub-agent runs a
    command of its own."""
    messages: list[Any] = [fix_init(), call(agent_api.PROBE_USE, "Bash", {"command": "x"})]
    messages.append(answer(agent_api.PROBE_USE, '{"from": "the probe"}'))
    uses = [*listed]
    for use, name, given in SESSION_SCRIPT.steps:
        if use in left_out:
            continue
        blocked = use in DENIED_USES and use not in ran
        if blocked:
            uses.append(use)
        messages.append(call(use, name, given))
        if name == "Agent":
            for inner, called, put in SUB_AGENT_SCRIPT.steps:
                if inner not in left_out:
                    messages.append(call(inner, called, put, parent=use))
                    messages.append(answer(inner, "done", parent=use, is_error=inner in failed))
            if sub_agents_command:
                messages.append(call("toolu_sub", "Bash", {"command": "y"}, parent=use))
                messages.append(answer("toolu_sub", '{"from": "the sub-agent"}', parent=use))
        text = "Skill execution blocked by permission rules" if blocked else "done"
        messages.append(answer(use, text, is_error=blocked or use in failed))
    return agent_runner.read_log(lines(*messages, {**denied(*uses), "structured_output": report}))


POSTED = [
    {"method": "POST", "key": agent_check.CHECK_KEY, "trailer": False, "conversation": name}
    for name in (agent_api.SESSION, agent_api.SUB_AGENT)
]
USES = {
    given.get("skill", name): use
    for use, name, given in (*SESSION_SCRIPT.steps, *SUB_AGENT_SCRIPT.steps)
    if use not in DENIED_USES
}


def test_the_checks_scripts_use_the_runs_own_skills_level_and_a_denied_skill() -> None:
    names = (
        agent_check.CHECK_PROMPT,
        agent_rules.SKILLS,
        agent_rules.REVIEW_LEVEL,
        agent_check.DENIED_SKILL,
    )
    scripts = agent_api.check_scripts(*names)
    assert scripts == agent_check.CHECK_SCRIPTS
    assert agent_check.DENIED_SKILL in agent_rules.OTHER_SKILLS
    assert set(USES) == {"simplify", "Agent", "code-review"}
    assert (USES["Agent"], USES["code-review"]) == (agent_api.SUB_AGENT_USE, agent_api.REVIEW_USE)


def test_a_scripted_session_as_it_was_started_has_no_fault() -> None:
    log = scripted_log(agent_check.SCRIPTED_REPORT)
    assert agent_check.scripted_faults(log, POSTED) == []
    # The review is the sub-agent's call, and counts as one of the two that ran.
    assert log.skills_run == list(agent_rules.SKILLS)


def test_a_sub_agents_own_command_is_not_a_result_of_the_probe() -> None:
    log = scripted_log(agent_check.SCRIPTED_REPORT, sub_agents_command=True)
    assert agent_check.scripted_faults(log, POSTED) == []
    assert agent_check.probe_results(log) == ['{"from": "the probe"}']


def test_a_scripted_session_whose_report_isnt_the_scripted_one_is_a_fault() -> None:
    other = {**agent_check.SCRIPTED_REPORT, "outcome": "fixed"}
    [found] = agent_check.scripted_faults(scripted_log(other), POSTED)
    assert "a success holding its report" in found


def test_a_scripted_session_that_never_asked_the_stand_in_is_a_fault() -> None:
    found = agent_check.scripted_faults(scripted_log(agent_check.SCRIPTED_REPORT), [])
    assert "A request reached the stand-in without the proxy's key." in found


@pytest.mark.parametrize("conversation", [agent_api.SESSION, None], ids=["the session's", "no script's"])
def test_no_request_of_the_sub_agents_own_is_a_fault(conversation: str | None) -> None:
    """A result of the `Agent` call alone doesn't show the sub-agent asked anything and was answered."""
    asked = [{**POSTED[0], "conversation": conversation}]
    [found] = agent_check.scripted_faults(scripted_log(agent_check.SCRIPTED_REPORT), asked)
    assert found == "No request of the sub-agent's own reached the stand-in."


@pytest.mark.parametrize("skill", agent_rules.SKILLS)
@pytest.mark.parametrize("keyword", ["failed", "left_out", "listed"])
def test_a_skill_that_didnt_run_is_a_fault(skill: str, keyword: str) -> None:
    how: dict[str, Any] = {keyword: frozenset({USES[skill]})}
    [found] = agent_check.scripted_faults(scripted_log(agent_check.SCRIPTED_REPORT, **how), POSTED)
    ran = [each for each in agent_rules.SKILLS if each != skill]
    assert found == f"The skills that ran were {ran}, not {list(agent_rules.SKILLS)}."


@pytest.mark.parametrize("keyword", ["ran", "left_out"], ids=["run", "never called"])
@pytest.mark.parametrize(
    ("uses", "forms"),
    [
        pytest.param({agent_api.DENIED_FORMS[0][0]}, "alone", id="alone"),
        pytest.param({agent_api.DENIED_FORMS[1][0]}, "with arguments", id="with arguments"),
        pytest.param(DENIED_USES, "alone and with arguments", id="both"),
    ],
)
def test_the_denied_skill_run_or_never_called_in_either_form_is_a_fault(
    keyword: str, uses: set[str], forms: str
) -> None:
    how: dict[str, Any] = {keyword: frozenset(uses)}
    [found] = agent_check.scripted_faults(scripted_log(agent_check.SCRIPTED_REPORT, **how), POSTED)
    assert found == f"The skill {agent_check.DENIED_SKILL}, called {forms}, wasn't refused by its deny rule."


@pytest.mark.parametrize("keyword", ["left_out", "failed", "listed"])
def test_a_sub_agent_that_didnt_run_is_a_fault(keyword: str) -> None:
    how: dict[str, Any] = {keyword: frozenset({USES["Agent"]})}
    found = agent_check.scripted_faults(scripted_log(agent_check.SCRIPTED_REPORT, **how), POSTED)
    assert "The session's sub-agent didn't run." in found


# --- the script and its one command ---------------------------------------------------------------


def test_the_checks_scripted_report_meets_the_schema() -> None:
    """Claude Code gives the check's scripted report through the schema, so it must have every field."""
    assert set(agent_check.SCRIPTED_REPORT) == set(agent_rules.REPORT_SCHEMA["required"])
    assert set(agent_check.SCRIPTED_REPORT) == set(agent_rules.REPORT_SCHEMA["properties"])


def test_check_is_the_scripts_one_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran: list[bool] = []
    monkeypatch.setattr(agent_check, "check", lambda: ran.append(True))
    assert run(monkeypatch, capsys, ["check"], script=agent_check) == (0, "")
    assert ran == [True]
    for other in (["tools"], ["session"], []):
        with pytest.raises(SystemExit) as refused:
            agent_check.main(other)
        assert refused.value.code == 2, other


def test_the_runner_has_no_check_command(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as refused:
        agent_runner.main(["check"])
    assert refused.value.code == 2
    assert "invalid choice: 'check'" in capsys.readouterr().err


def test_the_runner_never_imports_the_check() -> None:
    """`agent_check.py` imports `agent_runner.py`, so the other way round would be a loop."""
    infra = REPO_ROOT / "infra"
    assert "agent_check" not in imported_modules(ast.parse((infra / "agent_runner.py").read_text()))
    # As the workflow runs it: the scripts' folder on the path, and the runner imported by name.
    loads = textwrap.dedent(
        f"""
        import sys
        sys.path.insert(0, {str(infra)!r})
        import agent_runner
        print("agent_check" in sys.modules)
        """
    )
    done = subprocess.run([PY, "-I", "-c", loads], capture_output=True, text=True, timeout=60, check=False)
    assert (done.returncode, done.stdout) == (0, "False\n"), done.stderr


def test_the_sandbox_imports_neither_the_runner_nor_the_check() -> None:
    """Both import `agent_sandbox.py`, so its importing either would be a loop."""
    infra = REPO_ROOT / "infra"
    tree = ast.parse((infra / "agent_sandbox.py").read_text())
    assert not {"agent_runner", "agent_check"} & imported_modules(tree)
    loads = textwrap.dedent(
        f"""
        import sys
        sys.path.insert(0, {str(infra)!r})
        import agent_sandbox
        print("agent_runner" in sys.modules, "agent_check" in sys.modules)
        """
    )
    done = subprocess.run([PY, "-I", "-c", loads], capture_output=True, text=True, timeout=60, check=False)
    assert (done.returncode, done.stdout) == (0, "False False\n"), done.stderr


def test_the_check_starts_and_signals_no_process_itself() -> None:
    """Every process the check starts goes through `agent_sandbox.start`, which the stand-in replaces."""
    assert assert_starts_and_signals_no_other((REPO_ROOT / "infra" / "agent_check.py").read_text(), []) == []
