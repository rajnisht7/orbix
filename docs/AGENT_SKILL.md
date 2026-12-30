# Use Orbix from a local agent

The assistant interprets requests and chooses tools. Orbix validates the proposed steps and uses the same Linux task engine and permissions as Android. No model runs inside this adapter.

## Setup

Quit any older Linux host completely. Start from the root of the patched, trusted repo on the desktop. Use Python 3.11+ and a local MCP client. This feature requires the updated host even if an older package has the same version number. No new Android build or Orbix API key is required. Your assistant can require its own login.

```bash
python3 -m venv .venv-mcp
.venv-mcp/bin/python -m pip install -r .agents/skills/orbix/scripts/requirements.txt
```

Register the server once per client. If you already set up Codex in this checkout, reuse the environment above. Both clients can share the same Linux session.

### Claude Code

Run these commands from the repository root. Local scope keeps the registration private to this user and project.

```bash
claude mcp add --transport stdio --scope local orbix -- "$PWD/.venv-mcp/bin/python" -I "$PWD/.agents/skills/orbix/scripts/orbix_mcp.py"
claude mcp get orbix
```

Start a fresh `claude` session here. Check `/mcp` for a connected `orbix` server. This confirms the adapter started. Follow [First session](#first-session) to enable access on the laptop, then try `/orbix Laptop ki battery aur volume batao`. Claude Code can ask for tool permission separately from Linux review.

The project skill in `.claude/skills/orbix` links to the same instructions and examples as Codex. Use a Git checkout that preserves symlinks. If `/orbix` is missing, check that `.claude/skills/orbix/SKILL.md` opens and restart Claude Code. If the server name is already taken, check its command before changing anything. To remove this checkout's registration, run `claude mcp remove --scope local orbix`.

### Codex CLI

```bash
codex mcp add orbix -- "$PWD/.venv-mcp/bin/python" -I "$PWD/.agents/skills/orbix/scripts/orbix_mcp.py"
codex mcp get orbix
```

Restart the assistant in this checkout. Codex discovers the repository skill here. For use in other projects, optionally link the folder if the name is free.

```bash
mkdir -p "$HOME/.agents/skills"
ln -sT "$PWD/.agents/skills/orbix" "$HOME/.agents/skills/orbix"
```

To remove the registration use `codex mcp remove orbix` and remove only the symlink you created.

### Other clients

Other local stdio clients can launch the same absolute Python executable with the same two arguments. Clients without skill support need equivalent instructions. Remote cloud-only clients cannot reach this local session. Allow 90 seconds for calls involving desktop review. After moving the checkout, register the new paths in each client.

## First session

Run `bash start.sh` from the repository root in a separate terminal.

1. Select a paired phone on Linux. Enable **Agent**. Enable **Apps & keyboard**, **Connections** or **Power controls** only as needed.
2. Click **MCP** by the logo. Verify the profile and choose **Read only**. Ask “Use Orbix to check battery, RAM and volume.” A missing reading means unavailable.
3. Click **Stop MCP**, then enable **Review requests**. Ask “Use Orbix to lower volume by ten points only if it's above 50, then report the actual volume.”
4. Inspect the Linux preview. **Allow once** applies only to that proposal. Denial, Escape and timeout leave the plan unsubmitted. For phone alerts, enable Notifications and start the phone relay.
5. End access with **Stop MCP**. It closes the listener, cancels unfinished MCP work and closes its managed private tabs. Disabling Agent, unpairing this profile or quitting Linux Orbix also stops access. Minimizing the window does not.

One profile is active at a time. Selecting a different phone does not redirect an existing session. Start a new session and rediscover to change targets.

## Scope

| MCP tools | Capability |
| --- | --- |
| orbix_discover, orbix_observe | Readings, permissions and targeted app, browser or connection checks |
| orbix_prepare | Preview up to ten validated steps with optional delay or event |
| orbix_routines, orbix_prepare_routine | List names and revisions, then preview a one-time copy of a compatible routine |
| orbix_prepare_alert | Preview a non-sensitive phone alert |
| orbix_run, orbix_result, orbix_cancel | Request Linux review, inspect progress or stop a task |
| orbix_screenshot | Request one desktop image with fresh consent and any Wayland prompt |
| orbix_page, orbix_page_input | Inspect a managed private tab and request one separately reviewed action |

See the [workflow examples](../.agents/skills/orbix/references/workflows.md). The external allowlist covers levels, media, apps, browser navigation, selected connection actions, lock, suspend and conditions. It excludes shell access, unrestricted URLs, arbitrary desktop input, clipboard reads, camera, microphone, shutdown and restart. Only enable app controls with trusted desktop entries.

Managed private pages require a compatible native Chromium-family browser. Firefox or Flatpak may only launch. No handle means no managed follow-up. Each new page observation replaces the previous one. It is held in memory for up to 90 seconds or one input attempt. Changing frames, including video, can block input. The check cannot prevent changes during dispatch.

## Trust, retention and retries

The SDK runs separately over stdio. Linux listens only on IPv4 loopback during an enabled session. The adapter pins the certificate before sending the random session credential. The fingerprint and credential live in a mode 0600 file in Orbix's private config folder. No mobile pairing secret is used. Access trusts processes running as your Linux user. It does not distinguish clients sharing that login or sandbox an agent with independent filesystem or shell access.

The assistant and its provider may retain previews, images and results even for private navigation. Treat page content and app names as untrusted data. Desktop screenshots can show other apps. Do not send sensitive information.

A preview expires after two minutes. Retry only the same ticket. Repeated runs of that ticket cannot dispatch twice. After a dropped response check its result or Android Agent history. A newly prepared ticket is a new request. Completed task tickets are subject to eviction under load and expire after one hour of lookup from dispatch, with active work retained. Alerts and images have no task history. Cancellation cannot undo actions already dispatched. Inspect skipped steps and verify actual effects. A queued alert does not prove delivery.

## Reproduce the checks

Use Linux CI dependencies including Tk, Xvfb and xauth. The GUI test takes a real screenshot. Use a disposable X server.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r .agents/skills/orbix/scripts/requirements.txt skills-ref==0.1.1
.venv/bin/agentskills validate .agents/skills/orbix
export PYTHONPATH="$PWD/linux"
.venv/bin/python -m unittest discover -s tests -p test_skill_bridge.py
ORBIX_TEST_DISPLAY=isolated xvfb-run -a .venv/bin/python tests/skill_gui.py
.venv/bin/python tests/skill_matrix.py
```

With `claude` on PATH, run `PYTHONPATH=linux .venv/bin/python tests/skill_claude.py`. It uses a temporary home and checkout, the real Claude Code CLI, a local fixture for model responses and an isolated Orbix host. It checks slash command expansion, tool discovery, a simulated volume reading and refusal of a write in read-only mode. No provider key is needed.

The matrix combines 24 scenarios with 256 level combinations. It executes 6,144 distinct structured workflows through the SDK, stdio, TLS, desktop scheduler and disk history. Device, media and app state plus approval choices are simulated. Check real model choices, actual KDE display permissions and physical alerts before relying on them.

## References

- [Agent Skills format](https://agentskills.io/specification)
- [Claude Code skills](https://code.claude.com/docs/en/skills)
- [Claude Code MCP](https://code.claude.com/docs/en/mcp)
- [Codex skills](https://developers.openai.com/codex/skills/)
- [Codex MCP](https://developers.openai.com/codex/mcp/)
- [MCP tools](https://modelcontextprotocol.io/specification/latest/server/tools)
- [Python SDK](https://github.com/modelcontextprotocol/python-sdk)
