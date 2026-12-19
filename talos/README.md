# talos

Machine config patches of the root VM, applied by `talosctl gen config`
([docs/install.md](../docs/install.md#3-the-root-vm-talos)):

- [patch-node.yaml](patch-node.yaml): hostname, install disk, and the split of the disk into EPHEMERAL and
  the volume for PVCs and swap;
- [patch-schedulable-cp-1.yaml](patch-schedulable-cp-1.yaml) and
  [patch-schedulable-cp-2.yaml](patch-schedulable-cp-2.yaml): let workloads run on the single control-plane node;
- [patch-node-ip.yaml](patch-node-ip.yaml): pins the node address to the host bridge;
- [patch-firewall.yaml](patch-firewall.yaml): blocks everything except what tempdesk uses.

None of them holds a secret.
