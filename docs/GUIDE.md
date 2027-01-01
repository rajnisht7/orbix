# Orbix user guide

Control a Linux laptop from an Android 8+ phone on the same trusted Wi-Fi network. The Linux host runs in your desktop session.

## Touchpad settings

Tap the **Settings** gear beside the battery and CPU readings. **Invert two-finger scrolling** reverses scrolling immediately on the regular and full-screen touchpad. It starts off and stays on this phone until you change it. Pointer movement, clicks, Mirror and Second Monitor gestures stay the same.

## Background and startup

Close the Linux window and choose **Background** to hide it while keeping connections and scheduled tasks alive. Launch Orbix again to restore the dashboard. **Cancel** keeps the window open. **Quit** stops the host, including any screen share. Use **Quit** before updating.

**Run on startup** has three settings. **Off** disables automatic launch, **Background** starts hidden and **Launch app** opens the dashboard at graphical login. Orbix writes a per-user XDG autostart entry. Source installations need the original folder and Python environment. Turn startup off before removing or moving Orbix. An entry marked **External** is managed outside Orbix.

## Approvals

Select a paired phone on Linux and open **Approvals**. By default Orbix asks before each refresh request, laptop audio stream, webcam, microphone or screen share. Turn on individual switches or **Auto-approve reconnect and streams**. Turning the master switch off clears those choices. Computer access has its own switch. These settings survive restarts and work in the background. Unpairing clears them. New phones always need approval.

**Mirror and second monitor** starts view-only unless you also enable **Allow mirror and display input**. The second monitor also requires an explicit touch request on Android. With automatic mirror approval off, the Share prompt offers control for that session only. Device access switches such as Power and Clipboard remain separate. Android permissions, Linux camera setup and Wayland screen selection still apply.

On Wayland, enable **Remember Wayland sharing permission** under **Mirror and second monitor** to ask the desktop to reuse your choice. Approve the first system prompt and choose to remember it if offered. Support depends on the desktop. A portal can ask again after a display change, expiry or denial. View-only, pointer and independent touch sessions use separate permissions. Orbix forgets the saved choices when you change the input permission, disable remembering, turn off automatic sharing or unpair. This does not authorize Computer mode.

Approval windows close after your decision. Open the Linux dashboard to see sessions for all phones in the sidebar. **Stop** ends one session without changing its approval setting. Turning off an automatic stream permission ends that stream. Removing automatic mirror control ends the share so you can restart in view-only mode.

## Audio and video

Tap **A/V** beside the connection status on Android. Start each stream separately. If prompted, approve it on Linux within 45 seconds (100 seconds for camera setup). **Done** hides the panel. The number beside A/V includes pending requests. Reopen it to stop a stream or choose **Stop all**. Keep Orbix in the foreground for the phone microphone and webcam. Leaving the activity stops both. Laptop audio can continue while you use another app.

### Listen on your phone

Choose your normal output on the laptop. Connect headphones to the phone and select them as the Android media output. Start **Laptop audio**. After approval, press Home, switch apps or lock the phone. An Android media service keeps the stream open. Return to **A/V** or use **Stop** in the media notification or Linux window to end playback. Removing Orbix from Recents, unpairing, losing the stream or permanently losing audio focus also stops playback. A temporary interruption skips missed audio and resumes live. Update both apps for background listening.

The laptop continues playing through its current output. Restart the stream if you switch laptop outputs. Use headphones to avoid feedback when using the microphone at the same time. Bluetooth and Wi-Fi buffering can add delay.

### Phone microphone

Start **Phone microphone**, allow Android microphone access and choose **Orbix_Microphone** in the laptop's sound settings or meeting app. The microphone is temporary. Keep the normal speakers selected as the output. Orbix_Input is an internal audio device.

Both audio features use PulseAudio or PipeWire with pipewire-pulse. Check `pactl info` as your desktop user. On CachyOS or Arch install `libpulse`. On Debian or Ubuntu install `pulseaudio-utils`. The microphone needs support for module-null-sink and module-remap-source. Laptop audio uses 48 kHz stereo PCM (1.54 Mbit/s) and mic audio uses 48 kHz mono PCM (0.77 Mbit/s), before network overhead.

### Phone webcam

1. Choose the front or rear camera and start **Phone webcam**. Allow camera access on Android.
2. Automatic approval uses a writable Orbix loopback camera or the only writable loopback output. For setup or to choose between other outputs, turn off automatic webcam approval and retry. On Linux, choose a writable v4l2loopback output from the list. The camera can have any name. If the list is empty, stop other producers and click **Refresh**. **Create camera** asks for local authorization to create a virtual camera. It does not install packages.
3. Click **Allow**. Wait for **Live** before choosing the same device in your meeting app. Refresh the app's device list if needed. Start the microphone separately for sound.

**First-time setup** requires FFmpeg, v4l2loopback and kernel headers matching the running kernel. Choose **Setup help** on Linux to check the kernel version. On CachyOS or Arch with matching headers installed, run `sudo pacman -S --needed ffmpeg v4l2loopback-dkms v4l2loopback-utils polkit`. On Debian or Ubuntu, use `sudo apt install ffmpeg v4l2loopback-dkms v4l2loopback-utils pkexec`. Run Orbix as your desktop user.

If desktop authorization is unavailable, use `sudo modprobe v4l2loopback devices=1 card_label=Orbix exclusive_caps=1` for the first device this boot. If the module is already loaded, use `sudo v4l2loopback-ctl add -n Orbix -x 1` to add a device. Check `dkms status` if module loading fails. Then choose **Refresh** or start a new request if it expired.

The webcam outputs 640 x 480 at up to 30 FPS. Portrait images have side borders. Stop and restart to change lenses.

## Second monitor

