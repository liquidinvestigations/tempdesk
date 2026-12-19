# Install

From an empty Linux host to a working tempdesk. You run commands in two places:

- **the host**, which runs the root VM;
- **your machine**, a Linux workstation with this repository, which builds the images and installs the platform.

Every step can be run again.

## What you need

| | |
|---|---|
| Host | Linux (Debian or Ubuntu) with KVM: `/dev/kvm`, and nested virtualization enabled (`kvm_intel nested=1` or `kvm_amd nested=1`). If the host is itself a VM, it needs nested virtualization from its hypervisor. 8 CPU threads and 16 GiB of RAM for the root VM, and an LVM volume group with 70 GiB free |
| Network | a public IPv4 address on the host and one UDP port for WireGuard. For the admin APIs (Talos 50000, Kubernetes 6443): a private network between your machine and the host (a VPN or LAN), or an SSH tunnel |
| Domain | a domain in a Cloudflare zone, and an API token with **Zone:Read** and **DNS:Edit** on that zone |
| LLM | an OpenAI-compatible endpoint (for example vLLM) with an API key and a model that accepts images. The root VM must reach it |
| Your machine | `git`, `kubectl`, `helm` (v3.17+ or v4), `helmfile` (v1), `talosctl` v1.14.8, `oras`, `podman` (rootless), `jq`, `curl`, `openssl`, `zstd`, `xorriso`, `python3` with `bcrypt`, `ssh`, `rsync`, and the `wg-quick` tool or another WireGuard client. Tools in `tmp/bin/` of the repo are found first |

## 1. Settings

```sh
cp config.env.example config.env        # gitignored
$EDITOR config.env
```

[config.env.example](../config.env.example) explains each value:

