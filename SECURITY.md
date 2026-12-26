# Security and privacy

Use Orbix on a trusted private network. Do not expose the listening port to the internet. Run the Linux host as a regular desktop user. Access to /dev/uinput lets programs running as that user inject input into the desktop. Grant it only where appropriate.

Pairing uses a short-lived invitation and a pinned TLS certificate. Keep the QR code private. Check the requesting device before approving. Use **Unpair** on Linux to revoke a phone. Forgetting a laptop on the phone only removes its local credential.

The Linux host stores its TLS identity, device records and task history under ~/.config/orbix or the existing ~/.config/deskpilot directory. Treat these folders as sensitive. Avoid typing private data into task descriptions. Clipboard synchronization is optional. Disable it before copying sensitive information.

Cloud planning sends requests and a capability summary to the selected provider. A planner can ask for a limited snapshot of audio, brightness, playback counts and battery state. Window and tab checks run on Linux. Check each step and its conditions before confirming. Android speech recognition can involve a network service. Use typed offline commands to avoid these services. Rotate any credential accidentally exposed in chat, logs or Git history.

## Reporting a problem

Use GitHub private vulnerability reporting under the repository's Security tab when enabled. Otherwise contact the repository owner privately. Include affected versions, platform, reproduction steps and impact. Never post real keys, QR codes, clipboard contents or pairing records.
