# Orbix workflow examples

Use only currently advertised actions. Examples below are arguments for `orbix_prepare`. All step values and matches are strings. Each step defaults to an empty value and match and an always condition. A workflow allows 1 to 10 steps within 3,200 serialized bytes.

## Adjust and verify

“Volume 45 se zyada hai toh 10 kam karo, brightness battery ke barabar karo.”

```json
{"steps":[
  {"action":"volume_by","value":"-10","when":"volume_above","match":"45"},
  {"action":"match_level","value":"brightness|battery"}
]}
```

Check that battery exists first. Relative changes use percentage points. Verify the final readings. For mute use mute_on or mute_off, without a value.

## Start work

```json
{"steps":[
  {"action":"ensure_app","value":"Firefox"},
  {"action":"require","when":"app_open","match":"Firefox"},
  {"action":"browse","value":"firefox|normal|site|github"}
]}
```

Check the browser's installation first. For an app control use app_action with Exact app name|ControlID from an observation. Browser tabs can be incomplete. Do not close ambiguous matches. For focused browser shortcuts use only advertised IDs.

## Private browsing

“Bhai Brave incognito mein YouTube kholna.”

```json
{"steps":[{"action":"browse","value":"brave|private|site|youtube"}]}
```

“Ab usi mein TMKOC search karo.”

```json
{"steps":[{"action":"browse","value":"brave|private|youtube|tmkoc"}],"private_session":"HANDLE_FROM_RESULT"}
```

Use the returned handle for private_window controls like maximize or close. If absent, explain that a managed tab was not confirmed. Never invent a handle. Browser kinds include home with target -, site with a supported site ID, web with a query, and youtube with a query. A result selection is not a search.

For an explicitly requested visual action, get orbix_page for the handle. Its observation is single-use for up to 90 seconds. Project the intended point to 0..1000 along each dimension. Use orbix_page_input with the observation, action and position. For key or type provide value. Images must still match exactly. Moving video may prevent input. Verify via a separately authorized observation. Never guess.

## Playback and events

```json
{"steps":[{"action":"pause"},{"action":"seek_seconds","value":"83"},{"action":"speed","value":"1.5"},{"action":"play"}]}
```

Check that only one player is active and it reports seek and speed support. For a command after playback ends use the trackId of the one playing item.

```json
{"steps":[{"action":"mute_on"},{"action":"lock"}],"trigger":"media_end","track_id":"CURRENT_TRACK_ID"}
```

Power actions go last. Use delay in seconds (up to 604800) or a trigger, never both. Triggers time out after 24 hours. For battery thresholds substitute a number, for example battery_below:20. A routine run is a single copy using its delay or event. Its daily schedule stays unchanged.

## Build completion alerts

Use the coding client's own build tools only if authorized. Check exit status. Then prepare an alert like {"title":"Orbix CI","body":"Tests passed"} and run the ticket. Never include logs, source, credentials or sensitive text. Report a delivery problem separately from the build result.

## Recovery

- If the target is ambiguous, ask which one. If permission is missing, name the Linux switch. Read-only access cannot run a plan.
- Inspect progress and reason. A failed step may have had an effect. Re-observe before proposing only the remaining work.
- On a dropped response call orbix_result with the original ticket. Do not prepare another copy automatically.
- If a terminal ticket is gone, check Android Agent history with the user. Stopping MCP cancels outstanding MCP work and closes its managed private tabs.
