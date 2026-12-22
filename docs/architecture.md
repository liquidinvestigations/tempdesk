# Architecture

tempdesk runs in **one virtual machine**, the *root VM*: Talos Linux, 16 GiB of RAM, 8 vCPUs, nested KVM.
Everything is a Kubernetes workload on that single node. People reach it only through its own WireGuard.
After signing in they start **throwaway desktops**: Firecracker microVMs restored from one RAM snapshot,
streamed into the browser, and deleted when they end.

## Overview

The components and how they use each other. Solid arrows are requests; dotted arrows are images, metrics
and certificates. Envoy, wg-portal and Grafana log people in through authentik (OIDC). desks also writes
each user's LLM key into the gateway's key Secret and reads their usage from VictoriaMetrics.

```mermaid
flowchart TB
    person(["Person's browser, on the tempdesk WireGuard"])

    subgraph vm["Root VM: Talos Linux, one Kubernetes node"]
        wg["wg-portal: WireGuard server, people's devices"]
        envoy["Envoy Gateway: HTTPS for *.DOMAIN, OIDC in front of desks"]

        subgraph apps["Apps"]
            direction LR
            authentik["authentik<br/>SSO, TOTP, invitations, homepage"]
            desks["desks (our code)<br/>board, lifecycle, session proxy"]
            grafana["Grafana<br/>usage, desks, VPN, logins"]
            zot[("zot<br/>image registry")]
        end

        subgraph run["Desks"]
            direction LR
            fc["Firecracker microVMs<br/>restored from one warm snapshot"]
            tor["tor<br/>for private desks"]
        end

        subgraph back["Backing services"]
            direction LR
            pg[("PostgreSQL")]
            llm["LLM gateway<br/>per-user keys, hourly limits"]
            vmetrics[("VictoriaMetrics")]
            certs["cert-manager"]
        end
    end

    upstream(["LLM upstream, OpenAI-compatible"])
    cloudflare(["Cloudflare DNS + Let's Encrypt"])

    person --> wg --> envoy
    envoy --> authentik & desks & grafana & zot
    authentik --- pg
    desks -->|"start, end, stream"| fc
    desks -. "pulls the guest" .-> zot
    fc --> tor
    fc -->|"agent"| llm --> upstream
    llm -. "token metrics" .-> vmetrics
    grafana -.-> vmetrics
    certs -. "DNS-01" .-> cloudflare
```

**Off-the-shelf first.** Sign-in, 2FA, invitations, user management, the app homepage, WireGuard devices,
TLS, DNS and LLM rate limiting are stock software, configured declaratively, with the tempdesk logo as the
only branding. Code is written only where nothing fits: the `desks` service ([desks/](../desks/)) and the
guest image ([guest/](../guest/)).

## Components

| Need | Component | Configured in |
|---|---|---|
| The root VM | Talos Linux v1.14 under QEMU/KVM, a systemd unit on the host | [hosting/](../hosting/), [talos/](../talos/) |
| Install | helmfile with pinned chart versions, one `install.sh` | [platform/](../platform/) |
| SSO, TOTP, invitations, user management, app homepage, branding | authentik (PostgreSQL only) | [platform/authentik/tempdesk.yaml](../platform/authentik/tempdesk.yaml) (a Blueprint) |
| Database of authentik | CloudNativePG, one instance | [platform/charts/tempdesk-auth/](../platform/charts/tempdesk-auth/) |
| WireGuard and self-service devices | wg-portal v2 | [platform/values/wg-portal.yaml.gotmpl](../platform/values/wg-portal.yaml.gotmpl) |
| HTTPS, routing, OIDC in front of desks | Envoy Gateway (Gateway API) | [platform/charts/tempdesk-base/](../platform/charts/tempdesk-base/) |
| LLM proxy: per-user keys, hourly token limits, metrics | Envoy AI Gateway, Envoy rate limit + Redis | [platform/charts/tempdesk-llm/](../platform/charts/tempdesk-llm/) |
| Metrics and dashboards | VictoriaMetrics single, Grafana | [platform/values/](../platform/values/), [platform/grafana/](../platform/grafana/) |
| TLS | cert-manager, Let's Encrypt DNS-01 on Cloudflare | `tempdesk-base` |
| Image registry | zot | [platform/values/zot.yaml](../platform/values/zot.yaml) |
| Storage | local-path-provisioner on a Talos user volume | [talos/patch-node.yaml](../talos/patch-node.yaml) |
| Desks: slots, lifecycle, session proxy, LLM keys | `desks` (Go, no third-party modules) | [desks/](../desks/) |
| Tor for private desks | tor, a second container of the desks pod | [desks/torrc](../desks/torrc) |
| The desktop | Debian 13, XFCE, KasmVNC, Brave, Firefox ESR, LibreOffice, Interpreter Workstation | [guest/](../guest/) |

## Access: WireGuard only

The only port open to the internet is the WireGuard UDP port, which the host forwards to the root VM.

