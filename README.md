<p align="center"><img src="packaging/orbix.svg" width="84" alt=""></p>
<h1 align="center">Orbix</h1>
<p align="center"><strong>Control your Linux desktop from an Android phone.</strong></p>
<p align="center">Android 8+ · Linux · Local network · Optional voice commands</p>

Use your phone as a touchpad, switch windows, share a screenshot or ask Orbix to press Down when a video ends. Pair once by scanning a QR code. The Linux app stays in charge of which controls each phone can use.

<p align="center">
  <img src="docs/screenshots/home.png" width="26%" alt="Android remote with brightness, volume and touchpad controls">
  <img src="docs/screenshots/linux.png" width="69%" alt="Linux dashboard with access switches for a paired phone">
</p>

<details>
<summary>Touchpad settings, keyboard and screen sharing permissions</summary>

<p align="center">
  <img src="docs/screenshots/settings.png" width="26%" alt="Android touchpad settings with inverted scrolling enabled">
  <img src="docs/screenshots/keyboard.png" width="26%" alt="Android keyboard with modifiers, arrows and function keys">
</p>
<p align="center">
  <img src="docs/screenshots/approvals.png" width="69%" alt="Linux approvals for screen sharing, Wayland and input">
</p>
</details>

*Captured with the Android app in Robolectric and the Linux dashboard on X11, using a test phone and sample readings. The development build includes changes since the last release.*

