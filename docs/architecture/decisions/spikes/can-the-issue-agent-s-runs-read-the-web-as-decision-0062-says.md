# Spike — Can the issue agent's runs read the web as Decision 0062 says

**Status:** Resolved (2026-12-20) — PARTIAL; the fix run's fetcher can be built as designed, and Claude Code's `WebFetch` guards the runner only behind a proxy.

<!--
At resolution, update Status to one of:
  Resolved (YYYY-MM-DD) — YES; <one-line outcome>
  Resolved (YYYY-MM-DD) — NO; <one-line outcome>
  Resolved (YYYY-MM-DD) — PARTIAL; <one-line outcome>
And fill in the Outcome section below. A resolved spike is never deleted
or archived; the decision that follows from it cites it.
-->

## Question

Can the fix run's agent fetch a public address through Smokescreen and a front of ours on the runner's side, and nothing else through them, and can the look run be given Claude Code's own web tools without a way to the runner's own addresses?

## Why this is in question

[Decision 0062](../0062-the-fix-run-reads-the-public-web-through-a-guarded-fetcher-on-the-runner-s-side.md) rests on things nobody has seen here:

- that Smokescreen's released binary runs on GitHub's runner, listening on the loopback address, and lets a client with no certificate reach any public host. Its README describes roles taken from a client's certificate and doesn't say what a client without one gets;
- that it refuses the runner's own services there, the key proxy and the database among them, and the cloud's metadata address, which its README doesn't name;
- that it can be held to the front alone, so a command of the agent's that asks it directly is refused;
- that a unit on the closed network reaches the front and gets a public page through both;
- that Claude Code's `WebFetch` refuses the runner's own addresses by itself, and that its `WebSearch` answers a session that holds a login token and no API key.

Claude Code's documents say where `WebFetch` makes its request and that it asks Anthropic about the host first. They don't say what it does with a loopback or a metadata address, or whether `WebSearch` works with a login token.

## Approach

Sub-questions, cheapest first. Q1 and Q3 run on the trial branch on GitHub's runner, with no secret, since Smokescreen's binary isn't on the laptop.

- **Q1.** Does Smokescreen run as the design needs, alone?
  - Step 1: install the released binary at its pinned version, checked against its SHA-256, and time it.
  - Step 2: start it on the loopback address with the least configuration that lets a client with no certificate reach any public host, and write that configuration down.
  - Step 3: through it, ask for a public page, the key proxy's port, the database's port, the runner's own address on its network, the metadata address, a loopback address written as one number and as IPv4 inside IPv6, and a public address that redirects to loopback. Read each answer and Smokescreen's log line for it.
  - Step 4: find the way to hold it to one client: a socket only the front can reach, or a secret the front sends. Ask it from a unit on the closed network and read the refusal.
- **Q2.** Does `WebFetch` refuse the runner's own addresses, and does `WebSearch` answer a login token? On a laptop, in an empty folder, with the pinned Claude Code, the look run's flags and the two tools allowed.
  - Step 1: ask a session to fetch a page served on the laptop's loopback address, and an address in the link-local range. Read from the log whether a request was made.
  - Step 2: ask a session for one search. Read from the log whether it was answered.
- **Q3.** Does the whole path work in the sandbox? Only if Q1 passed.
  - Step 1: start a first cut of the front before Smokescreen, and have the probe ask the front, from a closed unit, for the same addresses as Q1's third step.
  - Step 2: have a scripted session fetch the public page with the command the agent is given.

The lockdown check with the two tools allowed can't be tried off `main`, since the `agent` environment allows that branch alone. It is the first act of the plan's step for the look run, and that step's exit criterion.

## Decision matrix

| Outcome | Means | Action |
|---|---|---|
| Q1 fails at step 1 or 2 | Smokescreen can't be run on the runner as released | The front takes the backend's `safe_fetch` rules, held to a table of cases. Decision 0062 is rewritten before it is accepted |
| Q1 fails at step 3 | Smokescreen lets through an address the design must refuse | If a flag closes it, write the flag into the decision. If none does, as above |
| Q1 fails at step 4 | Smokescreen can't be held to the front | The agent could use it as a general proxy. Decision 0062's point 3 is rewritten, or the fallback above is taken |
| Q2's first step shows a request to a loopback or link-local address | `WebFetch` alone doesn't guard the runner | The look run gets `WebSearch` alone, or neither tool. Decision 0062's point 9 is rewritten before it is accepted |
| Q2's second step fails | `WebSearch` needs an API key | The look run gets `WebFetch` alone |
| Q3 fails | The closed network or the sandbox blocks the path | Find what blocks it. If it can't be opened for one port alone, Decision 0062 is rewritten |
| All pass | The design can be built | Decision 0062 is accepted, and the spike resolves YES |