| Name under `DOMAIN` | Serves | Reachable from |
|---|---|---|
| `auth.` | authentik: login, enrollment, homepage, admin UI | WireGuard |
| `vpn.` | wg-portal: own WireGuard devices; all peers for admins | WireGuard |
| `desks.` | the desks app | WireGuard |
| `usage.` | Grafana: LLM tokens, desks, VPN, logins, platform | WireGuard, admins only |
| `registry.` | zot (push from the admin's machine, pull by the node) | WireGuard and the node |

- `DOMAIN` and `*.DOMAIN` are public DNS records that point at the **private** address 10.77.0.1. They
  resolve anywhere but connect only through the tunnel. `install.sh` sets them on Cloudflare.
- Certificates come from Let's Encrypt with DNS-01 on Cloudflare, so no inbound HTTP is needed.
- The Talos firewall ([talos/patch-firewall.yaml](../talos/patch-firewall.yaml)) blocks everything by
  default. WireGuard clients reach only Envoy on 10.77.0.1:443. The Talos and Kubernetes APIs accept only
  the host's address: the host forwards them from the admin network (`TD_ADMIN_*` in
  [hosting/tempdesk.env.example](../hosting/tempdesk.env.example)) with its own source address.
- Each WireGuard config routes and accepts only 10.77.0.1/32: a person's other traffic does not pass through
  tempdesk, and the device drops anything that comes from another device's address.
- Devices are isolated ([wg-guard](../platform/values/wg-portal.yaml.gotmpl)): a device may send only HTTPS
  and ping to 10.77.0.1. Not to other devices, pods, ClusterIPs, the host, the internet or the admins'
  network, even with a config edited to route them; and nothing may open a connection to a device.
  [platform/test/vpn-isolation.sh](../platform/test/vpn-isolation.sh) checks this with two real devices.

### Network zones and firewalls

Each box is a zone. Each arrow is a connection the firewalls allow to be opened, with its port. Every
other connection into a zone is dropped. There are four firewalls:

- the host's nftables table `inet tempdesk` ([hosting/tempdesk-net.sh](../hosting/tempdesk-net.sh)); it also
  drops anything the VM forwards with a source other than its own address;
- the Talos ingress firewall of the root VM ([talos/patch-firewall.yaml](../talos/patch-firewall.yaml)), which
  filters only traffic to the node itself;
