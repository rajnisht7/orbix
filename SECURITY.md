# Security and privacy

Use Orbix on a trusted private network. Do not expose the listening port to the internet. Run the Linux host as a regular desktop user. Access to /dev/uinput lets programs running as that user inject input into the desktop. Grant it only where appropriate.

Pairing uses a short-lived invitation and a pinned TLS certificate. Keep the QR code private. Check the requesting device before approving. Use **Unpair** on Linux to revoke a phone. Forgetting a laptop on the phone removes its local credential and chats. Revoke the phone on Linux to end access.

The Linux host stores its TLS identity, device records and task history under ~/.config/orbix or the existing ~/.config/deskpilot directory. Treat these folders as sensitive. Avoid typing private data into task descriptions. Clipboard synchronization is optional. Disable it before copying sensitive information.

Android stores regular conversations in app-private preferences, separated by laptop certificate and provider. A managed private chat retains the browser and destination category without saving private search text. The Linux host starts a dedicated Chromium-family process with a temporary profile and an inherited control pipe. It does not expose a debugging port or attach to the regular browser profile. Only validated destinations are sent to the recorded private target. A crash may leave temporary profile files behind.

Android remembers the selected provider and model. Saving a provider key is optional. Orbix stores the encrypted key in app-private preferences with an Android Keystore key. Anyone with access to the unlocked app can use that account. Choose Offline or forget the laptop to clear the saved credential.

Cloud chat shares messages, up to six recent exchanges, the enabled tool catalog and permission flags with your chosen provider. The model can request selected readings and status flags for named targets. Full app and tab lists stay local. Treat model output as fallible. Turn off **Run routine actions directly** to require review for every task. Linux checks permissions independently. Speech recognition may use a network service. Use typed offline commands to avoid these services. Rotate credentials exposed in chat, logs or Git history.

With Agent and Apps & keyboard enabled, a model can propose shortcuts, mouse input and closing windows. Check the full preview and active window before confirming. Focus and pointer position can change after verification. A shortcut or click can change data. Visual execution from chat requires separate approval. Closing a managed private window closes the dedicated browser process for that phone and conversation, including any extra tabs there.

Approved follow-up stages can share summaries of completed actions and fresh readings with the provider. Starting a stream from chat still requires phone confirmation and the usual system permissions and Linux approvals. Clipboard sync requires Clipboard access.

## Saved approvals

Auto-approval is off by default. A Linux user can trust a paired phone for reconnect, laptop audio, phone microphone, phone webcam and screen sharing. The choices in approvals.json persist across restarts and apply in the background. A holder of that phone credential can start approved sessions without a new prompt. Mirror control is a separate choice. Reopen Orbix to see sessions and stop them. Unpair a lost phone on Linux.

## Discovery and screen sharing

When a saved connection fails, Android sends a random challenge authenticated with a key derived from the pairing token over UDP 47833. The signed reply includes the challenge, IPv4 address and port. The token stays off the broadcast network. Android still checks the pinned TLS certificate before sending credentials and saves the new address after authentication.

When you enable **Remember Wayland sharing permission**, Orbix requests a restore token from the desktop portal. It stores any returned token in the private Linux config directory for one phone and sharing mode. It never sends the token to the phone. Turning the option off stops that phone's active share and deletes the saved tokens. The desktop controls whether to accept a saved choice.

Second monitor uses the same pairing, active connection and Linux share approvals as Mirror. Saved mirror approval also covers creating a temporary display. The phone must request touch for each session, and Linux must allow input. Independent touch requests touchscreen access. Shared mouse mode requests pointer access and moves the desktop cursor. The Keys shortcut uses the separate Apps & keyboard permission and types into the focused window. Orbix checks the portal's virtual source type before opening PipeWire. The desktop may place sensitive windows on a new display automatically.

Second monitor sound uses the laptop audio permission and requires the same phone's active display session. KWin output names, process IDs, app identifiers, captions and media titles are compared locally on Linux. Routing metadata sent to Android contains status flags only. The mixed audio option can include sound from windows on the laptop. Applications can combine multiple audio sources into one process, including background tabs. This is a playback convenience, not an isolation boundary. Stop phone audio before playing sensitive content.

Live Window has a separate per-phone view-only approval, included in auto-approve streams. Saving it lets the phone request a picker without another Orbix prompt. It does not authorize input or save a desktop selection. A shared browser window includes changes of tab. Pin one browser tab to isolate its contents. The browser modes open a temporary loopback-only page. The page sends frames to Orbix over a single origin-checked WebSocket with a random session key. Keep that local URL private. Closing the viewer ends the listener. Capture isolation depends on the compositor or browser correctly identifying the source.

