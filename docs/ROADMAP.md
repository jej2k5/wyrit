# Roadmap

Wyrit lets agents discover capabilities, compose them in JavaScript and run that code in a disposable sandbox while authority stays in the trusted host. Phases 0 to 7 built and verified that foundation (the MVP). Phases 8 to 16 answer the two questions the MVP left open: can Wyrit front real tools without anyone writing code, and does programmatic tool calling actually beat direct tool calls?

0. Evidence and security contract
1. Capability model and discovery
2. Disposable JavaScript runtime
3. Trusted invocation protocol
4. MCP adapter and authorization
5. Run and external-action lifecycle
6. Native sandbox enforcement
7. End-to-end Wyrit MVP
8. Host configuration
   Start Wyrit from a config file that declares downstream MCP servers, with secrets referenced by environment variable only.
9. Live downstream sessions
   Connect, discover, survive a server restart and reload config without restarting Wyrit.
10. Budgets for real work
   Configurable run limits and a local run ledger of every run.
11. Read and write policy
   Writes denied by default, allowed per server or capability.
12. Console, configuration
   A local console to manage servers, capabilities, policy and limits.
13. Console, monitoring and dashboard
   Health, a live run feed and per-capability and per-server views from the run ledger.
14. The measurement harness
   The same tasks run with direct tool calls and through Wyrit, measuring tokens, turns, time and correctness.
15. Lean discovery and clear outcomes
   List capabilities in the execute description so small tasks skip the search turn; give scripts error codes they can branch on.
16. Reviewed recipes
   Parameterized scripts an operator approves once and agents run by name; stale or edited recipes stop running until re-approved.
17. Measure again
   Rerun the benchmark with a larger fan-out and a third approach, Wyrit with recipes.
18. Embeddable host
   A Python API so a host application brings its own capabilities, dispatch and per-run identity (principal, tenant), and Wyrit supplies the sandbox, budgets, outcome codes, recipes and ledger records. The MCP server becomes one client of it.
19. Linux verification
   Verify the Bubblewrap sandbox on a real Linux host and inside a Docker container, or document exactly what fails and keep Linux refused.
20. Works with MCPxy (optional pairing)
   Verify Wyrit in front of MCPxy and document both the standalone and paired setups.
21. Console shell and Overview
   A management console with an Overview that says what needs you, and one page per job.
22. Credential stores, desktop
   One credential store interface, chosen per platform: the macOS Keychain, libsecret on Linux, Windows Credential Manager.
23. Credential stores, containers and servers
   Mounted secret files, systemd credentials and environment variables for hosts without a desktop keychain.
24. Cloud secret managers
   AWS Secrets Manager, Google Secret Manager and Azure Key Vault, using the host's own cloud identity.
25. Vault and 1Password
   HashiCorp Vault and the 1Password CLI for teams that already keep secrets there.
26. Credentials page
   See every store and credential, add and rotate in desktop stores, test anything, and move a server off an environment variable.
27. Recipes page
   Review a proposed recipe with its full script, approve or reject it, and see how approved recipes perform.
28. MCPxy page and live check
   Pair with MCPxy from the console and prove reads, denied writes and credential isolation with a saved report.
29. Runs page and finish
   Filterable runs, an accessibility and dark-theme pass across every page, and updated docs.
30. The wyrit command
   One `wyrit` command: setup, console, mcp, status, update, doctor, credentials and uninstall, with the config kept outside the install.
31. One command to install
   `npx github:jej2k5/wyrit` installs Wyrit from GitHub through uv, writes the config, offers to add it to the MCP clients it finds, and opens the console.
32. Setup works after a real install
   `wyrit setup` stops mistaking a real `uv tool install` for a cache, so the one-liner finishes.
33. Recipes become Worklets
   The same reviewed scripts under a new name, everywhere a person or an agent sees it; old configs and stored worklets keep working.
34. Record a series of actions as a worklet
   Record several runs, get a drafted script, and let an agent turn it into a worklet with two shipped skills; the operator still approves.
35. Recordings that never lose work
   A busy store or a recording that closed itself never loses work silently; agents can read a recording back.