- wg-guard, the nftables table `inet tempdesk-wg` in the root VM, which filters what WireGuard devices send
  and what may be sent to them (wg-portal's pod loads it: [platform/values/wg-portal.yaml.gotmpl](../platform/values/wg-portal.yaml.gotmpl));
- the nftables rules of the desks pod ([desks/net.go](../desks/net.go)).

```mermaid
flowchart TB
    subgraph internet["Internet"]
        people(["People's devices<br/>WireGuard clients"])
        sites(["Websites"])
        torrelays(["Tor network"])
        cf(["Cloudflare API, Let's Encrypt"])
    end

    subgraph adminnet["Admin network (VPN or LAN)"]
        admin(["Admin's machine<br/>talosctl, kubectl"])
        llmup(["LLM upstream<br/>(or on the internet)"])
    end

    subgraph host["Host: nftables table inet tempdesk"]
        hostfw{{"DNAT public UDP port to the VM<br/>DNAT TD_ADMIN_ADDR:50000/6443 to the VM, SNAT to 10.123.0.1<br/>VM out: masquerade to the internet and the admin network<br/>VM to host services: dropped"}}
    end

    subgraph rootvm["Root VM 10.123.0.2: Talos firewall, default block"]
        apis["Talos API :50000<br/>Kubernetes API :6443<br/>(from 10.123.0.1 only)"]

        subgraph wgzone["tempdesk WireGuard 10.77.0.0/24"]
            wgif["wg-tempdesk 10.77.0.1<br/>UDP 51820"]
            gw["Envoy 10.77.0.1:443<br/>auth. vpn. desks. usage. registry."]
        end

        subgraph cluster["Pods 10.244.0.0/16, services 10.96.0.0/12"]
            apps["authentik, wg-portal, Grafana,<br/>zot, desks :8080"]
            llmgw["LLM gateway<br/>ClusterIP :80"]
        end

        subgraph deskzone["desks pod network namespace: desks nftables"]
            normal["Normal desk<br/>10.200.n.2"]
            private["Private desk<br/>10.200.n.2"]
            torc["tor<br/>TransPort 9040, DNSPort 5353"]
        end
    end

    people ==>|"UDP WireGuard port"| hostfw ==> wgif
    wgif ==>|"TCP 443 only"| gw
    gw -->|"routes"| apps
    admin -->|"TCP 50000, 6443"| hostfw --> apis
    normal -->|"NAT: public addresses only"| sites
    normal -->|"TCP 80"| llmgw
    private -->|"TCP and DNS redirected"| torc
    private -->|"TCP 80"| llmgw
    torc --> torrelays
    llmgw --> llmup
    apps -.->|"cert-manager, install checks"| cf
```

What is **not** allowed:

- **From the internet:** only the WireGuard port is open. TLS, the sign-in pages and the APIs are not reachable.
- **From WireGuard clients:** only Envoy's 443 (and ping to 10.77.0.1). Not each other, pods, ClusterIPs, the
  Talos or Kubernetes APIs, the kubelet, wg-portal's own HTTP port, the host, the internet or the admins'
  network. Their AllowedIPs cover only 10.77.0.1/32.
- **To WireGuard clients:** no new connections, from pods or anything else.
- **From desks:**
  - no private, shared, link-local or multicast addresses, so not other desks, the node, pods, services,
    WireGuard clients or the host's networks;
  - no IPv6, and no spoofed source address;
  - private desks: nothing but Tor and the LLM gateway.
- **From the root VM:** no connections to services of the host itself.
- **From other pods:** they can reach `desks:8080`, but desks answers only requests that carry Envoy's
  proxy secret. Redis (the LLM rate limits) and VictoriaMetrics need passwords that `install.sh`
  generates once (`REDIS_PASSWORD`, `VM_PASSWORD` in `platform.env`) and keeps in Kubernetes Secrets.

### Subdomains and who may use them

```mermaid
flowchart LR
    user(["Signed-in user"])
    admin(["Member of tempdesk-admins"])
    node(["The node (containerd)"])
    builder(["Admin's machine<br/>build scripts"])

    subgraph envoy["Envoy on 10.77.0.1:443, certificate *.DOMAIN"]
        auth["auth.DOMAIN<br/>authentik"]
        vpn["vpn.DOMAIN<br/>wg-portal"]
        desksd["desks.DOMAIN<br/>desks app"]
        usage["usage.DOMAIN<br/>Grafana"]
        registry["registry.DOMAIN<br/>zot"]
    end

    user --> auth
    user -->|"own devices"| vpn
    user -->|"own desks"| desksd
    admin -->|"admin interface"| auth
    admin -->|"all peers"| vpn
    admin -->|"end any desk, idle time"| desksd
    admin -->|"tokens, desks, VPN, logins"| usage
    builder -->|"push, password"| registry
    node -->|"pull, password"| registry
```

### Address plan

| Range | What |
|---|---|
| 10.123.0.0/24 | host bridge `br-tempdesk`: host .1, root VM .2 |
| 10.77.0.0/24 | tempdesk WireGuard: the root VM is .1, devices get the next free address |
| 10.244.0.0/16, 10.96.0.0/12 | Kubernetes pods and services (Talos defaults) |
| 10.200.0.0/16 | desk taps inside the desks pod: slot *n* uses 10.200.*n+1*.0/30 (host .1, desk .2) |
| 100.80.0.0/12 | Tor's virtual addresses for private desks |

## Identity

authentik is configured only by the Blueprint [platform/authentik/tempdesk.yaml](../platform/authentik/tempdesk.yaml):

- **Group** `tempdesk-admins`. Its members are authentik superusers, wg-portal admins and Grafana admins,
  and they can end any desk and change the idle time. Everyone else is a user.
- **Login** (`tempdesk-authentication`): username and password, then a TOTP code. A user without TOTP must
  set it up before going on.
- **Enrollment** (`tempdesk-enrollment`): by invitation only. The invitation fixes the username
  (`{"username": "<name>"}`). The person chooses a password and sets up TOTP.
- **Recovery** (`tempdesk-recovery`): the link an admin creates for a user: new password, then TOTP.
- **Applications**: `desks` and `vpn` for everyone, `usage` for `tempdesk-admins`. They are the tiles of
  the authentik homepage. Logging out of any of them ends the authentik session.
- Accounts have no e-mail address and no SMTP is needed.

### What desks receives

Envoy runs the OIDC login for `desks.DOMAIN` (authentik provider `desks`) and checks the ID token. Then it
sends these headers, after removing any copy a client sent:

| Header | Value |
|---|---|
| `X-Tempdesk-User` | `preferred_username` |
| `X-Tempdesk-Name` | `name` |
| `X-Tempdesk-Groups` | the groups, comma-separated (absent for a user without groups) |
| `X-Tempdesk-Proxy-Secret` | the Secret `desks/desks-proxy-secret`; desks refuses any request without it (constant-time compare), so pods that reach `desks:8080` directly get nothing |

desks has no login and no user database. `POST /signout` ends all of the person's desks, then redirects to
`/logout`, which Envoy handles: it clears its cookies and ends the authentik session.

```mermaid
sequenceDiagram
    autonumber
    actor P as Person
    participant E as Envoy (desks.DOMAIN)
    participant A as authentik
    participant D as desks

    P->>E: GET https://desks.DOMAIN/
    E->>E: strip X-Tempdesk-* from the request
    E-->>P: no session: redirect to authentik
    P->>A: username and password, then TOTP code
    A-->>P: redirect back with an authorization code
    P->>E: /oauth2/callback?code=...
    E->>A: exchange the code for tokens
    E->>E: check the ID token (JWKS), set the session cookie
    E->>D: GET / + X-Tempdesk-User, -Name, -Groups, -Proxy-Secret
    D->>D: proxy secret matches? admin if groups contain tempdesk-admins
    D-->>P: the board
    Note over P,D: Sign out
    P->>D: POST /signout
    D->>D: end all of this person's desks
    D-->>P: 303 to /logout
    P->>E: /logout
    E->>A: end-session
    A-->>P: login page
```

How a person gets an account. Each person signs in to wg-portal and Grafana with the same account, through OIDC.

```mermaid
sequenceDiagram
    actor Ad as Admin
    participant A as authentik
    participant W as wg-portal
    actor P as New person

    Ad->>A: create invitation (flow tempdesk-enrollment, fixed username)
    Ad->>W: create the user and their first peer
    W-->>Ad: WireGuard config (.conf or QR)
    Ad-->>P: config + invitation link, over their own channel
    P->>P: import the config, tunnel on
    P->>A: open the link: name, password, TOTP setup
    A-->>P: homepage with the desks and vpn tiles
    P->>W: later: log in with tempdesk, add up to 2 more devices
```

## desks

One Go binary in one pod with two containers that share a network namespace: `desks` and `tor`.

### A desk's life

```mermaid
stateDiagram-v2
    [*] --> Free
    Free --> Starting: Start (admission passes)
    Free --> Free: Start refused<br/>(no slot, 2 desks already,<br/>memory or disk short)
    Starting --> Running: restored, identity set,<br/>KasmVNC answers
    Starting --> Ending: failed to start
    Running --> Running: a tab connects or disconnects<br/>(the idle clock restarts)
    Running --> Ending: owner presses End
    Running --> Ending: an admin presses End
    Running --> Ending: no tab for the idle time
    Running --> Ending: owner signs out
    Running --> Ending: VM exits
    Ending --> Free: VM killed, jail, tap<br/>and swap file removed
```

```mermaid
sequenceDiagram
    autonumber
    actor P as Person
    participant D as desks
    participant K as Kubernetes API
    participant F as Firecracker (jailer)
    participant G as Guest (tempdesk-identity)

    P->>D: POST /api/desks {kind, slot}
    D->>D: admission: slot free, under 2 desks,<br/>memory and swap volume enough
    D->>K: user's key in llm/llm-user-keys? add one if not
    D->>K: resolve the LLM gateway's ClusterIP
    D->>D: tap tdnN or tdpN, nftables set, swap file (fallocate)
    D->>F: jailer: chroot, uid 30000+slot
    D->>F: PUT /snapshot/load (vm.mem MAP_PRIVATE, tap override)
    D->>F: PUT /mmds {llm_url, llm_model, llm_key}
    D->>G: vsock 52: MAC, IP, GW, DNS, TIME, SEED
    G->>G: set clock, network, machine-id, reseed RNG
    G->>G: dm-crypt swap with a random key, zswap on
    G->>F: read MMDS into /run/tempdesk/llm.env
    G-->>D: ok
    D->>G: wait for KasmVNC :6901
    D-->>P: board shows Open (about 0.6 s after the start)
    P->>D: GET /d/ID/ (session page), WebSocket /d/ID/vnc/websockify
    D->>G: proxied WebSocket, owner only
```

1. **Admission.** A desk starts only when all of these hold:
   - a slot is free;
   - the user has fewer than `DESKS_PER_USER` desks (2, of any kind);
   - node memory is enough: `MemAvailable`, minus what running desks may still grow to, leaves the new
     desk's cap plus a 768 MiB reserve;
   - the swap volume keeps 2 GiB free after the new desk's swap file.
2. **LLM key.** On the user's first desk, desks adds a random key for the user to the Secret
   `llm/llm-user-keys`. Keys are never deleted.
3. **Restore** (about 0.6 s):
   - A tap device and nftables rules for the slot are created.
   - The Firecracker jailer starts in a per-desk chroot with a per-desk uid.
   - `PUT /snapshot/load` maps the snapshot memory file `MAP_PRIVATE`, so pages that no desk writes stay
     shared in the page cache between all desks.
   - MMDS gets the LLM URL, model and key.
4. **Identity.** Over vsock port 52, desks sends the clone its MAC, IP, gateway, DNS, time and a random seed.
   The guest agent (`tempdesk-identity`) then:
   - sets them;
   - mixes the seed into the kernel RNG (VMGenID has already reseeded it);
   - writes a new machine-id;
   - opens the encrypted swap;
   - writes the LLM settings from MMDS to a RAM file.

   desks then waits for KasmVNC.
5. **Session.** `https://desks.DOMAIN/d/<id>/` serves the KasmVNC web client from desks itself and proxies
   only its WebSocket, to the owner only. No cookie or identity header reaches the desk. The client is
   KasmVNC 1.5.2's, built with our patches ([desks/kasm-client/](../desks/kasm-client/)): it asks the server
   again for areas it dropped before drawing them (otherwise they stay stale or black), and it resizes the
   desk to the window but never above 3.0 megapixels, keeping the window's aspect ratio (the browser scales
   the picture up).