Mirror uses a separate pinned TLS connection and requires a connected paired phone and manual or saved desktop approval. Mirror input and window titles are disabled by default. Approving control lets the phone list titles from other desktops and displays too. Other Orbix controls keep their own permissions. Only pair phones you trust. Shared displays can include sensitive notifications, windows and dialogs. Stop sharing before opening private content. Ordinary Mirror sessions do not save or forward frames to the model.

**Computer mode** requires Linux Agent and Apps & keyboard access. Its separate per-phone approval can be saved for desktop and private page control. Mirror approval alone never authorizes Computer. Revoke it under Approvals to stop active Computer use. The phone sends the selected provider the current screenshot, optional visible control labels, user goal, the previous saved request in the current chat and previous actions from this run. Start a fresh chat to exclude the previous request. X11 captures the full desktop, including other displays. Close private windows and hide notifications first. The provider can retain requests under its own policies. Orbix keeps screenshots in memory. The local chat saves the regular request and a generic session note.

Android saves desktop and managed private page choices separately for each laptop, provider and vision model. Reset these in the chat sidebar. The model provider receives private page images, the goal and actions, including any text visible on the page. This channel has no desktop fallback and sends no previous saved request. Input targets the bound tab. Links and page actions can still make changes or open other tabs. Stop before handling sensitive content.

Treat visible instructions as untrusted. A model can mistake a harmful button for navigation. Automatic input is off by default. Enabling it allows immediate clicks, drags, scrolling, typing and shortcuts without individual review. Saving approval lets future sessions send screenshots and incur charges without another prompt. Screen change detection is approximate. Desktop input operates with the logged-in user's privileges and can affect other apps. Do not use sensitive accounts or leave the session unattended. Stopping prevents further steps. It cannot undo earlier input or recall a request already sent.

## Audio and video

Only start streams on a trusted network. Each stream requires a live paired connection, pinned TLS and manual or saved approval on Linux. Approved laptop audio can stay active over its own TLS connection after the phone leaves the app. The Linux Stop button and unpairing still end playback. The camera and microphone stop when the activity closes. Laptop audio includes all sound on the selected output, including calls and notifications. The phone uses the Android media route, which can change when headphones disconnect.

The Linux camera picker only lists writable virtual loopback outputs. **Create camera** runs a fixed setup command after local authorization. The phone cannot supply a device path or setup command.

Apps with local capture access can use the virtual microphone or camera. Orbix processes audio and frames in memory and does not send them to a planning provider. The virtual camera device can remain installed after the stream ends. Stop sharing before leaving a call.

## Reporting a problem

Use GitHub private vulnerability reporting under the repository's Security tab when enabled. Otherwise contact the repository owner privately. Include affected versions, platform, reproduction steps and impact. Never post real keys, QR codes, clipboard contents or pairing records.

## Routines and notifications

Saved routines contain the name, schedule, actions and targets in the Linux configuration directory. They can run with the phone disconnected. Disable Agent to block runs. Review desktop entry actions before confirming. The installed application defines what each action does.

Android only needs permission to post its own alerts. Orbix has no phone notification listener. Only replies and selected actions return to Linux. Laptop forwarding includes all eligible new Plasma alerts. Filters for secret messages and likely codes are incomplete. Treat both screens, notification history and any enabled screenshot sharing as potential disclosures. Stop sharing before sensitive work. The bridge uses the paired TLS channel and keeps message content in memory. It does not send a notification feed to the agent. Replies are manual and may reach a real conversation. The optional widget runs inside Plasma and uses the desktop user's session bus.

## Local MCP access

MCP is off at startup. The dedicated desktop endpoint binds to IPv4 loopback only while enabled. The stdio process checks the certificate fingerprint before sending the random session credential. The private session file is separate from phone credentials. A new session requires fresh discovery. Never share the session file or run adapters from untrusted checkouts.

Enabling access trusts processes running as the desktop user. It does not sandbox an assistant with shell or filesystem access. Routine names, desktop readings, target-specific observations and approved results may go to a remote model. Review the profile and every action. Image requests need separate approval. Screen content can contain hostile instructions or private information. Stop MCP to revoke the session. See [scope and retention](docs/AGENT_SKILL.md).