[Install](#install) · [Pair](#pair-your-phone) · [User guide](docs/GUIDE.md) · [Build and test](CONTRIBUTING.md) · [Publish a release](docs/RELEASING.md)

Save a [routine](docs/GUIDE.md#routines) for one tap or a daily schedule. The opt-in [notification bridge](docs/GUIDE.md#notification-bridge) sends new KDE Plasma alerts to the Android bell inbox. Supported replies and actions need the optional Plasma widget. Orbix does not read phone notifications.

## Use Orbix from a local agent

The [Orbix Agent Skill](.agents/skills/orbix/SKILL.md) and optional MCP server let [Claude Code](docs/AGENT_SKILL.md#claude-code) and [Codex CLI](docs/AGENT_SKILL.md#codex-cli) inspect laptop state, prepare workflows, run saved routines and queue Android alerts. Start in read-only mode. Linux asks before changes and screen sharing. See [setup, examples and limits](docs/AGENT_SKILL.md). This needs the updated Linux host from source.

## Install

Open **Releases** in this repository. Download the signed APK and one matching Linux package. The examples below use version 0.4.1. Run installation commands from your downloads directory.

| System | Install |
| --- | --- |
| Android 8 or newer | Open `Orbix-0.4.1.apk` and follow Android's installation prompt. |
| CachyOS / Arch | `sudo pacman -U ./orbix-0.4.1-1-any.pkg.tar.zst` |
| Ubuntu 24.04 / Debian 13 | `sudo apt install ./orbix_0.4.1-1_all.deb` |
| Other Linux desktops | Extract `orbix-0.4.1-linux.tar.gz`, enter the extracted folder and run `bash start.sh`. |

The Linux archive downloads Python dependencies at first launch. It needs Python 3.11+, Tk, venv, pip, a C compiler and development headers. Native packages use the distribution's Python dependencies. Use `sha256sum --ignore-missing -c SHA256SUMS` to check downloaded files against the release checksums.

## Pair your phone

1. Connect both devices to the same trusted network. Launch **Orbix** from the Linux app menu or run `orbix` as your normal user.
2. Select **Pair a phone**. On Android, tap **Scan QR** and scan the code within two minutes.
3. Verify the name and address on Linux before approving. Select the paired phone to enable the controls you need.
4. Choose **Background** when closing the Linux window to stay connected. Use **Run on startup** to start at login. Tap **↻** on Android to retry if reconnecting fails. Under [Approvals](docs/GUIDE.md#approvals), choose which requests to allow automatically for this phone.

If the pointer or keyboard does nothing, check [virtual input permissions](docs/GUIDE.md#touchpad-keyboard-and-system-media-key-permissions). Packages do not grant input access automatically. On a restricted LAN, allow TCP 47832 and optional UDP 47833 for automatic rediscovery from your phone only. Keep these ports off the public internet.

## Controls

| Area | What you can do |
| --- | --- |
| [Live Window](docs/GUIDE.md#live-window) | Watch one Linux window on your phone while working in another. Requires a compatible desktop portal. |
| [Agent Companion](docs/GUIDE.md#agent-companion) | Follow Codex and Claude Code sessions shared from Linux, reply to questions, review requests and send follow-ups. |
| [Second monitor](docs/GUIDE.md#second-monitor) | Extend a compatible Wayland desktop onto your phone. Drag windows across, zoom and use independent touch or a shared mouse. On Plasma 6, choose phone or laptop audio for second-screen apps. |
| [Mirror](docs/GUIDE.md#mirror) | View the laptop on your phone. Choose view-only or interactive sharing on Linux. |
| [Audio and video](docs/GUIDE.md#audio-and-video) | Listen to laptop audio on your phone or use the phone as a microphone and webcam. |
| Input | Point, click, scroll with two fingers, invert scrolling in Settings, go full screen or use a keyboard with arrow keys. |
| Desktop | Search installed apps, launch one, switch windows and select browser tabs on supported desktops. |
| Media | View the current title, adjust volume, mute, pause and seek on players that report a timeline. |
| [Continuity](docs/GUIDE.md#continuity) | Share links, save pages offline and continue a YouTube video on your phone. |
| Clipboard | Preview text and images from the other device or enable two-way sync while both apps are active. |
| System | Adjust panel brightness, check battery and resource usage, lock, suspend, restart or shut down. |
| Network | Switch saved Wi-Fi networks, toggle radios and connect paired Bluetooth devices. |

Some features depend on Linux desktop services. See [browser support](docs/GUIDE.md#browser-support), [media](docs/GUIDE.md#media), [clipboard limitations](docs/GUIDE.md#clipboard) and [connections](docs/GUIDE.md#connections).

## Agent

**Computer** lets a vision model use the visible Linux desktop for one request. Send a goal in chat. Orbix can start with a desktop action and request visual control for the remaining steps. You can also tap **Computer** directly. Choose a vision model and approve sharing on both devices. You can save each approval and enable automatic input on the phone. Read the [setup and privacy notes](docs/GUIDE.md#computer-mode) before enabling automatic input.

Use the chat menu to start, reopen or delete conversations. Type or dictate follow-ups at the bottom of the screen. Try “Is Firefox running?” or “Set volume to 35” followed by “Make it 42”.

Enable **Agent** on Linux. Choose a tool-capable model on Android for chat, or keep **Offline** for offline commands. Routine actions run directly by default. Turn off **Run routine actions directly** for a preview every time. Power, network changes and scheduled tasks always require confirmation. Use **History** to edit pending tasks and check results.

Try “Open a Brave incognito window”, then “Close it” in the same chat. A managed private window stays linked to that chat even when another app has focus. With **Apps & keyboard** enabled, chat can also propose window actions, keyboard shortcuts and relative mouse input. Review the target before confirming. See the [agent guide](docs/GUIDE.md#agent) for permissions and browser support.

- “Lock screen after 15 minutes.”
- “When the song ends press Down.”
- “Check if YouTube is open. If missing, open it.”
- “Check if YouTube is open in any browser, if yes close it, open it in incognito in Brave and search tmkoc.”
- “If volume is above 50%, decrease volume by 15 then check muted.”
- “Pause then seek to 1:23 then set playback speed to 1.75x then resume.”
- “Launch Firefox then require app Firefox open then focus Firefox.”

At review, the phone discovers the controls enabled for it. The planner can check named apps, tabs, browsers, connections and current readings before proposing actions. Combine up to ten steps offline with **then**, or use OpenAI, Claude, Groq or Gemini for natural language. Linux checks conditions as each step runs. See [dynamic plans](docs/GUIDE.md#dynamic-plans) for examples and provider data sharing. The Linux host enforces your permissions and waits for scheduled events even if the phone disconnects.

<br clear="right">

For track completion, play one track with a reported duration and position. Keep the intended window focused. See [event behavior](docs/GUIDE.md#wait-for-an-event) and [provider privacy](docs/GUIDE.md#conditional-plans).

## Build from source

On CachyOS or Arch, follow the [dependency instructions](docs/GUIDE.md#cachyos--arch), then run `bash start.sh`. To build a local Android APK with JDK 17 and Android SDK 35, set `ANDROID_HOME` and run `bash android/build.sh`.

Pull requests and branch pushes run the [CI workflow](.github/workflows/ci.yml). A matching version tag runs the [release workflow](.github/workflows/release.yml), signs Android and publishes the packages, source and checksums. **Configure signing before the first tag** using the [release guide](docs/RELEASING.md).

See [security and privacy](SECURITY.md) and [third-party notices](NOTICE.md).

## License

Orbix is licensed under the [GNU General Public License v3.0 or later](LICENSE).