6. **End.** A desk ends:
   - when its owner presses End;
   - when an admin presses End;
   - after the idle time (no KasmVNC connection for that long; the current setting applies to running desks);
   - when its owner signs out;
   - when the VM exits.

   desks kills the VM and removes its jail, tap and swap file, and only then frees the slot. Nothing of a
   desk survives it.

### The warm snapshot

The snapshot is built by desks on the node, because it is CPU-specific. This happens at the first start
and whenever `GUEST_TAG`, `DESK_VCPUS` or `DESK_MEMORY_MIB` changes (a snapshot keeps its vCPU count and
memory size), and takes about 2 minutes:

1. Pull the guest artifact (`registry.DOMAIN/tempdesk/guest:<tag>`: kernel and rootfs, each blob's sha256
   checked).
2. Cold-boot it in a jail.
3. Wait for the panel, the browser, the agent app's window and KasmVNC, then let the guest settle for 60 s.
4. Drop the guest's caches, pause, take a full snapshot, and punch out the zero pages.

```mermaid
flowchart LR
    subgraph build["Admin's machine"]
        src["guest/<br/>kernel, rootfs, look"] -->|"guest-push.sh"| art["OCI artifact<br/>vmlinux, rootfs.ext4.zst"]
        dsrc["desks/"] -->|"build.sh"| img["desks image"]
    end
    art -->|"push"| zot[("registry.DOMAIN")]
    img -->|"push"| zot
    zot -->|"GUEST_TAG, sha256 checked"| pull
    subgraph node["Node: desks at start"]
        pull["pull guest"] --> boot["cold boot<br/>in a jail"] --> wait["wait for panel, browser,<br/>agent window, KasmVNC"] --> settle["settle 60 s,<br/>drop caches"] --> snapshot[("vm.snap + vm.mem<br/>zero pages punched")]
    end
    snapshot -->|"MAP_PRIVATE,<br/>shared page cache"| d1["desk 1"]
    snapshot --> d2["desk 2"]
    snapshot --> d3["desk 3"]
```

