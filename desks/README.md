# desks

The one service tempdesk writes. It runs the slots board at `https://desks.DOMAIN/`, starts each desk as a
Firecracker clone of one warm snapshot, proxies the desk's KasmVNC session to its owner, ends desks
(owner, admin, idle, sign-out), runs the Tor gateway of private desks, and gives each user an LLM key.
It is one Go binary with no third-party modules. It has no login of its own: it trusts the identity
headers Envoy sets after OIDC. How it works: [docs/architecture.md](../docs/architecture.md#desks).

| File | What |
|---|---|
| [desk.go](desk.go) | the rules, pure and unit-tested ([desk_test.go](desk_test.go)): admission, who may open or end, idle |
| [manager.go](manager.go) | slots, start and end, the idle loop, each clone's LLM key and identity |
| [vm.go](vm.go) | one Firecracker VM through the jailer: API socket, vsock identity, serial console |
| [snapshot.go](snapshot.go) | pull the guest artifact, cold-boot, settle, snapshot |
| [net.go](net.go) | the desks' taps and nftables rules |
| [llm.go](llm.go) | the per-user LLM keys and the usage queries |
| [web.go](web.go), [web/](web/) | the pages ([web_test.go](web_test.go)), the session proxy, static files (fonts under the SIL OFL, Phosphor icons) |
| [config.go](config.go) | settings from the environment |
| [Containerfile](Containerfile), [build.sh](build.sh) | the image: the binary, Firecracker and jailer, the KasmVNC web client, tor |
| [kasm-client/](kasm-client/) | the KasmVNC web client desks serves: 1.5.2's, with our patches |
| [guest-push.sh](guest-push.sh) | builds [guest/](../guest/) and pushes it as an OCI artifact |
| [deploy/](deploy/) | the Deployment, the device plugin for `/dev/kvm` and `/dev/net/tun`, and `apply.sh` |
| [torrc](torrc) | the Tor gateway of private desks |

Build and deploy: [docs/install.md](../docs/install.md#5-the-desks). Updates and diagnostics:
[docs/operations.md](../docs/operations.md).
