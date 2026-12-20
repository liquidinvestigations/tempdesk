<img src="docs/images/agent-youtube-scraper.png" alt="A private desk: the agent built and started a YouTube transcript search site" width="50%" align="right">

# tempdesk

Throwaway desktops for a small trusted group, behind its own WireGuard. Everything fits in one 16 GiB
Talos Linux machine.

People sign in with a password and an authenticator app, then start a desk from a board in the browser. A
desk is a full Linux desktop:

- Firefox and Brave, both with uBlock Origin (Firefox for the person, Brave for the agent's browser tools);
- LibreOffice;
- an AI agent that can use the computer.

The desk is restored from a RAM snapshot in under a second and streamed into the browser tab. A **private**
desk sends all its traffic through Tor. When the desk ends (by the user, an admin, sign-out or idle time),
it is deleted with everything in it.

- **Only WireGuard is exposed.** The sign-in pages, the apps and the desks are reachable only through the
  tunnel. Each person can have up to three devices.
- **Stock software for everything but the desks.** authentik (SSO, invitations, TOTP, the app homepage),
  wg-portal (WireGuard devices), Envoy Gateway and Envoy AI Gateway (routing, OIDC, LLM keys and hourly
  token limits), cert-manager, Grafana and VictoriaMetrics (LLM usage, desks, VPN, logins). All of it is configured
  declaratively on Talos Linux.
- **One service of our own**, [desks/](desks/): the slots board, the lifecycle of the Firecracker
  microVMs, the session proxy and the per-user LLM keys.
- **No phone-home.** An idle desk sends no packets. Telemetry, update checks and background connections
  of the guest software are off.

<img src="docs/images/user-board.png" alt="The desks board" width="50%" align="right">

## Documentation

| | |
|---|---|
| [docs/install.md](docs/install.md) | install on a Linux host with KVM, a Cloudflare domain and an OpenAI-compatible LLM |
| [docs/user-manual.md](docs/user-manual.md) | join, start and use a desk, devices, sign-out |
| [docs/admin-manual.md](docs/admin-manual.md) | invite people, manage accounts and desks, usage |
| [docs/architecture.md](docs/architecture.md) | components, access, identity, desks, the guest, the LLM gateway, memory |
| [docs/operations.md](docs/operations.md) | updates, diagnostics, the host, secrets, tests, removal |

## Repository

| Directory | What |
|---|---|
| [hosting/](hosting/) | the root VM on the host: QEMU unit, bridge and firewall, Talos image |
| [talos/](talos/) | Talos machine config patches of the root VM |
| [platform/](platform/) | everything on the root VM except desks: helmfile, values, charts, `install.sh` |
| [desks/](desks/) | the desks service (Go) and its deployment |
| [guest/](guest/) | the desk image: kernel, Debian rootfs, look, browsers, agent |
| [docs/](docs/) | the documentation above |

Settings live in `config.env` ([config.env.example](config.env.example)). Access material and generated
secrets live in `deployment_info/`. Neither is committed.

## License

[GNU Affero General Public License v3.0](LICENSE). The guest image bundles third-party software under its
own licenses: see [guest/README.md](guest/README.md).