### Networking of the desks (nftables in the desks pod)

| From | Allowed |
|---|---|
| normal desk | the internet through NAT, and the LLM gateway's ClusterIP. No private, shared, link-local or multicast range: not other desks, the node, the cluster, the WireGuard or the host's networks |
| private desk | TCP only to Tor's TransPort and DNS only to Tor's DNSPort (both redirected in the pod), and the LLM gateway. Nothing else: no UDP, no ICMP |
| every desk | only its own source address on its own tap; no IPv6; nothing to the pod itself except the Tor ports for private desks |

```mermaid
flowchart LR
    subgraph pod["desks pod network namespace"]
        n["normal desk<br/>tap tdnN, 10.200.N.2"]
        p["private desk<br/>tap tdpN, 10.200.N.2"]
        fw{{"nftables<br/>source must match the tap<br/>no IPv6"}}
        tor["tor container<br/>TransPort 9040<br/>DNSPort 5353<br/>IsolateClientAddr"]
        nat["NAT via the pod's eth0"]
    end
    llm["LLM gateway ClusterIP :80"]
    net(["Internet<br/>(public addresses only)"])
    tornet(["Tor network"])
    blocked["Dropped: other desks, node, pods,<br/>services, WireGuard, host networks,<br/>UDP and ICMP from private desks"]

    n --> fw
    p --> fw
    fw -->|"normal: any public address"| nat --> net
    fw -->|"private: TCP redirected"| tor
    fw -->|"private: DNS redirected"| tor
    tor --> tornet
    fw -->|"both kinds"| llm
    fw -.-x blocked
```

Tor runs in the desks pod rather than in its own pod, because TransPort learns a connection's destination
from conntrack, which only works in Tor's own network namespace. It uses `IsolateClientAddr`, so each desk
gets its own circuits.

### Privileges

- The desks pod is **not privileged**. `/dev/kvm` and `/dev/net/tun` come from the stock
  `squat/generic-device-plugin`.
- The container adds `NET_ADMIN` (taps, nftables) and what the jailer needs to build a chroot: `SYS_ADMIN`,
  `SYS_CHROOT`, `MKNOD`, `SETUID`, `SETGID`, `CHOWN`, `DAC_OVERRIDE`, `FOWNER` and `KILL`.
- Its seccomp profile is `Unconfined`, because the runtime's default profile refuses `pivot_root`. Each
  Firecracker process installs its own, much narrower filter.
- KasmVNC in the guest has no password and is reachable only from the pod's network namespace.
- State actions (POST) need a custom header and a same-origin request.

### The session page

The desk fills the browser tab. The mouse's back and forward buttons act inside the desk, and closing or
reloading the tab asks for confirmation first. The tab's own back and forward do nothing.

## The guest

One image for every desk: [guest/](../guest/), built by `desks/guest-push.sh` into an OCI artifact.