36. Documentation and demos
   `wyrit demo` shows the real console on fictional data, and the docs take a new person from install to a first approved worklet.
37. A demo worth filming
   The demo runs where the recorder films it, every tour step works, and recordings and drafts read like a product, not raw data.
38. Codex as an MCP client
   `wyrit setup`, status, doctor, update and uninstall handle Codex like Claude Code: registration through `codex mcp` and the worklet skills in Codex's skills folder.
39. Codex edge cases
   Uninstall never gets stuck on a missing client program, and setup and status agree about Codex's skills.
40. Linux, verified in Docker
   The container image runs every test, a narrow seccomp profile replaces "unconfined", and the docs say exactly what is verified on Linux and what is not.
41. The narrow seccomp profile that works
   The shipped profile adds the four calls bubblewrap also needs (mount, umount2, pivot_root, sethostname), so the narrow verification passes unchanged.
42. Works on Python 3.11
   The skills path works on Python 3.11, a test guards against newer-Python features, and `wyrit update` keeps the interpreter it is on.
43. Use the tools the app already has
   Wyrit uses the MCP servers of the app it runs in (Claude Code, Codex, Claude Desktop, Cursor), read from the app's own settings each start; nothing copied, moved or changed in the app. A `use-wyrit` skill tells the agent when to go through Wyrit.
44. Match secret names by whole word
   Settings named like PYTHONPATH or AUTHOR stop counting as secrets; GITHUB_PAT, API_KEY and the like still do.
45. App servers in the counts, with reasons and read-only tools
   Counters and status include servers from the app, a stuck or down server says why, and an app server's tools can be marked read-only in Wyrit.
46. Don't show health from a host that has stopped
   When the app session ends or its Wyrit stops, its servers show as not running, never as connected.
47. Cleanup before more people install it
   Old host reports are deleted, uninstall finishes and asks before purging, one huge server line can't exhaust memory, and tests no longer depend on the machine.
48. Control room, part 1: the frame, Overview and Servers
   A status line on every page, tabs, new tokens, a refresh that keeps your place, Servers with write state on every card, and a demo with fictional data only.
49. Control room, part 2: changing writes deliberately
   Turning writes on takes a confirm that names the tools, every save has Undo, and Remove explains what breaks.
50. Control room, part 3: plain words and the remaining pages
   Credentials, Worklets, Runs and MCPxy pairing on the new frame, with one label table and no jargon.
51. Control room, part 4: phones, docs, demo and release notes
   Phone layout, the accessibility pass, updated docs and demo tours, and a CHANGELOG.
52. How-to guides
   One short guide per job: install and connect, app servers, credentials, allowing writes, big jobs, worklets, reading runs, MCPxy, updating and troubleshooting.

Wyrit stands alone; MCPxy is an optional pairing with no coupling in code. Phases 12 and 13 come before the measurement so the benchmark runs can be watched in the console. The phase 14 benchmark (2026-11-23) showed Wyrit winning on heavy work (a 30-call fan-out at half the cost of direct tool calls, and 4.3x cheaper and 3.3x faster with a finished script) and losing on small tasks (34 to 65% dearer, about twice as slow). The operator chose to re-plan around that: phases 15 to 17 act on the finding and measure again; phases 18 to 20 run only if phase 17 holds up. Phase 18 makes Wyrit embeddable in products that own identity and audit (first intended user: the HONA data agent, which runs every tool on behalf of the signed-in user); that makes phase 19's container verification a gate rather than a nice-to-have.

The build stops for operator approval before phases 0, 6, 7, 13, 18, 20, 22, 23, 26, 31.
The mvp milestone is phase 7.
The real-work milestone is phase 11.
The console milestone is phase 13.
The measured milestone is phase 14.
The lean milestone is phase 15.
The recipes milestone is phase 16.
The proven milestone is phase 17.
The embeddable milestone is phase 18.
The complete milestone is phase 20.
The shell milestone is phase 21.
The credentials milestone is phase 26.
The managed milestone is phase 29.
The installable milestone is phase 31.
The worklets milestone is phase 33.
The recorded milestone is phase 34.
The documented milestone is phase 37.
The codex milestone is phase 39.
The linux-docker milestone is phase 41.
The py311 milestone is phase 42.
The app-tools milestone is phase 46.
The cleanup milestone is phase 47.
The control-room milestone is phase 51.
The how-tos milestone is phase 52.