Update both apps. Use a Wayland desktop with a ScreenCast portal that offers virtual displays, an embedded cursor and stream dimensions. See the [Mirror dependencies](#mirror) below. Touch also needs the RemoteDesktop portal. X11 and portals limited to existing windows or screens cannot create this display.

Independent touch needs a multi-region capable libei (tested with 1.3.901). Ubuntu 24.04 libei 1.2.1 supports only single-region input here. Use shared mouse mode if the compositor exposes multiple regions. Install libei (CachyOS or Arch: `sudo pacman -S --needed libei`, Debian: `sudo apt install libei1`) and a portal supporting ConnectToEIS. Orbix matches the virtual stream with its input region and accounts for the display offset and scale. If the region is missing or ambiguous, independent input stops. Reconnect after changing the screen layout. For display only, clear Request touch control.

1. Connect the phone and stop any active Mirror or Computer session. Open **A/V** and tap **Second monitor**.
2. Choose a profile. **Independent touch** is on by default with **Request touch control**. Leave it on to keep the mouse on its current display. Clear touch for a read-only display. Tap **Extend**.
3. Choose **Allow touch** or **View only** on Linux when prompted. For saved approvals, enable **Allow mirror and display input** for touch. Grant touchscreen access in independent mode or pointer access in shared mode. Select a virtual output if the system shows a picker. Orbix cancels if it cannot verify a single virtual display. It never substitutes an existing screen.
4. Open Linux Display Settings to check which side the phone is on. Arrange the displays side by side. Drag a window by its title bar across the matching edge with your laptop mouse. An empty desktop is normal before moving a window.
5. Tap or swipe with one finger in independent mode. Use two fingers for local zoom and pan. Orbix sends touch events only to the virtual display. Your desktop may hide the mouse until it moves, change keyboard focus or emulate clicks for legacy apps. A long press depends on the app. If touch is unavailable, reconnect with **Independent touch** unchecked to use the shared cursor. This mode moves the mouse, supports hold and slide for drag, long press for right-click and two fingers for scrolling. If you see **View only**, check the Linux display input permission and reconnect.
6. Tap **•••** for **Keys** (with control and Apps & keyboard enabled), rotation, **Fit** and **Close**. Controls overlay the display and fade after 5.5 seconds. Tap **Hide** to dismiss them sooner. Closing, leaving Orbix, disconnecting or pressing **Stop** on Linux ends the virtual session. Keys go to the focused Linux window. Focus the intended field first. Move important windows back first. Your desktop handles window placement after removal.

| Profile | Maximum stream size in landscape | Frame rate target | Best for |
| --- | --- | --- | --- |
| Smooth | 1280 × 800 | 60 fps | Everyday use |
| Sharp | 1920 × 1200 | 30 fps | Text and documents |
| Light | 960 × 600 | 60 fps | Slower networks and phones |

The compositor chooses the desktop size. Orbix fits the stream inside the selected limits without upscaling. Rotating the viewer changes the phone orientation only. The stream uses JPEG over the local TLS connection. Frame rate depends on the desktop refresh rate, motion, encoding, network and phone. If motion stutters, close the viewer and restart with Light.

### Second monitor audio

On Plasma 6, **Play second-screen audio on phone** starts enabled. Turn it off before extending to start on laptop speakers. Android uses its current media output, including connected headphones. Approve laptop audio on Linux if asked. The existing **Laptop audio** approval applies.

Tap the extended picture to reveal the speaker at the top right. Choose **Phone audio** or **Laptop speakers**. Tapping again resets the ten-second timer. With touch control enabled, a tap on the picture still clicks the remote window. Closing the display or disconnecting puts routed players back on their previous Linux outputs.

**Two videos at once on Plasma 6**

1. Leave the laptop video in your normal browser. Enable Apps and keyboard for the paired phone on Linux.
2. In the viewer, tap **••• > Phone browser**. Orbix opens a separate browser profile on Linux. It tries native Brave, Chromium, Chrome and Edge in that order. Drag the new window across if Plasma cannot position it.
3. Play the second video in that window. Select **Phone audio** from the speaker menu. Keep shared audio off. Choose **Laptop speakers** to return both streams to Linux.

The separate profile keeps cookies, history and logins on the laptop under the Orbix settings folder in `phone-browsers`. Close that window before ending the session if you do not want it to stay open on the laptop. The button does not move existing tabs or copy logins. Two tabs already mixed by a single browser need separate playback sessions.

Orbix uses KWin window ownership and PulseAudio playback streams. It follows a player when you move its window between screens. The default Linux output stays unchanged. For windows of the same browser, Orbix tries the playback stream title, then the active media title when there is one audible stream. Unambiguous matches follow the window. If the browser combines sound or hides the playing title, open the speaker menu and enable **Move shared audio together to phone**. This routes unresolved shared apps as a whole, including any laptop audio mixed into those streams. Turn it off to resume automatic routing. A combined audio stream cannot be separated by tab. A minimized window still belongs to its display. Unmatched streams, unsupported desktops and applications that bypass PulseAudio stay on Linux.

Use the [audio dependencies](#audio-and-video) above, with a recent pactl supporting JSON and a working KWin scripting interface. If you already started **A/V → Laptop audio**, that separate whole-output stream continues until you stop it or choose a speaker. Selecting phone audio replaces it with second-screen playback.

## Live Window

Update both apps. In **A/V → Live Window**, choose what should stay on the phone.

- **Pin one browser tab** keeps that tab visible when you switch tabs or apps. In the Linux browser picker, select the tab itself. Switching to another tab leaves the original one live. Navigating inside the pinned tab changes its content. If you close it, sharing ends.
- **Share an app window** shares everything in the selected window, including tab changes. Choose Smooth (1280 px, up to 60 fps), Sharp (1920 px, up to 30 fps) or Light (960 px, up to 60 fps). These are long-edge limits. Use Light on a busy network. **Window via browser picker** is another way to choose one app window.

Tap the picture to see the stream format. **VP8** means the phone is decoding video directly to a display surface. Smooth targets 3.5 Mbps and Light targets 1.7 Mbps. Actual bandwidth can spike, especially on key frames. **JPEG** means Orbix is sending independent images. Sharp always uses JPEG for fine text.

VP8 requires both updated apps, a phone VP8 decoder and the GStreamer VP8 and multipart plugins in the Good set. The browser modes use WebCodecs when available. Older peers and unsupported encoders can still use JPEG. For app windows, Sharp offers JPEG if video decoding fails. Switching to a window share also shares any tab changes. No terminal switches are required.

On Linux, select your phone and enable **Approvals → Live Window · View only** to skip Orbix's approval prompt. You can also tick **Always allow Live Window for this phone** when approving. Turn it off to stop an auto-approved share. The system or browser still asks you to choose the source each time.

**Smooth**, **Sharp** and **Light** capture one window through the desktop picker. They need the PipeWire and GStreamer packages under [Mirror](#mirror). Orbix requests a fixed PipeWire target and rejects monitors. Closing the window ends the share. Minimized windows may stop rendering. If your desktop shows a different app, stop sharing and try the browser picker.

For either browser option, Orbix opens a local page in your default Linux browser. Click **Choose source** within a minute. Select a tab in that browser or a window as requested. Keep the sharing page open. Choose **Stop sharing** there or close the viewer to finish. These modes need a browser with display capture, source identification and MediaStreamTrackProcessor support. Try a recent Chrome or Brave. The picker rejects a different source type and stops if the browser reports a different source ID. Both modes use the Smooth size limit. No extension is needed.

Switching a video to fullscreen can change the tab size. Android reuses the decoder for supported changes and starts a new decoder when necessary. The browser, video source and phone determine the actual frame rate.

Pinch to zoom, pan or rotate the viewer. Live Window is view-only and silent. Other Orbix controls retain their own permissions. Use Close on the phone or Stop on Linux. Only one Live Window, Mirror, second monitor or computer-control session can use the viewer at a time.

If the first video pipeline fails, Orbix tries a compatibility pipeline for the same window. If that reports a format mismatch, Orbix tries importing the buffers through EGL. All attempts use the same portal session. Denial or closing the share stops capture.

For the EGL path, install `gst-plugins-base-libs` on Arch or `gstreamer1.0-gl` on Debian and Ubuntu. Check `gst-inspect-1.0 glupload`, `gst-inspect-1.0 glcolorconvert` and `gst-inspect-1.0 gldownload`. Importing GPU buffers depends on the graphics driver and the formats supported by the compositor.

Orbix normalizes the window's pixel aspect ratio before scaling. No terminal setup is needed to start capture. If sharing fails, open **Live Window details** in the Linux sidebar. Review the latest error and use **Copy details** if needed. The report can include local paths. Clipboard sync may share copied text. Starting another approved Live Window session clears the previous report.

## Agent Companion

Companion starts new coding sessions on Linux. It cannot attach to existing terminals. The [local agent skill](AGENT_SKILL.md) is separate.

1. Install and sign into Codex CLI or Claude Code on Linux. Check that the desktop app can find `codex` or `claude` on its PATH.
2. Select a trusted paired phone, enable **Agent**, then open **Companion**. Choose **+ Codex** or **+ Claude Code**, select a trusted directory and confirm. Share up to four sessions across phones. **Refresh** updates their status.
3. On Android open **Agent → sidebar → Agent Companion**, or **Device → Agent Companion**. Select the session and send a prompt. The first prompt launches the CLI. Follow-ups use the same running process. The phone shows recent output, a Codex diff preview and token count or Claude's cost when available. Use **Sessions** to switch. Optional laptop notifications send status alerts while the bridge is connected.
4. Review the whole request before selecting **Allow once**. You can deny it or reply to supported questions. A pending question expires after three minutes and stops the session. CLI silence during a turn times out after 15 minutes. **Stop** ends the process. Revoke stopped or failed sessions and share again to restart.

**Trust boundary.** A shared phone can read output, direct code changes and approve commands with your account. The directory sets the starting location. CLI permissions, configured tools and hooks still apply. Codex requests workspace write with on-request approval. Extra file grants and unsupported permission expansions are declined. Claude uses default permissions. Some operations run without a prompt. Provider charges may apply and content may go to the provider. Never share sensitive projects with an untrusted phone.

Closing the panel or disconnecting the phone leaves the job running. Use **Revoke** on Linux to end access. Disabling Agent, unpairing or quitting the host also ends sessions. Stopping does not undo changes or external effects. Orbix keeps a limited preview in memory. CLI history and project files follow the CLI's own settings.

### Verification

To test fullscreen playback, install Electron 42, FFmpeg with libvpx and PyAV. Run `PYTHONPATH=linux xvfb-run -a -s "-screen 0 1920x1080x24" python3 tests/window_fullscreen.py`. Set `ELECTRON` to the binary path if needed. The test generates a silent local 1080p clip, presses F twice per cycle, checks fullscreen state, verifies the decoded picture changes and reports frame gaps. The default two cycles cover 2,100 frames. Use `ORBIX_CYCLES` and `ORBIX_PHASE_FRAMES` to extend the run.

For the Chromium capture test, use an isolated desktop with Electron on PATH and PyAV installed. Run `PYTHONPATH=linux xvfb-run -a python3 tests/window_tabs.py`. Set `ELECTRON` for another binary path or `ORBIX_TEST_1080=1` for 1920×1080 input. The test assigns a local page to the browser capture request, hides the sharing page and switches between two Chromium views. It checks decoded frames, animation and source closure. It does not exercise the Brave or KDE picker UI.

For the two-window focus test run `PYTHONPATH=linux xvfb-run -a python3 tests/window_focus.py`. With Playwright and its Chromium installed, `PYTHONPATH=linux python3 tests/window_picker.py` exercises the local page with a synthetic media track. The browser chooser and the actual compositor still need a desktop check.

Run `PYTHONPATH=linux python3 tests/window_bandwidth.py` to compare the codecs on the same source. The link replay is a simulation. For real VP8 decoding in the pipeline and picker tests, install PyAV in the test environment. Pass `--vp8 --bars` to `tests/window_pipeline.py` or set `ORBIX_TEST_VP8=1` for `tests/window_picker.py`. PyAV is only used for testing.

From the source root with Linux dependencies installed, run `PYTHONPATH=linux python3 tests/live_matrix.py` for paired TLS and scripted CLI peers. Run `PYTHONPATH=linux python3 tests/window_pipeline.py` with GStreamer for synthetic capture and pacing. Add `--bars` for moving bars. Use `--gl --bars` on a display with EGL to exercise both CPU failures and the OpenGL fallback. With the Android test dependencies installed, run `ORBIX_TEST_WINDOW_GL=1 bash tests/robolectric/run.sh` for the 2,052-frame TLS receiver test. These tests simulate the portal and use GStreamer GL textures. They cannot verify a physical GPU's DMA-BUF modifiers. Run `PYTHONPATH=linux python3 tests/companion_cli.py` with both CLIs installed for isolated two-turn tests with local provider responses. Android integration tests use `tests/robolectric/run.sh`.

## Mirror

1. On the connected phone, tap **Mirror** beside Touchpad. If prompted, approve the named phone on Linux within 45 seconds. On Wayland choose a display in the desktop picker.
2. **Landscape** rotates the viewer. Pinch or tap **+** to zoom, drag to pan, and use **Fit** to reset. These controls work in view-only mode.
3. To control the laptop, enable the checkbox before sharing. Tap to click, hold to right-click and swipe vertically at **Fit** to scroll. **Windows** lists open windows on Plasma 6 and X11, including minimized windows. Select one to restore and focus it, or use **Refresh**. Switching to another monitor does not change which monitor the Wayland picker shares.
4. Tap once to show the overlay without clicking the desktop. Tap again while visible to click in control mode. Controls fade after 5.5 seconds of inactivity. Apps and Keys use the Apps & keyboard permission.

In Mirror and Second Monitor, focus the Linux text field first, then tap **Keys** to open your phone keyboard. Back hides the keyboard. Input follows Linux keyboard focus even when the active window changes. Use a US English layout for punctuation. Each edit supports up to 120 ASCII characters, including Backspace, Tab and Enter. For shortcuts and function keys, use **Keyboard** on the home screen. Update both apps together.
5. Use **Close** on Android or **Stop** on Linux. Leaving the Android activity, losing the connection or unpairing also ends the share.

Update both apps for the low-latency viewer. Mirror streams JPEG frames up to 1280 x 800, targeting 30 FPS during motion. Unchanged frames are skipped. Actual response time depends on capture speed, Wi-Fi and phone decoding. Use **A/V** separately for sound. X11 shares the entire desktop and needs Pillow with XCB and libXtst for input. Install wmctrl and xprop for window switching. Wayland needs PipeWire, a working ScreenCast portal, display dimensions and GStreamer. Control also requires RemoteDesktop portal support.

On CachyOS or Arch with KDE, check `sudo pacman -S --needed xdg-desktop-portal xdg-desktop-portal-kde pipewire gstreamer gst-plugin-pipewire gst-plugins-base gst-plugins-good`. On Debian or Ubuntu use the portal backend matching your desktop and install `gstreamer1.0-tools gstreamer1.0-pipewire gstreamer1.0-plugins-base gstreamer1.0-plugins-good`.

## Updating

Close the previous Linux host before launching the new one. Existing Orbix and legacy DeskPilot identities are reused. Android updates require the same package ID and signing certificate. If switching from a debug build, uninstall it and pair again. Remove the old phone entry on Linux.

For the standalone Linux archive, extract it, open a terminal in the extracted directory and run `bash start.sh`. The first launch needs Python 3.11+, Tk, venv, pip, a C compiler and Python and Linux development headers. For an installed Linux package, use the desktop menu or run `orbix` instead of `bash start.sh` throughout this guide.

## Connections

Select your phone on Linux, enable **Connections**, then open **Network** on Android. The two pages show saved NetworkManager Wi-Fi profiles and previously paired devices on the default BlueZ adapter. A dot marks an active connection. Tap a different entry or the radio power button, review the change, then tap **Apply**. Save new Wi-Fi credentials and pair new Bluetooth devices on Linux first. For two similar names, compare the suffix against the profile UUID or Bluetooth address.

On CachyOS the tools come from NetworkManager, bluez-utils, glib2 and xdg-utils. Check that NetworkManager manages Wi-Fi, your Bluetooth service is running and the desktop account can change radio settings. Orbix uses nmcli and bluetoothctl. It uses gdbus to activate a saved network when available, with nmcli as the fallback. It never asks for your Wi-Fi password or runs as root.

**Before turning off Wi-Fi**, make sure the laptop has another route to your phone, or schedule a later Wi-Fi on command first. Turning off the only link prevents the phone from contacting the laptop until the link returns. You can always use the laptop controls. While switching networks, join the new network on your phone too. Orbix follows the laptop's default IPv4 address unless started with an explicit --ip. After a change, Android looks for the paired laptop automatically. Check the task history after reconnecting.

## Routines

Enable **Agent** and the permissions for each step on Linux. On Android open **Device → Routines** or use the Agent sidebar. Create a named routine, enter an offline command such as `volume 30 then open YouTube`, review the steps and save. To reuse a provider plan, turn off direct actions and choose **Save routine** on its confirmation dialog.

- Leave the time empty for manual use. Select the routine or type `run routine Focus` in a regular chat to review and run it.
- A delay like `lock after 15 minutes` starts when you run the routine. For an event, select a media or power condition and tap **Arm once**. The event can fire immediately if already true. A wait expires after 24 hours.
- A daily time like `08:30` uses the laptop clock. Keep Orbix running and permissions enabled. The phone can disconnect. The scheduler checks every ten seconds, claims the date before starting and skips missed minutes. Avoid editing a schedule during its due minute.
- Choose one event, delay or daily time. An active routine cannot run twice. Select **Edit** to replace the actions or schedule. Deleting a routine leaves existing tasks in **Agent → History**. Unpairing removes the phone's routines.

Each phone can save 32 routines of up to ten steps. Private windows and direct links cannot be saved. Daily runs exclude direct input, closing windows or tabs, desktop actions, shutdown and restart. Earlier steps remain applied if a later step fails. Review scheduled plans carefully, especially power and network changes.

## Notification bridge

1. Select your paired phone in Orbix on Linux. Open **Notifications** and enable sharing for this session. Desktop approval presets do not grant this access.
2. Tap the bell at the top left of Orbix on Android, then **Start**. Allow Orbix to post notifications if prompted. This does not grant access to other phone notifications.
3. While Orbix is visible, a red dot marks unread alerts. Tap the bell for the full inbox. It clears the dot and shows the newest alerts first, with the time each arrived on your phone. While Orbix is in the background, Android shows one generic alert. Tap it to open the same inbox.
4. Tap a message for details. **Back** returns to the list. The **×** at the top right closes the page without stopping alerts. New messages leave your reply draft in place while the selected alert is active. **Remove locally** removes only the phone copy. With the widget connected, eligible alerts also offer a reply field or supported action buttons. Confirm desktop actions before sending. Closed alerts remain readable with actions disabled.
5. Stop from the inbox, ongoing Android connection notification or Linux switch. Disconnecting clears the inbox. Background delivery needs the running Android service and a connected KDE Plasma desktop. After a force stop or reboot, start listening again. There is no offline backlog.

### Optional Plasma replies

Use a Plasma 6 desktop with the workspace D-Bus and notification manager QML modules. For installed Linux packages, run the following as your desktop user.

```sh
kpackagetool6 -t Plasma/Applet -i /usr/share/orbix/org.orbix.replies
```

If you installed an earlier widget, use `-u` instead of `-i` and reload the widget. For source builds substitute the absolute path to `packaging/org.orbix.replies`. The portable archive includes `org.orbix.replies` at its root. Add **Orbix Replies** to your desktop and click **Connect Orbix Replies** after enabling sharing. Wait for **Reply widget online** in the Linux inbox. Only new alerts with a live reply action offer **Reply**. Reconnect the widget after restarting Orbix.

The phone keeps the latest 40 entries in memory. Action availability depends on what the application and Plasma still expose. The bridge shows up to eight named actions, including the default action when available. Replies are limited to 500 characters. Desktop reply tokens expire after ten minutes. A handoff confirms a request to the app or Plasma. It cannot confirm delivery to a recipient. Check the conversation if an acknowledgement is missing.

## Agent controls and recovery

Ask for an action using the installed app's exact name. With Apps & keyboard enabled, the agent can inspect desktop entry action IDs via GIO. Only controls the app publishes this way are discoverable. Android checks the observed IDs and asks for review. Linux resolves the app again and checks the action before sending it.

A missing launch target can be resolved by exact desktop ID. A missing gio launcher can fall back to the GIO library. A missing xdg-open command can fall back to gio open for default searches and supported sites. Ambiguous targets, permission failures and uncertain launches stop execution. The chat shows current progress and recent results. History shows the final outcome. Computer sessions show the last three status messages.

## Agent

1. Enable **Agent** for your phone on Linux. Enable **Power controls** for lock, suspend, shutdown or restart, **Connections** for radios, and **Apps & keyboard** for apps, windows, browser tabs and searches.
2. On Android open **Agent**. Use **Offline** for offline commands or choose OpenAI, Claude, Groq or Gemini. Enter your provider key and a model with tool calling. Claude uses Messages. The other providers use Chat Completions. For Gemini, use a Google AI Studio key.
3. In chat, tap the **↑** button to ask a question or request an action. The selected provider receives your message directly. It can reply, ask for clarification, check the laptop or call a tool. A chat reply alone never creates a task. Look for the separate Linux result. Offline mode uses **Review task**.
4. Open **History** to see tasks and results. **Edit** replaces a pending request and restarts its delay after confirmation. **Delete** removes a pending task. Use **Stop remaining steps** to stop a running workflow between steps.

**Run routine actions directly** starts enabled. A model can make a mistake. Turn it off to review every task before sending it to Linux. The setting persists on your phone. Routine actions include media, volume, brightness, app launch, window and tab selection, named sites and status checks. Other operations including power, network changes, key presses, searches, private browsing, closing tabs, edits and schedules require confirmation. A task can contain up to ten steps. Changes already made stay applied.

For a decision that depends on a result, the provider can ask to continue after a successful immediate task. Keep chat open. Orbix requests fresh capabilities and shares a summary of the completed actions. Review each stage before it runs. A message can have up to three stages. Cancelling a preview leaves earlier results in place.

**Desktop input.** Enable **Apps & keyboard** for shortcuts, relative pointer movement, clicks, scrolling and closing windows. Try “Close the calculator window” or “Press Ctrl+Shift+T”. For a regular window close, Orbix checks for a single target and verifies focus before sending Alt+F4 once. Check the laptop if a save prompt appears. Pointer input acts at the desktop cursor. These shortcuts work without sharing screenshots. Confirm the target first.

**Phone controls.** Ask to open the keyboard, touchpad, apps, screen mirror, system monitor, media, connections, clipboard, continuity or task history. You can also request laptop audio, phone microphone or webcam changes. Approve the request on Android. Device permissions and Linux approvals still apply. To change clipboard sync, enable Clipboard on Linux first.

| Offline example | Effect |
| --- | --- |
| lock screen after 15 minutes | Ask Linux to lock the session |
| wifi on after 21 minutes | Schedule this first if the laptop will disconnect |
| turn off wifi after 20 minutes | Disable laptop Wi-Fi |
| wifi switch Home | Activate the saved profile named Home |
| bluetooth connect Headset | Connect a previously paired device |
| launch Firefox | Launch a unique installed app |
| focus Terminal | Focus a matching window |
| tab Inbox | Select a matching browser tab |
| youtube check | Look for YouTube in readable browser tab titles |
| youtube if open abc | Search YouTube for abc only if a YouTube title was found |
| youtube abc | Open a YouTube search |
| search lunar eclipse | Open a Google search |
| volume 35 | Set output volume to 35 percent |
| brightness 60 | Set panel brightness to 60 percent |
| status | Read CPU, RAM, disk and available battery data |
| now playing | Read the current media title when available |

### Wait for an event

Update Linux and Android together. Enable **Agent** and **Apps & keyboard** for the paired phone. Start one video or song and leave the intended window focused. Try **Media is playing press down arrow button as soon as media ends**. The offline planner also understands **When the song ends press Down**. Check that the preview says **When the current track ends** and confirm.

At review, Linux reports which operations this phone can use. A provider can combine actions with one event, such as “When the movie ends set volume to 30 and lock the screen” or “When the battery drops below 20 percent set brightness to 35”. Supported events include current track completion, playback active or paused, plugged in or unplugged, and battery above or below a percentage. State conditions already satisfied run immediately. Navigation keys include arrows, Page Up and Down, Home, End, Tab, Space, Esc and Enter. Check scheduled conditions and targets before confirming.

Linux waits up to 24 hours after accepting an event. The phone can disconnect. Keep the Linux process running. Use History to edit or delete a pending task. Delayed key presses require Plasma window detection or X11 with wmctrl and xprop. Orbix checks that the window active when the wait started is still active before sending a key. This does not identify a particular tab within the window.

End detection needs one active MPRIS player with duration and position. Orbix compares playback progress and track changes near the end. Pausing mid-track keeps the task pending. Early skips and player loss can fail the task. Skipping or stopping in the final fraction of a second can look like completion. A live stream or a player that stops reporting progress may never provide a reliable end signal.

### Voice commands and history

Tap the microphone in **Agent** and grant microphone access when asked. Speak in the phone speech service's configured language. Tap the listening button again to cancel. Orbix appends the transcript to your draft. Edit the text before tapping **Send** or **Review task**. Dictation never starts a task by itself. If recognition is unavailable, type instead.

Voice recognition uses the device speech service, with on-device recognition preferred on Android 12 and later when available. The system recognizer may use network processing. Orbix does not save microphone audio. In cloud chat, the provider receives the transcript when you send it.

**History** opens the task list. Tap a row for the action, timestamps and outcome. Choose **Command** to return to the draft. Pending private searches can be deleted. To change one, delete it and submit a fresh command.

### Browser-specific commands

Enable **Agent** and **Apps & keyboard** on Linux. Orbix supports Brave, Firefox, Chrome, Chromium and Edge installed on the executable path or via their supported Flatpak IDs. It passes the selected browser its private mode flag. If the requested browser cannot be found, the task fails without switching browsers. A launch acknowledgement cannot verify the page loaded or whether device policy permitted private mode.

| Request | Destination |
| --- | --- |
| bhai brave me youtube kholna | YouTube homepage in Brave |
| Brave mein YouTube pe TMKOC search karo | YouTube results for TMKOC in Brave |
| Brave me YouTube kholo phir usme funny videos search karo | Open YouTube and search in the same browser. The search may open another tab. |
| agar YouTube khula nahi hai to Brave me YouTube kholna | Open YouTube in Brave if missing from readable tabs |
| Brave me YouTube kholna aur volume 40 kar do | Request YouTube in Brave, then set volume to 40% |
| open funny episode in Brave incognito | Google results in a Brave private window |
| search funny episode on YouTube in Brave incognito | YouTube results in a Brave private window |
| open a new incognito window in Brave | Blank private window |
| open Gmail in Firefox private mode | Gmail in Firefox private browsing |
| open GitHub in Edge | GitHub in a regular Edge window |

A search opens results. To interact with the results, describe the next step in chat and approve visual control when offered. Choose Offline to keep the request local. Private searches are hidden from Orbix history, including the full task when one step uses private browsing. The laptop holds the target in memory until execution. The browser receives the URL as a process argument and the destination receives the search query. Do not include secrets in commands.

### Dynamic plans

Update both apps. Enable **Agent** and the permissions needed for the task on Linux. Each message asks Linux for the controls and conditions available to this phone. The catalog describes supported operations and arguments. Hardware, permissions or a player can change after review, so Linux validates the plan again before running it.

Use **Test** in provider settings to check a sample volume tool call. It makes one billable request and does not send a task to Linux.

The offline planner understands these examples. Use **then** to join up to ten steps. In an **if** step, separate the condition and action with a comma.

| Request | Result |
| --- | --- |
| Pause then seek to 1:23 then set playback speed to 1.75x then resume | Seek to 83 seconds, verify the new speed and resume. A failed step stops the sequence. |
| Focus or launch Visual Studio Code | Launch only if missing, wait for the window and verify focus. |
| Match brightness to battery | Read battery at execution and set brightness with a 1% floor. |
| Open https://example.org | Hand the exact link to the default browser. Avoid links with secrets in task history. |
| If volume is above 50%, decrease volume by 15 then check muted | Lower volume by 15 percentage points only when above 50. Always report mute status. |
| If app Firefox missing, launch Firefox then require app Firefox open then focus Firefox | Launch if needed and confirm a matching window exists before switching. |
| If tab YouTube missing, open YouTube | Check readable browser tabs first. |
| Check wifi on then check bluetooth on | Report both radio states without changing them. |
| If battery below 25, lower brightness by 15 | Read the battery when the step runs. |
| Seek to 50% then pause | Seek on one active player and verify the new position before pausing. |
| When the movie ends mute then lock screen | Wait for the current track, confirm mute and then request a lock. |

**Check** reports yes or no. **If** skips only its own action when false. **Require** stops the plan if the condition stays false. Orbix checks up to six times at half-second intervals. Browser tab checks run once because scanning can move focus. A missing reading or a failed verification stops the plan. Actions already sent remain in effect.

Use **wait 2 seconds** between steps for a pause of 1 to 300 seconds. **Wait until media paused** checks for about a minute. Use **require** for a single tab scan. Keep the original window active for a key action after a wait. Use **History** to stop remaining steps or see scheduled results.

Conditions include app and tab presence, Wi-Fi and Bluetooth power, mute status, media playing or paused, charging or unplugged, and percentages above or below a threshold for battery, volume, brightness, RAM or disk. Comparisons are strict. Use **mute** and **unmute** to request a specific state, or **toggle mute** to invert it. Explicit play, pause and percentage seek need a controllable MPRIS player. Seek accepts 0 through 99 percent.

Volume and brightness are read back after changes. Relative adjustments use the current level at execution. A slow response causes another read, never a replay of the write. A successful launch or key press confirms dispatch only. Use a requirement to check a result that Linux can observe. For running multi-step tasks, **History** shows progress and **Stop remaining steps**. It cannot undo work already sent to another application.

### Conditional plans

Try **Check if any browser have YouTube tab open if not then open it**. The offline planner recognizes this pattern locally. It checks non-private browser windows at execution time and leaves an existing match alone. If no matching tab is found it opens the YouTube homepage in the default browser. Incomplete scans stop the step to avoid opening a duplicate. Enable Apps & keyboard on Linux. The same pattern supports GitHub, Gmail, Google, Reddit, Wikipedia, Spotify, WhatsApp, Netflix and LinkedIn.

A single delay or event applies to the whole plan. For example, ask “If Firefox is missing launch Firefox, then set volume to 30” or “If a YouTube tab is open switch to that tab, then set brightness to 50”. Check the full preview. Each step can test whether a tab or application window is present or absent. Conditions are evaluated in order. Adjacent opposite checks on the same target share one observation, so an if/else pair runs only one branch. Window matching uses titles and app names. Tabs are identified by title, so a misleading title can give a false match. A false condition skips its step. Errors stop later steps. Earlier changes are kept. Lock, restart, shutdown and suspend must be last.

Browser shortcuts include new tab, next tab, previous tab, reopen tab, reload, back and forward. A regular browser window must be active. Orbix checks focus again before sending the shortcut. Opening an app or website hands it to Linux and does not wait for a page to load. Split timing-sensitive actions into separate tasks.

Other offline commands include **mute**, **play pause**, **next**, **previous**, **stop**, **forward**, **back**, **bluetooth on**, **bluetooth off**, **suspend**, **restart** and **shutdown**. Add a delay such as "after 30 seconds" or "in 2 hours". Timers support up to seven days. The planner only proposes listed controls. Arbitrary scripts, typing, clipboard access, recurring schedules and nested plans are outside its scope.

Browser checks use the same tab discovery as the Apps panel. Orbix may cycle windows and tabs. Titles can be missing or misleading. A search opens a results URL in the default browser and leaves the original tab intact. Completed indicates a successful command or handoff. Orbix cannot verify page loads, whether an app stayed open or whether the laptop completed shutdown.

**Keep Linux Orbix running.** A confirmed task runs even after the phone disconnects. Permissions are checked again at execution. Closing the host marks unfinished jobs failed. If Linux sleeps past a deadline by more than a minute, Orbix skips that action. Verify the laptop state before retrying an interrupted command. History is available while connected. For non-private tasks Orbix stores task text, targets, timestamps and results in tasks.json in the private Linux configuration directory. Each phone has its own history, with up to 24 pending jobs and approximately 100 recent results. Unpairing removes that phone's history and pending tasks.

**Live checks.** The model can ask for named app, tab, browser or radio checks and selected device readings. Inaccessible tabs give an unknown result. Linux checks conditions and permissions again at execution. Only operations in the current tool catalog are callable.

**Verification and recovery.** Orbix checks window focus and can reuse an active regular page with the exact requested URL. Launching a browser does not guarantee a loaded page. Private sessions do not scan existing windows or tab lists. If a task fails, check History before asking for another approach. Orbix never automatically repeats a partially executed workflow.

**Conversations.** Choose a provider and use the top-left menu to start a chat or reopen one. Tap the cross beside a chat to delete it. The top-right cross closes the screen. Android saves completed exchanges locally by laptop and provider. Up to six recent exchanges go to the provider with a follow-up. Deleting a chat leaves Linux tasks and provider records alone. Forgetting a laptop clears its local chats.

**Private follow-ups.** Try “Open YouTube in Brave incognito mode”, then “Now search tmkoc in YouTube”. Confirm both previews. For immediate private chat actions, native Brave, Chromium, Chrome and Edge can open a separate temporary profile. Orbix directs follow-ups to the original tab by ID, even after a chat switch. This window does not share your regular profile, extensions or logins. Navigation acceptance does not guarantee the page loaded.

Try “Open Brave incognito window”, then “uko close karo”. In a managed session you can close, focus, reload, go back or forward, maximize, minimize, restore or enter fullscreen. Window state requests check the result in the browser. Closing affects the entire dedicated browser process, including any tabs you added there. Orbix waits for it to exit. If the provider only replies in text, tap **Private window controls** to choose an action while the window is available.

The phone saves a private session marker with the browser and destination category. It omits private messages and searches from saved conversation text. Messages still go to the provider when sent. Start a new chat for regular browsing. If the tab disappears, start a new private chat. Firefox and Flatpak launches use the browser's private flag only. Same-tab continuation and managed window controls are unavailable there.

Keep the Linux host running. Each phone can have four managed windows. Deleting the chat while connected, revoking Apps or Agent access, unpairing, or stopping the Linux host ends the corresponding managed sessions. Closing a managed session can also close other tabs opened in that window. Save any work first.

**Provider privacy.** Offline commands stay local. Cloud chat sends the message, recent context, available tools, conditions, triggers, Linux permission settings and Android camera and microphone permission flags. Selected device readings and checks about names from the message may also be sent. Full window lists, clipboard contents, camera frames and microphone streams are excluded. If Linux confirms an immediate launch or focus failed because its target was missing, chat can replan once within the stage limit. Review the alternative before running it. Orbix does not replay a partially executed workflow. Before running a routine workflow directly, Orbix asks the model to check the ordered steps again within the same budget. Changed or unconfirmed plans need your review. The model can repeat the same mistake, so disable direct execution to review every plan. Each stage can use up to five provider calls and three distinct checks including one readings snapshot. A three-stage request can use up to 15 calls. Charges can apply even if you cancel. Android remembers the provider and model. By default the key lasts only for this session. Reconnect after a restart or enable **Remember key on this phone** to encrypt it with Android Keystore. If the key is unavailable, reconnect and tap send again. Choosing Offline or forgetting the laptop clears the saved credentials. Linux never receives your provider key. Do not include secrets.

### Computer mode

“Play Shorts” opens the YouTube Shorts feed. In a managed private Chromium tab, “next short”, “previous short”, “key down press” and “scroll down” act only on that page. Orbix checks for a different Short ID and advancing playback. If the change is unclear, it reports that and never repeats the input. In a regular chat, opening Shorts uses your default browser and switching Shorts uses desktop vision.

In a managed private Chromium tab, search YouTube first, then ask “Play the second video”. Orbix counts loaded standard video results in page order, skips ads and Shorts, and checks the selected video ID and playback progress. If the layout is unfamiliar it can use vision. “Press Down when the video ends” watches one visible playing video while Computer stays connected. Changing the page or losing the video cancels the wait. This works within the session time limit.

For desktop icons, use a regular chat and ask “Move the mouse to the battery icon”. A private chat can only see its page. The desktop chat shortcut copies just your request into a new draft. Review it before sending.

1. Update both apps. On Linux enable **Agent** and **Apps & keyboard**. Stop an existing Mirror session. Check the display requirements under Mirror.
2. Open chat on Android. Enter a specific goal such as “In the open calculator, click 7, plus, 5 and equals, then tell me the result.” Send normally. The planner can choose an enabled action, ask to see the screen, or launch a target and continue visually after success. A plain reply can trigger one extra planning call within the same budget. Tap **Computer** to request vision directly.
3. Select a model that accepts image input with your current provider and key. This model ID is remembered separately. The normal chat model test checks tool calls only. Close sensitive content and notifications before tapping **Start**. On Linux, check **Always allow this phone** before choosing **Allow** to remember desktop and private page access. You can also change **Approvals** > **Computer** for that phone. Turning it off ends active Computer control. On Wayland select the intended monitor in the portal.
4. Keep Orbix visible. In manual mode, review the target or keyboard input and tap **Apply once**. A fresh image goes to the provider after each step. Check the final result yourself. The model can misread a screen.
5. To end the task, tap **Stop**, leave Orbix or stop the screen session on Linux. Completed actions stay applied.

**Run automatically** lets the model click, scroll, drag, type and use shortcuts without pausing for each input. Leave it off for manual review. **Long task** increases the time and request limits independently. **Don't ask again** saves both choices and permits future screenshot sharing for this paired laptop, provider and vision model. Desktop and private page sharing have separate choices. To change them, open the chat sidebar and choose **Reset Computer approvals**. Choosing Offline, forgetting the laptop or pairing again also clears them.

The provider receives the current screenshot, the goal, the previous saved request from this chat and attempted steps. On X11 it may also receive visible AT-SPI button and link labels from the active window. All X11 displays may appear in the image. Wayland uses the shared monitor. Do not work with passwords or private data. By default a task can use 13 billable image requests over five minutes and perform up to 12 actions. Select **Long task** for up to 33 requests over ten minutes and up to 32 actions. Retries and new observations count toward the limit. This is a foreground session. It cannot run on a timer or alongside Mirror. For a managed private chat, a separate Android choice covers sharing the private page. The browser supplies page images directly. Input is confined to that target. If it closes, Orbix stops instead of sharing the desktop. The model cannot see browser chrome or switch tabs in this mode. Use page keys, clicks, typing, dragging and scrolling. Avoid sensitive pages. Other apps and regular chats use desktop sharing.

Text entry uses printable ASCII on a US layout with Caps Lock off. Keyboard input requires a detectable focused window. Keep the same field active until typing finishes. Focus checks cannot reliably detect a different field inside the same window or retract a key already sent. With both apps updated, Orbix discards a stale action and requests another decision on a fresh screenshot. It stops on unexpected focus changes or repeated instability. One malformed model reply can be corrected before input. A final screen check looks for visible changes after the last input. This check cannot establish that the model understood your goal. Check the desktop before resuming an interrupted task. Model output is shown only in the open session. Reopening the chat shows the request and a session note.

## Apps

Select your paired phone on Linux and enable **Apps & keyboard**. This lets the phone see app names and window titles, launch visible desktop applications, control windows and browser tabs, and send keyboard input to the focused application. Only grant access to a trusted phone. Closing the Linux service resets this permission.

Open **Apps** on Android. Each section has search and a refresh button.

- **Launch** lists graphical apps from the desktop menu, including exported Flatpak and Snap entries. Tap a result to start it. The Linux host needs `gio` from glib2.
- **Windows** lists open windows, including separate windows from the same app. Tap one to focus it. On Wayland this requires KDE Plasma 6. Other X11 desktops need `wmctrl` and `xprop`. On CachyOS install both with `sudo pacman -S --needed wmctrl xorg-xprop`.
- **Tabs** starts with a list of browser windows. Two windows from the same browser get separate rows even when their titles match. Tap a window to bring it forward and load its tab titles. Search, then tap the tab you want. Orbix restores the window again if it was minimized. Use **‹ Windows** to pick a different browser window.

### Browser support

No browser extension or native messaging helper is required. Remove the old DeskPilot Tabs extension from your browser if you installed it with an older DeskPilot version. Orbix no longer connects to it.

Open **Apps → Tabs**, pick a window and tap a title to switch. Orbix tries the Linux AT-SPI tab strip first. If unavailable, the fallback uses the virtual keyboard to briefly cycle tabs and read the changing window caption. Keep the browser focused while the list loads. This can wake sleeping tabs, trigger page activity and change which tabs count as recently used. The scan tries to return to the starting title.

The keyboard method needs /dev/uinput access and standard browser shortcuts. It uses Alt with digits for Firefox and LibreWolf, Ctrl with digits for Brave, Chrome, Chromium and Edge, and Ctrl+Page Down for advancing. Switching stops if focus is lost. The scan is limited to 48 entries and a time budget. Repeated or changing titles, pinned groups and custom shortcuts can produce an incomplete list or an incorrect match. Refresh after closing or moving tabs. With X11 fallback install xprop. Wayland switching requires Plasma 6.

Window and tab titles may include private information. The Tabs picker skips common English private-window labels. The desktop does not reliably identify all private windows, especially in other languages. Disable Apps access before handling sensitive material.

### Keyboard

With **Apps & keyboard** enabled, tap **Keyboard** on the phone. Select the target field on your laptop first. Tap one or more modifiers, then a key. For example, tap Ctrl and C to copy or Alt and Tab to switch windows. Modifiers reset after each key. The separate Super key beside Space sends Super by itself. Hold an arrow, Delete or Backspace to repeat. Scroll down for F1–F12, navigation keys and the number pad.

The keyboard sends physical key positions using /dev/uinput. The laptop keyboard layout, Caps Lock and Num Lock determine the output. Key labels follow US QWERTY. The keyboard does not change the clipboard.

## Clipboard

Select your phone on Linux and turn on **Clipboard**. This grants that phone permission to read and replace the laptop clipboard until you turn it off, unpair, or exit Orbix. The separate **Sync clipboard** switch starts off.

- **On Linux**, choose **Open clipboard** to view the phone's current text or image. Select an item and click **Copy to laptop** to use it locally.
- **On Android**, tap **Clipboard** to see the laptop clipboard. Tap **Copy to phone** to paste it in another app.
- **Sync clipboard** can be turned on or off in either viewer. With sync on, copy on one device to update the other. When both sides have new content, choose the copy to keep on Android. Clearing one clipboard will not clear the other. Closing a preview leaves sync running until disabled or the host exits.
- Keep Orbix in the foreground on Android. After copying in another app, return to Orbix to send that copy or receive laptop updates. You can also use **Share → Orbix** and confirm **Send shared item**.
- Each viewer remembers up to eight items observed while open, within a 12 MiB history budget. It cannot retrieve your keyboard's old history. Copies made between polls may be missed. Close the viewer to discard recent previews.

Paste normally in the destination app. Image paste requires an app that accepts images. UTF-8 text is limited to 256 KiB. Still images transfer as PNG up to 8 MiB and 16 megapixels. Linux accepts PNG, JPEG and WebP.

Clipboard sync uses a separate TLS connection with the same paired credentials. The Android app checks for laptop changes about every 850 ms when active. The desktop uses wl-clipboard on Wayland or xclip on X11. Only enable sharing with trusted phones. Copied text may include secrets. Sensitive flags are honored where recognized, but apps may omit them. Android retains up to three recent received PNGs in private cache for pasting. System clipboard managers can retain copies independently. Disable sharing before copying passwords or codes.

## Media

**Playback speed** appears for players reporting an adjustable MPRIS rate. Choose a preset within the player range (Orbix supports 0.25x to 4x). Choose 1x to reset. Linux checks the rate after writing it. Some players, including browser sessions, may report a fixed rate or reject changes. System keys cannot set speed.

**No media playing** appears when there is no active session. Paused tracks with metadata remain available. A playing track without a name shows **Title unavailable**.

Start playback on the laptop and tap **Media** on Android. The current title also appears on the home screen when space permits. Orbix uses metadata supplied by the player, with a filename fallback for recognized media. A player that supplies neither may show **Title unavailable**. The selector above the track title has three choices.

- **Auto** prefers a playing MPRIS session and remembers the last active player when paused. If there is no controllable session or the action is unavailable, it tries the desktop media key.
- **A named player** sends actions only to that application. Choose Haruna, VLC or the browser here when multiple players are open. A closed player stays unavailable until it returns or you select another source.
- **System keys** sends the equivalent of a keyboard media button. It uses the same /dev/uinput permission as the touchpad. The desktop chooses which application receives it. Orbix still shows a title if it detects an active media session.

With **Auto** or a named player, a red timeline shows elapsed, total and remaining time when the player supplies duration and position. Drag to preview the time and release to seek. Orbix checks the player and track again before seeking. If the track changes, try again on the new track. A read-only timeline means the player does not advertise seeking. System keys, live streams and sites without timing metadata may have no timeline.

The Linux host uses D-Bus directly. No playerctl installation is needed. Start Orbix from your graphical desktop as your normal user. The launcher installs dbus-next in its local virtual environment on the first run. Avoid running the app with sudo.

Play/pause, previous, next, stop and ten-second seek depend on player support. Hardware seek buttons may skip a different interval. For YouTube and other browser playback, start audio or video in the tab first. Choose the browser session or try System keys. If the desktop media keys and MPRIS are both unsupported, Orbix cannot control that page. Media controls never send generic shortcuts to the focused window.


## Brightness

In KDE Plasma, leave DESKPILOT_BACKLIGHT unset. Orbix now requests the internal panel through PowerDevil and checks the brightness that Plasma reports. On older systems it tries the legacy PowerDevil interface. A manual device override bypasses Plasma. If previously set in fish, run `env -u DESKPILOT_BACKLIGHT bash start.sh`. Test by setting 10% locally and 50% from Android, then pressing the brightness-up key. The key should step from 50%. The step size depends on your desktop.


## Power and monitoring

Select the paired phone on Linux and enable **Power controls**. This grants that phone all four actions until access is toggled off or revoked. Each action in the Android **System** dialog asks for confirmation. Save work before shutting down or restarting. Authorization and inhibitors are handled by Linux. A refused action is reported on the phone. No forced shutdown or privilege escalation is attempted.

The phone displays battery level, CPU and memory. Open **System** for power connection, root filesystem usage and aggregate network transfer rates. Samples refresh every two seconds while the app is open. CPU and network rates require two samples. A dash indicates unavailable data. Resume from suspend requires a local wake source.

## CachyOS / Arch

Install the desktop dependencies and launch from this directory as your normal user. The first run downloads Python dependencies into a local virtual environment. Use Python 3.11 or newer.

```sh
sudo pacman -S --needed python python-pip tk gcc make linux-api-headers brightnessctl wireplumber acl wl-clipboard xclip glib2 at-spi2-core
bash start.sh
```

The audio session needs PipeWire with WirePlumber. Check it with `wpctl get-volume @DEFAULT_AUDIO_SINK@`. Outside Plasma the desktop reads the panel from /sys/class/backlight and tries brightnessctl, logind, a permitted direct write and KDE PowerDevil where available. It reads back the level after writing. The brightnessctl package is optional but recommended. On CachyOS use `sudo pacman -S --needed brightnessctl` if the other methods fail. Check the panel with `brightnessctl -c backlight -l`. When several backlights exist, choose the correct panel explicitly, for example `env DESKPILOT_BACKLIGHT=intel_backlight bash start.sh`. Use the actual device name from your laptop. Missing or unreadable controls are disabled. External monitors and PulseAudio-only systems are outside this version.

### Touchpad, keyboard and system media key permissions

Check `test -w /dev/uinput && echo ready`. If unavailable, the following grants your desktop user temporary access to create virtual input devices. This affects all programs running as that user. Use only on your own trusted machine. Never run the app as root.

```sh
sudo modprobe uinput
sudo setfacl -m "u:$(id -un):rw" /dev/uinput
```

Close Orbix and remove the temporary grant with `sudo setfacl -x "u:$(id -un)" /dev/uinput`. The grant also goes away when the device node is recreated.

## Pair and use

1. Install the signed Orbix APK from the same release on the phone.
2. Select **Pair a phone** to show the QR code inside the Linux dashboard. Open **Scan QR** on Android and grant camera permission. Scan within two minutes. Keep the code private.
3. Check the requesting device name and address on the laptop. Approve only your own phone within 45 seconds.
4. Drag a slider and release it, or use the five-point buttons. Brightness has a 1% floor. Tap Mute to toggle sound.
5. Move one finger to point. Tap once or twice for left clicks. Tap with two fingers for right click. Slide two fingers vertically to scroll. The virtual mouse is initialized when the service starts.
6. Choose **Full screen** above the touchpad for more room. Use **Exit full screen** or Back to return.
7. Use **Unpair** on Linux to revoke access. **Device → Forget laptop** only clears the phone's local copy.

Android saves one laptop. Install the APK over your existing copy to keep the pairing. Leaving the Android app or quitting the Linux host ends the live connection. Reopen both apps to reconnect automatically. To refresh, tap **↻** next to **Device** and, if prompted, choose **Allow** on Linux within 45 seconds. If connecting to the saved address fails, Android searches the local IPv4 network for the paired host. Allow UDP 47833 from the phone for discovery. If broadcasts are blocked, use **Device → Update laptop IP** and approve on Linux. Orbix checks the original certificate before sending your saved token. A revoked pairing or a new laptop identity requires a fresh QR.

After restarting the Linux app, enable **Clipboard** for the phone again and turn on **Sync clipboard** if desired. On Android the switch waits for confirmation from Linux. When both clipboards already contain different items, choose which one to copy first.

On VPNs or multiple interfaces, choose the laptop's Wi-Fi IPv4 address explicitly with `bash start.sh --ip 192.168.1.25`, substituting the actual address. Allow TCP 47832 from the phone on the trusted LAN if required. Guest networks may isolate clients. Do not forward the port to the internet.

## Implementation

Python/Tk runs the Linux UI and an asyncio TLS server. The native Java Android app uses ZXing Core for scanning. Each message is a newline-terminated JSON object. The QR carries the IPv4 endpoint, the certificate fingerprint and a one-use random invitation. After approval the app receives a separate reconnect token. Linux stores its digest and a private TLS identity under ~/.config/orbix for new installs or ~/.config/deskpilot when an existing identity is present. Android stores the credential in app-private preferences. Keep the configuration private.

## Continuity

Update both apps. Select the phone on Linux, click **Continuity** and allow access for this session. The shared list works independently of clipboard sync. Enable **Apps & keyboard** as well for browser and player actions.

- **Phone to laptop**. Share a web link to Orbix and choose Continuity, or paste it into the phone panel. Pick the default browser or a named browser. Private mode requires a named browser. The default option checks the foreground page and tabs previously handed to the phone in this connection. Other tabs and browsers without readable URLs may open a duplicate.
- **Laptop to phone**. Paste a link into the Linux panel and save it. On Android, tap a saved link and choose **Open on phone**. Alternatively, use **Laptop tabs** to select a readable browser tab. Listing tabs can shift focus. Orbix needs AT-SPI document URLs to identify the page. Paste the link if the browser does not expose it.
- **Continue watching**. Tap **YouTube** on the phone. Choose whether to pause the laptop. Orbix uses the video ID and whole seconds from one readable MPRIS player. The receiving app controls whether playback starts at that time. Live streams, missing metadata and multiple active videos can prevent handoff.
- **Save for later**. Save up to 50 HTTP or HTTPS links. Android caches the list and queues offline saves for the paired laptop. Tap a pending save to retry or remove it. A full list requires deleting a saved link first.
- **Recent**. Off by default. If enabled, the last 20 handoffs are stored on the laptop. Turn it off to erase them. Private launches bypass history. Orbix skips windows marked private, but some browsers omit this marker or publish private media metadata. Avoid requesting sensitive pages and disable recent activity on shared devices. Saved URLs may contain tokens. Unpair on Linux to remove the laptop copy and forget the device on Android to clear the phone copy.

### Browser workflows

Enable Agent and Apps. Try “Check if YouTube is open in any browser, if yes close it, open it in incognito in Brave and search tmkoc”. Review both steps. Orbix checks for Brave first. If no title matches, it goes straight to private search. If one matches, it checks the site address and focus before sending Ctrl+W once. Keep the browser focused and save unsaved work. Multiple matches, incomplete scans or unverified addresses stop the workflow. The browser accepting the launch does not guarantee that a website loaded. Private task history hides the query.

### Audio timing

Updated peers negotiate 10 ms audio blocks. Linux caps unacknowledged blocks and keeps only the latest captured audio during congestion. Android reads separately from playback and discards late blocks. Short gaps are possible on poor networks. Bluetooth, audio hardware and the network add delay. Older peers use the original PCM stream.

### Device checks

1. Save a link offline, reconnect after an IP change, and check that the laptop shows one entry. Delete it, reconnect again and confirm it stays deleted.
2. Test a normal tab, a private window, two matching tabs, missing browser access and a page with an unsaved form. Confirm the review, browser selection and history.
3. Play one YouTube video, request a timestamp with and without pausing, then try two simultaneous videos.
4. Compare a filmed flash and click on laptop speakers, phone speakers and Bluetooth separately. Interrupt Wi-Fi briefly and check for accumulating delay after recovery.

### Checking independent touch

Run `scripts/check.sh` and `tests/robolectric/run.sh` in the CI environment. Install libeis1 on Debian for the simulator. The panel probe uses real loopback TLS, libei and libeis with a simulated two-output desktop and small synthetic JPEGs. It excludes actual display and Wi-Fi latency.

For a hardware check, park the mouse over a laptop target. Swipe a scrollable Wayland app on the phone, then move the mouse slightly and verify its position. Repeat with the pointer parked on the virtual display. Test both screen orientations and fractional scaling. Check that release, switching apps and closing the viewer end the contact. Try Light if the network cannot keep up with Smooth.