- `DOMAIN`, `CLOUDFLARE_API_TOKEN`, `WG_ENDPOINT` (the host's public address and the WireGuard port);
- `LLM_UPSTREAM_URL`, `LLM_UPSTREAM_KEY`, `LLM_MODEL`;
- `FIRST_ADMIN` (the first admin's username), `DEPLOYMENT_DIR` (where kubeconfig, talosconfig and the
  generated secrets are kept, gitignored), `TZ` and `TEST_USERS`.

Load it into your shell for the commands below:

```sh
set -a; . ./config.env; set +a; D=$PWD/$DEPLOYMENT_DIR; mkdir -p $D && chmod 700 $D
```

## 2. The host

Fill in the host settings: [hosting/tempdesk.env.example](../hosting/tempdesk.env.example) lists the
public interface and address, the WireGuard port, the admin network, and the volume group for the disk.

```sh
cp hosting/tempdesk.env.example $D/host-tempdesk.env && $EDITOR $D/host-tempdesk.env
rsync -a hosting/ HOST:tempdesk-host/ && scp $D/host-tempdesk.env HOST:tempdesk-host/tempdesk.env
ssh HOST 'cd tempdesk-host && sudo sh install-host.sh tempdesk.env'
ssh HOST 'sudo sh tempdesk-host/fetch-talos-image.sh --write'
```

- `install-host.sh` installs QEMU, the bridge, the nftables table `inet tempdesk` and two systemd units
  (`tempdesk-net`, `tempdesk-root-vm`). It changes no other firewall or service on the host.
- `fetch-talos-image.sh` downloads the Talos v1.14.8 nocloud image, checks it against the release
  checksums, and with `--write` creates the logical volume and writes the image to it.

## 3. The root VM (Talos)

Create the cluster secrets and the machine config. `ADMIN` is the address you reach the host's
forwarded APIs on: `TD_ADMIN_ADDR`, or `127.0.0.1` with an SSH tunnel (`ssh -L 50000:10.123.0.2:50000
-L 6443:10.123.0.2:6443 HOST`).

```sh
ADMIN=10.0.0.1                           # TD_ADMIN_ADDR of host-tempdesk.env
talosctl gen secrets -o $D/secrets.yaml
talosctl gen config tempdesk https://10.123.0.2:6443 --with-secrets $D/secrets.yaml \
  --config-patch @talos/patch-node.yaml \
  --config-patch @talos/patch-schedulable-cp-1.yaml --config-patch @talos/patch-schedulable-cp-2.yaml \
  --config-patch @talos/patch-node-ip.yaml --config-patch @talos/patch-firewall.yaml \
  --additional-sans 10.123.0.2,$ADMIN,10.77.0.1,127.0.0.1,tempdesk-root \
  --output-types controlplane,talosconfig -o $D
chmod 600 $D/*
talosctl --talosconfig $D/talosconfig config endpoint $ADMIN
talosctl --talosconfig $D/talosconfig config node 10.123.0.2
hosting/make-seed.sh $D/host-tempdesk.env $D/controlplane.yaml $D/seed.iso
scp $D/seed.iso HOST:seed.iso
ssh HOST 'sudo install -m 600 seed.iso /var/lib/tempdesk/seed.iso && rm seed.iso && sudo systemctl start tempdesk-root-vm'
```

The seed ISO carries the machine config and the VM's static address. Talos reads it only at the first
boot. Then bootstrap Kubernetes and fetch the kubeconfig:

```sh
export TALOSCONFIG=$D/talosconfig
talosctl bootstrap                       # Talos answers about 15 s after the VM starts
talosctl health --wait-timeout 10m
talosctl kubeconfig $D/kubeconfig --force
sed -i "s#server: https://10.123.0.2:6443#server: https://$ADMIN:6443#" $D/kubeconfig
KUBECONFIG=$D/kubeconfig kubectl get nodes
```

## 4. The platform

```sh
platform/install.sh
```

It stops at the first problem and says what is wrong. In order, it:

1. checks `config.env` and the tools;
2. generates the missing secrets into `$D/platform.env` (mode 600; existing values are kept);
3. checks, **from inside the root VM**, that the Cloudflare token can read the zone of `DOMAIN` and edit
   its records (it creates and deletes a TXT record), and that the LLM endpoint answers with the key and
   serves `LLM_MODEL`;
4. sets the DNS records `DOMAIN` and `*.DOMAIN` to 10.77.0.1;
5. installs every component with helmfile;
6. gives the node the registry credentials;
7. creates the WireGuard interface and **your** WireGuard config, `$D/wg-admin.conf`;
8. creates the first admin, and prints a one-time link to set their password and authenticator.

Connect your machine to the tempdesk WireGuard: everything after this goes through it.

```sh
sudo cp $D/wg-admin.conf /etc/wireguard/tempdesk.conf && sudo wg-quick up tempdesk
```

## 5. The desks

Build the guest image and the desks service, push both to the registry, and deploy:

```sh
guest/fetch.sh            # pinned downloads, each checked against its sha256 (guest/versions.env)
desks/guest-push.sh       # kernel + computer-use driver + rootfs, about 25 min the first time
desks/build.sh            # the desks image (go vet and the tests run inside the build)
desks/deploy/apply.sh
```

desks pulls the guest and builds its warm snapshot on the node (about 2 minutes). The board shows a
notice until it is ready. Check progress with:

```sh
kubectl -n desks logs deploy/desks -c desks -f
```

## 6. The first admin

Send the first admin two things over a channel you trust:

- a WireGuard config: create a peer for them in wg-portal, as in
  [admin-manual.md](admin-manual.md#invite-a-person), or give them `$D/wg-admin.conf` if they are you;
- the recovery link that `install.sh` printed. It is valid for 7 days, and a new run of `install.sh`
  prints a new one while the account has no password.

They open the link over WireGuard, set a password and the authenticator app, and land on the homepage.
From then on they invite everyone else ([admin-manual.md](admin-manual.md)).

## 7. Check (optional)

With `TEST_USERS=1`, `install.sh` also creates the accounts `test-admin` and `test-user`, with a known
password and TOTP secret in `platform.env`. The acceptance test logs in as them over WireGuard. It
covers login, invitation and enrollment, the desks headers, wg-portal devices and Grafana:

```sh
python3 -m venv tmp/pw-venv && tmp/pw-venv/bin/pip install playwright pyotp
tmp/pw-venv/bin/python platform/test/acceptance.py
```

It needs Chromium (`CHROMIUM=/usr/bin/chromium` by default), and it deletes the users and peers it creates.