Before phase 13, the operator: Run the console against a real MCP server; add it, expose tools, set a write policy; confirm the TOML matches; sign off the look and flow.
Before phase 18, the operator: Run bench calibrate and approve the projected usage; run the full benchmark (three approaches); go if Wyrit is within about 10% of direct on small tasks and recipes keep at least a 3x cost win on the fan-outs, otherwise stop and rethink.
Before phase 20, the operator: On a Linux host with bwrap, run scripts/verify-linux.sh and scripts/verify-linux-container.sh; native suite passes, or the gap is documented and Linux refuses.
After phase 20, the operator: Pair Wyrit with a running MCPxy; read GitHub issues through both; traffic log shows the calls, denials surface, no token in the guest. After a go, decide where production credentials live: a Wyrit secret store or MCPxy. Decided 2026-11-27: Wyrit resolves them from a credential store chosen per platform: desktop keychains, mounted files and systemd on servers, cloud secret managers, Vault and 1Password (phases 22 to 25). MCPxy stays optional.
Before phase 22, the operator: Open the new console against a real MCP server; check the Overview's numbers and Needs-you items against the Runs page; sign off the shell and the type.
Before phase 23, the operator: On a Mac, run scripts/verify_credentials.sh; it must round-trip a throwaway credential through the real Keychain and report pass (and through libsecret on a Linux desktop if one is available). Windows stays unverified on a real host.
Before phase 26, the operator: Run the manual check from the phase 24 and 25 handoffs for any cloud, Vault or 1Password store you will use; the rest stay offline-tested.
After phase 29, the operator: Store a real credential, pair with a running MCPxy and run the live check from the console; review and approve one recipe; sign off the console.
Decided 2026-11-29: install from the GitHub repository only, nothing published to npm or PyPI. One command, `npx github:jej2k5/wyrit`; npx is the front door and uv does the install. MCP clients run the installed `wyrit`, never npx.
Before phase 31, the operator: Install phase 30 from the local checkout with `uv tool install`; run `wyrit setup --print`, `wyrit doctor` and `wyrit status`; register one MCP client for real and confirm it starts Wyrit.
After phase 31, the operator: Push the phase branch and run `npx github:jej2k5/wyrit#<branch>` from a fresh terminal (or a temporary HOME); it must install, set up and open the console; then merge.
Found 2026-11-29: the after-phase-31 check failed. The one-liner installed Wyrit, then `wyrit setup` refused it as "running from a cache", because uv writes `CACHEDIR.TAG` into every tool environment. Phase 32 fixes that. Decided 2026-11-29: Recipes are renamed Worklets (phase 33); the history above keeps the old name.
Decided 2026-11-29: agents and the operator can record a series of runs and turn it into a worklet; Wyrit drafts without a model, the agent generalizes through two shipped skills, the operator approves (phase 34).
After phase 34, the operator: Push the phase branch and run `npx github:jej2k5/wyrit#<branch> --ref <branch> --print --no-open`; setup must finish and print each client's registration; open the console and check the Worklets page; record a two-run task with Claude Code, make the worklet and approve it; then merge and push main.
Done 2026-11-30: phase 34 merged and pushed after the one-liner passed from its branch (setup finished; the live recording check with Claude Code is still to do). Decided 2026-11-30: fix phase 34's two medium recording findings and phase 33's leftover `recipe` ledger field (phase 35), then documentation and a runnable, filmable demo (phase 36).
Found 2026-11-30: filming phase 36's demo failed (it needed a home folder), one tour step never showed its code, and the recording view was raw JSON. Phase 37 fixes that.
After phase 37, the operator: Run `wyrit demo` and look at every page; film the three scenarios with buildctl's recorder and add the GIFs to `docs/media/`; read the README, Quickstart and Console guide start to finish as a new user; then merge and push main.
Decided 2026-11-30: Codex joins Claude Code, Claude Desktop and Cursor as a client setup registers (phase 38). ChatGPT stays out: it only connects to remote HTTPS MCP servers, and Wyrit serves stdio only.
After phase 38, the operator: Push the phase branch and open a pull request. On this Mac, run `wyrit setup --print` from the branch and check the Codex line, then register for real and confirm Codex lists Wyrit's tools; merge the pull request.
Done 2026-11-30: phase 38 merged through pull request #3. Decided 2026-11-30: fix its two review findings marked fix (phase 39).
After phase 39, the operator: Push the phase branch and open a pull request; run `wyrit setup` for real, register Codex and confirm it lists Wyrit's tools; merge the pull request.
Found 2026-11-30: on Docker Desktop (kernel 6.12, arm64) the Linux sandbox and all six containment probes pass inside a container with `seccomp=unconfined` and `systempaths=unconfined`; Docker defaults refuse; the stock image is missing files later tests read. Phase 40 makes that repeatable with a narrow profile and documents it. A plain Linux host stays unverified.
After phase 40, the operator: Fetch Docker's default seccomp profile, build the narrow profile, and run the narrow verification on Docker Desktop; it must pass with no `unconfined` seccomp. Then push and open a pull request.
Found 2026-11-30: phase 40's narrow profile fails ("Failed to make / slave"). With mount, umount2, pivot_root and sethostname added to Docker 29.1.2's default, the full Linux verification passes in Docker (222 tests, all six probes) with no seccomp=unconfined. Phase 41 ships that profile.
After phase 41, the operator: Run `scripts/verify-linux-container.sh --narrow <Docker default profile>` unchanged; it must pass. Then push phases 40 and 41.
Found 2026-11-30: `wyrit setup` crashed installing skills because uv installed Wyrit on Python 3.11 and `joinpath` there takes one part. Worked around by reinstalling on 3.13. Phase 42 fixes it.
After phase 42, the operator: Build the container image with `PYTHON_VERSION=3.11` and run the suite in it; then push and open a pull request; then `wyrit update`.
Decided 2026-11-30: Wyrit stays one tool inside each app and uses that app's own servers, read in place; no copy, no move, no switching tools off in the app. The app still shows those tools directly too, which the operator accepts (small calls direct, big jobs through Wyrit). Recorded 2026-11-30: Claude Code sends clientInfo `claude-code`, Codex `codex-mcp-client`; setup writes `--tools-from <app>` so the app never has to be guessed (phase 43).
After phase 43, the operator: Rerun `wyrit setup`, restart the apps, run a two-tool job in Claude Code through Wyrit using a server Claude Code already has, and confirm it in the console's Runs page; then a 20-item job without naming Wyrit, to see whether the skill steers it.
Found 2026-11-30: phase 43's rule matched secret names inside longer words (PAT in PYTHONPATH, AUTH in AUTHOR), which would block filesystem servers. Phase 44 matches whole parts of the name. The phase 43 live check moves to after phase 44.
Found 2026-11-30: the console listed Claude Code's three servers but its counters showed 0; rea stayed connecting with no reason, buildctl-discover was down with no reason, and debate-relay's read tools were all denied as writes. Phase 45 fixes those.
Found 2026-11-30: after an app session ends, the console kept showing the stopped host's last health as connected. Phase 46 marks it not running. Then the operator's live check with Claude Code, and one pull request for phases 43 to 46.
Found 2026-12-01: tagging v0.2.0, two console tests failed on the operator's Mac because they read real app settings. Phase 47 isolates them and clears the open fix items from the phase 43 to 46 reviews.
Decided 2026-12-01: an Impeccable review of the console scored 21/40 on usability and 12/20 on the technical audit, with one blocker (writes turn on from one dropdown). The operator chose the control-room look from three Servers mockups. PRODUCT.md and DESIGN.md record the brief and are pinned; phases 48 to 51 build it with the Impeccable skill given to the implementer and the reviewer.
