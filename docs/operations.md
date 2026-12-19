# Operations

Technical tasks for whoever runs the installation. People and desks are managed in the apps
([admin-manual.md](admin-manual.md)). All commands run from the repository root, on a machine connected to
the tempdesk WireGuard, with:

```sh
set -a; . ./config.env; set +a; D=$PWD/$DEPLOYMENT_DIR
export KUBECONFIG=$D/kubeconfig TALOSCONFIG=$D/talosconfig
```

## Change settings or upgrade the platform

Edit `config.env` or a file under [platform/](../platform/), then run `platform/install.sh` again. It
keeps existing secrets and applies only what changed. One release alone:

```sh
helmfile -f platform/helmfile.yaml -l name=tempdesk-llm sync
```

Chart versions are pinned in [platform/helmfile.yaml](../platform/helmfile.yaml), and image versions in
the values files.

## Update the desks service or the guest

```sh
desks/build.sh && desks/deploy/apply.sh          # desks: image d-<commit>
desks/guest-push.sh && desks/deploy/apply.sh     # guest: artifact g<commit of guest/>
```

- `apply.sh` deploys the desks image of the current commit with the guest artifact of the last commit
  that changed `guest/`.
- **Restarting desks ends the running desks.**
- With a new guest, desks builds a new snapshot at start (about 2 minutes). It removes the old snapshot
  once the new one is ready.

Desk sizes, slots and limits are environment variables in
[desks/deploy/desks.yaml](../desks/deploy/desks.yaml) ([architecture.md](architecture.md#settings)).

## Look inside

```sh
kubectl -n desks exec deploy/desks -c desks -- desks list            # slots, desks, memory, disk
kubectl -n desks exec deploy/desks -c desks -- desks exec <id> 'tempdesk-mem'   # a root command in a desk
kubectl -n desks logs deploy/desks -c desks                          # starts, ends, admissions, snapshot
kubectl -n desks logs deploy/desks -c tor                            # the Tor gateway
kubectl get pods -A
```

`desks exec` types the command into the desk's serial console as root. Use it for diagnosis only: the
desk belongs to its owner.

## The host

```sh
ssh HOST 'systemctl status tempdesk-root-vm'                    # QEMU
ssh HOST 'sudo tail -f /var/log/tempdesk/root-vm-serial.log'    # Talos console
ssh HOST 'sudo systemctl restart tempdesk-root-vm'              # ACPI power-down (about 25 s), then boot
ssh HOST 'sudo nft list table inet tempdesk'                    # forwarding rules and counters
```

- To change the host settings, edit `$D/host-tempdesk.env` and run `install-host.sh` with it again (step 2
  of [install.md](install.md)). It re-applies the rules in place and never restarts a running VM.
- QEMU keeps every page of the root VM that has been touched, so plan for the full 16 GiB on the host.
- Talos configuration changes go through `talosctl patch mc` or `talosctl apply-config`.
  `platform/install.sh` saves the running config back to `$D/controlplane.yaml`.

## Grow the root VM's disk

```sh
ssh HOST 'sudo lvextend -L +20G <vg>/tempdesk-root'
# tell QEMU the new size in bytes (drive id "root")
ssh HOST 'printf "{\"execute\":\"qmp_capabilities\"}\n{\"execute\":\"block_resize\",\"arguments\":{\"device\":\"root\",\"size\":<bytes>}}\n" | sudo socat - UNIX-CONNECT:/run/tempdesk/qmp.sock'
talosctl reboot --wait            # Talos grows its volumes at boot
talosctl get discoveredvolumes
```

The new space goes to the last partition, the `local-path-provisioner` volume, which holds the PVCs and
the desks' swap files. The reboot interrupts the platform and the desks for about two minutes.

## Secrets

- The generated secrets are in `$D/platform.env`. To rotate one, change or delete its line, run
  `platform/install.sh` again, then restart what uses it. For `DESKS_PROXY_SECRET`, that is
  `kubectl -n desks rollout restart deploy/desks`.
- The Cloudflare token and the LLM key are in `config.env`.
- Break-glass accounts:

  | Account | Use |
  |---|---|
  | authentik `akadmin` | `AUTHENTIK_BOOTSTRAP_PASSWORD`; API token `AUTHENTIK_BOOTSTRAP_TOKEN` |
  | wg-portal `admin` | `WGP_ADMIN_PASSWORD`; REST API token `WGP_ADMIN_API_TOKEN` |
  | Grafana `admin` | `GRAFANA_ADMIN_PASSWORD`; the form is at `https://usage.DOMAIN/login?disableAutoLogin` |

## Tests

```sh
tmp/pw-venv/bin/python platform/test/acceptance.py [login invite desks vpn usage]
```

Run `cd desks && go test ./...` for the desks rules. The tests also run in `desks/build.sh`.

To test the 429 without touching the real limits, enable a rule that gives the client `ratelimit-test`
(key `LLM_RATELIMIT_TEST_KEY`) 20 output tokens per hour:

```sh
helmfile -f platform/helmfile.yaml -l name=tempdesk-llm sync --set testRule.enabled=true
# two requests with that key to http://llm.llm.svc.cluster.local/v1/chat/completions: 200, then 429
helmfile -f platform/helmfile.yaml -l name=tempdesk-llm sync
```

## Remove tempdesk

```sh
ssh HOST 'sudo systemctl disable --now tempdesk-root-vm tempdesk-net'
ssh HOST 'sudo lvremove -y <vg>/tempdesk-root'                  # deletes the disk and all data
ssh HOST 'sudo rm -rf /etc/tempdesk /var/lib/tempdesk /var/log/tempdesk /usr/local/libexec/tempdesk \
  /etc/systemd/system/tempdesk-*.service /etc/logrotate.d/tempdesk /etc/sysctl.d/60-tempdesk.conf'
```

Then delete the DNS records `DOMAIN` and `*.DOMAIN` in Cloudflare.