## Findings

All on 2026-12-20, inside the time-box. Q1 and Q3 ran on GitHub's runner, on the branch `trial/web-fetch`, in runs 50663223113 and 50663648211. The job ran the fix job's steps as far as `check` and then `infra/trial_fetch.py`, which is on that branch, and named no secret. Q2 ran on a laptop with Claude Code 2.1.337, which the fix run pins, in sessions with the look run's flags and the two tools allowed.

### Q1 — Smokescreen alone: passed, with two ranges to deny

- **Step 1.** The release `v1.0.1` has a static binary for the runner. The archive is 5.6 MB, came in under a second, and matched the SHA-256 that GitHub's API gives for it. No Go toolchain is needed.
- **Step 2.** No configuration is needed. With no ACL file, Smokescreen lets a client with no certificate reach any public host, and its log gives the reason as no ACL being configured. With an ACL file it refuses such a client, since it takes a client's role from a certificate, and this version has no flag to waive that.
- **Step 3.** As it comes, it refused each of these before connecting, asked as a plain request and as a tunnel: `127.0.0.1`, the name `localhost`, loopback written as one number, in hex and as IPv4 inside IPv6, `::1`, a public name that resolves to loopback, the runner's own address, Docker's bridge, the port of the database, its own port, the metadata address `169.254.169.254`, the shared address space `100.64.0.0/10` and `0.0.0.0`. Nothing reached a listener put where the key proxy would be.
- **What it let through.** `198.18.0.0/15`, the range kept for benchmarking, which the sandbox's own list of private addresses names: Smokescreen tried to connect and timed out. Azure's wire server at `168.63.129.16`, which that list also names, is in public address space, and was not asked for without a guard.
- **With the sandbox's list.** Started with each entry of `PRIVATE_ADDRESSES` as a `--deny-range`, it refused both, and went on fetching a public page.
- **Step 4.** No secret and no socket is needed to hold it to the front. Smokescreen listened on `127.0.0.2`, and a unit on the closed network is allowed `127.0.0.1` and `::1` alone. From such a unit a connection to it timed out, and so did `curl` told to use it as a proxy.
- **A redirect.** No public redirector was to hand: the one tried answered 403. A redirector on loopback stood in, with one Smokescreen told to allow its address. Followed by `curl` and by the front, the redirect's target, a loopback address, was asked of Smokescreen again and refused. `--allow-address` alone did not let the redirector through: the rule against the machine's own addresses needed `--allow-self-connections` as well.

### Q2 — Claude Code's own tools: `WebFetch` failed alone and passed behind a proxy, `WebSearch` passed

- **Step 1.** `WebFetch` fetched a public page. Given `http://127.0.0.1` with a port, it opened a connection to that port: it had changed the address to `https`, and the listener, which spoke plain HTTP, saw a TLS greeting and no request. Given the link-local metadata address it tried port 443 there. It refused only `localhost`, as a name without a dot. So `WebFetch` alone doesn't keep a session from the runner's own addresses.
- **Step 1, again with a proxy.** With `HTTPS_PROXY` set to a small logging proxy written for the spike, every request of `WebFetch` went to the proxy as a tunnel, the loopback and link-local ones among them, and the proxy's refusal came back to the session as the tool's error. Claude Code's own requests to Anthropic went through it too. Not seen: this with Smokescreen as the proxy, or inside the action the look run uses.
- **Step 2.** `WebSearch` answered a session that held a login token and no API key, with titles and addresses.

### Q3 — the whole path in the sandbox: passed

- **Step 1.** A first cut of the front listened on `127.0.0.1` and sent each fetch through Smokescreen. From a unit on the closed network, as the agent, `curl` fetched a public page through it over `http` and over `https`. Asked for the stand-in for the key proxy, the database's port, the metadata address and Azure's wire server, the front passed back Smokescreen's refusal, and nothing reached the stand-in. A `file:` address was refused by the front.
- **Step 2.** The check's scripted session of Claude Code, with that `curl` as its Bash command, ended with status 0 and the page fetched. The key proxy refused none of its nine requests.

### Not tried

The lockdown check with the look run's tools allowed, which runs from `main` alone.

## Outcome

PARTIAL. The fix run's part of Decision 0062 can be built as written, with two things the spike added: Smokescreen is started with the sandbox's own list of private addresses to deny, and it listens on `127.0.0.2`, which holds it to the front.

The look run's part could not stand as written. By the matrix's row for Q2's first step, the decision's point 9 was rewritten: `WebFetch` is allowed there only with Smokescreen as the job's proxy.

A list of allowed hosts, which the decision named as the first thing to add if a run misuses the fetcher, can't be Smokescreen's without client certificates. It would be the front's.
