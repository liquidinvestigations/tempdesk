# platform

Everything on the root VM except desks, installed by [install.sh](install.sh) with one helmfile, pinned
versions and declarative configuration. The parts are:

- authentik for SSO, invitations, TOTP and the app homepage;
- wg-portal for WireGuard;
- Envoy Gateway with OIDC in front of desks;
- Envoy AI Gateway for per-user LLM keys and hourly token limits;
- cert-manager with Cloudflare DNS-01;
- zot, CloudNativePG, VictoriaMetrics and Grafana.

Settings come from `config.env`, through [config.sh](config.sh). How the parts fit:
[docs/architecture.md](../docs/architecture.md).

| Path | What |
|---|---|
| [install.sh](install.sh) | secrets, checks, DNS, charts, registry credentials, WireGuard, first admin ([docs/install.md](../docs/install.md#4-the-platform)) |
| [preflight.py](preflight.py) | the Cloudflare and LLM checks and the DNS records, run inside the root VM |
| [helmfile.yaml](helmfile.yaml), [values/](values/) | the releases and their values (`*.gotmpl` read `config.env`) |
| [charts/](charts/) | our three small charts: `tempdesk-base` (certificate, gateway, routes, OIDC and identity headers), `tempdesk-auth` (authentik's database, Blueprint and brand), `tempdesk-llm` (the LLM gateway, keys, limits, Redis) |
| [authentik/](authentik/) | the Blueprint (groups, flows, applications, brand) and the logo |
| [wg/setup.sh](wg/setup.sh) | the WireGuard interface and the installer's own peer |
| [grafana/](grafana/) | the dashboards: LLM tokens per user per hour, desks, VPN, logins, platform |
| [test/acceptance.py](test/acceptance.py) | the acceptance test ([docs/operations.md](../docs/operations.md#tests)) |
