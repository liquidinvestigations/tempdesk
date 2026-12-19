# hosting

The host part of tempdesk: the root VM (Talos Linux) runs under QEMU/KVM as a systemd unit on any Linux
host with KVM. [install-host.sh](install-host.sh) installs it from a filled-in copy of
[tempdesk.env.example](tempdesk.env.example):

- [tempdesk-net.sh](tempdesk-net.sh): the bridge, and the nftables table that forwards the WireGuard port
  and the admin APIs to the VM and NATs it out;
- [root-vm.sh](root-vm.sh): the QEMU command line;
- the systemd units and log rotation.

[fetch-talos-image.sh](fetch-talos-image.sh) downloads and checks the Talos image and writes it to the
VM's logical volume. [make-seed.sh](make-seed.sh) builds the NoCloud seed with the machine config.

Steps: [docs/install.md](../docs/install.md#2-the-host). Operating the host:
[docs/operations.md](../docs/operations.md#the-host).
