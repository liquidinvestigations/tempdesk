# desks/deploy

The Kubernetes manifests of [desks](../), applied with kustomize by [apply.sh](apply.sh), which fills in
the `__PLACEHOLDERS__` from `config.env`, the desks image tag and the guest tag.
[desks.yaml](desks.yaml) is the desks pod (the desks and tor containers, sizes and limits as environment
variables). [device-plugin.yaml](device-plugin.yaml) gives the pod `/dev/kvm` and `/dev/net/tun` without
making it privileged. The namespace, ServiceAccount, RBAC and proxy Secret come from
[platform/](../../platform/).