| Part | What |
|---|---|
| Kernel | Linux 6.18 longterm with Firecracker's CI config plus [guest/kernel/tempdesk.config](../guest/kernel/tempdesk.config): zswap with zstd, dm-crypt |
| Root | Debian 13, read-only. `overlay-init` puts a tmpfs overlay over it, so every write (home, /etc, /tmp) is RAM and is gone when the desk ends |
| Desktop | KasmVNC (X server and web client, port 6901) and XFCE with an XP-like look (the GPL B00merang Luna theme, a free Tahoma-metric font, our wallpaper and logo) |
| Browsers | Firefox ESR is the person's browser: the default, open at session start, driven by the agent through computer use when the person should see a page or a bot check needs it. Brave is the agent browser (below) and is in the start menu. Both have uBlock Origin from the image, DuckDuckGo search, and memory-saving settings; Brave draws WebGL in software (SwiftShader), because without WebGL Cloudflare refused it more often. Firefox skips its Local Network Access checks for Cloudflare's domains only: on private desks its prompt during Cloudflare checks left them looping |
| Office and media | LibreOffice Writer, Calc and Impress; pandoc; ffmpeg |
| Agent | Interpreter Workstation (Open Interpreter's desktop app), open in the snapshot, with its Linux computer-use driver; its renderer and main bundles are rebuilt from the release's source with tempdesk's patches ([guest/oiw/](../guest/oiw/)) |
| Research tools | Python with venv and pip; Node.js 24 with npm; ExifTool, c2patool, subfinder and uv from pinned, checksum-verified downloads ([versions.env](../guest/versions.env)); yt-dlp, maigret, sherlock, trafilatura and mcp-server-fetch installed with uv at fixed versions into `/opt/tempdesk-tools`. When a site change breaks one (yt-dlp first), the agent installs the current release into its home with the osint-tools skill |
| Skills | in `~/.openinterpreter/skills/` ([guest/rootfs/files/home/desk/.openinterpreter/skills/](../guest/rootfs/files/home/desk/.openinterpreter/skills/)): `osint-investigation` (method, ethics, case folders, evidence ledger) and one `osint-*` skill per source family (web search and pages, archives, social media, YouTube, news, domains and IPs, companies and records, academic literature, media forensics, geolocation, aircraft and ships), `osint-tor` (what blocks Tor exits, onion mirrors, archived copies), `osint-tools`, `software-python`, `ui-design`, and `desk-browsers` (which browser and tool for which job; full flows for computer use in Firefox, the agent browser and `read_page`, with `cu_state.py`, which cuts a computer-use state of 2,000-7,000 tokens to its page controls). Each has a SKILL.md, standard-library scripts and worked examples; every script was run directly and from a private desk over Tor |
| MCP servers | `tempdesk-browser` ([guest/agent-tools](../guest/agent-tools/)): `web_search` over many engines at once, `read_page` and `browser_*` tools in the agent browser, a Brave window of its own on the desk's screen driven by nodriver, with `@playwright/mcp` on Patchright (no `Runtime.enable`) for clicks and typing. `read_page` runs its scripts in an isolated world of the page and clicks checkboxes with the X pointer; a page that stays on a check comes back blocked, with the other routes to its text. `tempdesk-osint` ([tempdesk-osint-mcp](../guest/rootfs/files/usr/local/bin/tempdesk-osint-mcp)): every OSINT script as a tool; `fetch` ([tempdesk-fetch-mcp](../guest/rootfs/files/usr/local/bin/tempdesk-fetch-mcp)): a page as markdown; `time` and `markitdown`. All in `mcpServers` of the app's [config.json](../guest/rootfs/files/home/desk/.config/Interpreter/config.json): the app starts its runtime with `mcp_servers={}` and runs MCP servers itself |
| Agent instructions | the app's custom instructions (in [config.json](../guest/rootfs/files/home/desk/.config/Interpreter/config.json)) describe the desk, its users and how to work (unattended until the task is done or every route has failed, one folder per task on the desktop, passive research, nothing that identifies the person or the desk in requests, cite sources, plain language); the longer [desk guide](../guest/rootfs/files/usr/share/tempdesk/agent/desk-guide.md) lists what is installed, the network, and the reference material |
| LLM endpoint | `tempdesk-llm-proxy` on 127.0.0.1:8781. For every request it reads the URL, model and key that arrived through MMDS, so the key is never in the snapshot and the app needs no restart |

**The agent works without approval prompts.** Computer use, browser control, shell and files are all
allowed, because the desk is throwaway. Every MCP server in config.json has
`"defaultToolsApprovalMode": "auto"`: without it the app asks the person before each MCP tool call. A wrapper around the computer-use driver
([guest/cua-driver/cua-driver-wrapper](../guest/cua-driver/cua-driver-wrapper)) bridges the app's
macOS-shaped expectations to the Linux driver. The browsers build accessibility trees, so the agent can
act on a page's elements. xfwm4's compositor is on, so screenshots of covered windows are not black.

**No phone-home.** A desk makes no network connection unless someone uses it:

- KasmVNC does no STUN lookup and offers no UDP/WebRTC.
- Brave, Firefox, LibreOffice and the agent app have their telemetry, update checks, safe-browsing lists,
  remote settings, sponsored content and similar background services turned off by policy. Hosts that
  can't be turned off are blocked in `/etc/hosts`.
- uBlock Origin's filter lists are those of the image build.
- apt and other maintenance timers are masked, and there is no NTP client: the identity agent sets the
  clock after each restore.

**Swap.** Each desk has a 7 GiB swap file of its own, preallocated on the root VM's disk:

- It is attached as `/dev/vdb` and opened after the restore with dm-crypt (aes-xts, a 512-bit random key
  read after the RNG was reseeded), with zswap in front of it.
- Each desk's key exists only in that desk's RAM, so the disk only ever holds ciphertext.
- The file is deleted when the desk ends.

## LLM gateway

| Item | Value |
|---|---|
| URL for desks | `http://llm.llm.svc.cluster.local/v1` (OpenAI API). Guests have no cluster DNS, so desks passes them its ClusterIP |
| Upstream | `LLM_UPSTREAM_URL` with `LLM_UPSTREAM_KEY` (Secret `llm/llm-upstream`); every request's model is set to `LLM_MODEL` |
| Auth | `Authorization: Bearer <key>`. Keys are in the Secret `llm/llm-user-keys` (`<username>: <key>`), written by desks (RBAC: that one Secret). The client id goes upstream as `x-tempdesk-user` |
| Request size | up to 16 MiB: the agent sends screenshots and tool definitions in every request |
| Limits | per user per rolling hour: input not cached 21,600,000; cached input 540,000,000; output 1,080,000 tokens. Above a limit the gateway answers **429** until the window allows again. A request is charged its tokens from the response, so the one that crosses a limit completes and the next one is refused. Change them in [platform/values/tempdesk-llm.yaml.gotmpl](../platform/values/tempdesk-llm.yaml.gotmpl) |
| Metrics | VictoriaMetrics scrapes the gateway's `gen_ai_*` sums and counts every 30 s ([Metrics](#metrics)); the token series are labelled by `tempdesk_user` and `gen_ai_token_type` (`input` including cached, `cached_input`, `output`, ...). Grafana's dashboard and the desks app's usage panel use the same queries |


```mermaid
sequenceDiagram
    autonumber
    participant App as Agent app (in the desk)
    participant Px as tempdesk-llm-proxy 127.0.0.1:8781
    participant GW as LLM gateway (Envoy AI Gateway)
    participant RL as Rate limit + Redis
    participant Up as LLM upstream
    participant VM as VictoriaMetrics
    participant UI as Usage panel, Grafana

    App->>Px: POST /v1/... (placeholder key)
    Px->>Px: read /run/tempdesk/llm.env (URL, model, key from MMDS)
    Px->>GW: same request, real key, model = LLM_MODEL
    GW->>GW: API key -> username (llm/llm-user-keys), set x-tempdesk-user
    GW->>RL: user over an hourly limit?
    alt over a limit
        RL-->>GW: yes
        GW-->>App: 429, retry after the window allows
    else within the limits
        GW->>Up: request with the upstream key
        Up-->>GW: response with token usage
        GW->>RL: charge input, cached input and output tokens
        GW-->>App: response
    end
    VM->>GW: scrape gen_ai token metrics every 30 s
    UI->>VM: tokens per user, rolling hour
```

## Metrics

VictoriaMetrics keeps every series at one resolution, a sample every 30 s (`dedup.minScrapeInterval`), for
**90 days** ([platform/values/vmsingle.yaml](../platform/values/vmsingle.yaml)). Everything is measured from
outside the desks: the guest runs nothing for it.

| Job | Source | What |
|---|---|---|
| `llm-gateway` | the AI Gateway's extproc sidecar | tokens per user and type, request latency (`gen_ai_*`, sums and counts, no histogram buckets) |
| `desks` | desks' `/metrics` on port 9090 (not in its Service) | desks open per person (`tempdesk_desk{owner,slot,kind,state}`), starts, refusals and ends by reason, time to ready; per desk: CPU of its Firecracker process (total and guest vCPU time), host memory (own pages, shared snapshot pages), network bytes on its tap; and from Firecracker's balloon statistics the guest's memory, page cache (which holds the desk's RAM files), swap in/out, page faults and OOM kills |
| `wg-portal` | wg-portal's `:8787` on the node, every 60 s | bytes and last handshake of every WireGuard device, labelled with its `user` |
| `authentik` | authentik server and worker, port 9300 | request durations, flows, tasks (no logins: those are below) |
| `envoy` | both Envoy proxies, port 19001 | requests, 5xx and response time per backend, open connections |
| `cadvisor` | the kubelet | CPU, memory and OOM kills per container, network per pod, the node's memory and its eth0 and `wg-tempdesk` traffic |

Logins are not metrics: Grafana reads them from authentik's event log (`authentik_events_event`) through a
second data source with the role `grafana_events`, which may read only the columns `created`, `action`,
`user` and `context` of that table ([platform/install.sh](../platform/install.sh)). authentik keeps events
for 365 days (its *event retention* setting).

Dashboards ([platform/grafana/](../platform/grafana/)): *LLM tokens per user per hour*, *Desks* (people,
slots, admissions and each desk's resources), *VPN* (devices and traffic per person), *Logins per person*,
*Platform* (node, pods, Envoy, authentik).

Not measurable from outside: how full a desk's swap is (the file is preallocated and encrypted) and how much
of its RAM file system is used apart from the page cache.

The balloon statistics need a snapshot built with them (`stats_polling_interval_s`, 10 s): a snapshot keeps the
setting, and it can't be turned on after a restore. **They don't work yet** (Firecracker 1.19, guest 6.18.68):
the guest negotiates the statistics queue, but Firecracker never receives its first statistics buffer, even
in the cold-booted builder, so it never asks again (no interrupts on the guest's `virtio0`) and
`GET /balloon/statistics` has only the balloon's size. The `tempdesk_desk_guest_*` series stay empty and
desks logs this once. The same guest also does not accept free page reporting (feature bit 5 is off).

## Memory and disk

The root VM has 16 GiB of RAM:

- **Talos, Kubernetes and the platform** use about 3.5 GiB, which leaves about 12.4 GiB available with no
  desk running.
- **2 desks of 5 GiB.** A desk's RAM is a cap that only grows as the guest writes: an idle desk shares
  most pages with the snapshot. Next to Firefox and the agent app, a working desk runs the agent's MCP
  servers (about 0.5 GiB, started in the snapshot) and, while the agent browses, a Brave for the
  agent with its Playwright (Patchright) sidecar (about 0.7–0.9 GiB): about 3.5–4 GiB in use.
- **Worst case:** two desks with every page written take 10 GiB, and the node still has about 2.4 GiB
  free. Admission keeps the 768 MiB reserve on top of that.
- **Alternative sizing:** `SLOTS=3` with `DESK_MEMORY_MIB=3584` gives three smaller desks, which swap
  while the agent browser runs.


```mermaid
flowchart LR
    subgraph ram["Root VM RAM: 16 GiB"]
        direction TB
        plat["Talos, Kubernetes, platform<br/>about 3.5 GiB"]
        d1["desk 1: cap 5 GiB"]
        d2["desk 2: cap 5 GiB"]
        res["free in the worst case<br/>about 2.4 GiB (admission keeps 768 MiB)"]
        shared[("snapshot pages,<br/>shared page cache")]
        shared -.-> d1 & d2
    end
    subgraph disk["Root VM disk: 70 GiB"]
        direction TB
        eph["EPHEMERAL 24 GiB<br/>images, logs"]
        lp["local-path-provisioner: the rest<br/>PVCs, tempdesk-data/, tempdesk-swap/"]
        sw1["desk 1 swap 7 GiB<br/>(ciphertext)"]
        sw2["desk 2 swap 7 GiB"]
        lp --- sw1 & sw2
    end
    d1 -.->|"zswap, then dm-crypt"| sw1
    d2 -.-> sw2
```

The root VM's disk is 70 GiB:

| Volume | Size | Holds |
|---|---|---|
| EPHEMERAL | 24 GiB | containerd images, pod logs |
| `local-path-provisioner` | the rest (about 45 GB) | PVCs: registry, authentik's database, wg-portal, VictoriaMetrics; the desks' data (`tempdesk-data/`: guest artifacts, the warm snapshot, jails, settings) and swap files (`tempdesk-swap/`, 7 GiB each) |

Growing the disk grows the second volume ([operations.md](operations.md#grow-the-root-vms-disk)).

## Settings

| Where | What |
|---|---|
| `config.env` ([example](../config.env.example)) | domain, Cloudflare token, WireGuard endpoint, LLM upstream, first admin, time zone, test accounts |
| `tempdesk.env` on the host ([example](../hosting/tempdesk.env.example)) | interfaces and addresses, the VM's disk, CPUs and RAM |
| [desks/deploy/desks.yaml](../desks/deploy/desks.yaml) | `SLOTS` (2), `DESK_MEMORY_MIB` (5120), `DESK_VCPUS` (5), `DESKS_PER_USER` (2), `IDLE_MINUTES` (15, the default; admins change it in the app), `SWAP_MIB` (7168), `DISK_RESERVE_MIB` (2048) |
| [platform/values/tempdesk-llm.yaml.gotmpl](../platform/values/tempdesk-llm.yaml.gotmpl) | LLM token limits |
| [platform/values/wg-portal.yaml.gotmpl](../platform/values/wg-portal.yaml.gotmpl) | WireGuard devices per person (`limit_additional_user_peers`: 2, so 3 in total) |

Generated secrets live in `DEPLOYMENT_DIR/platform.env`, which is never committed.
