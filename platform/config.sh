# Sourced by the tempdesk scripts: loads config.env from the repo root, checks it and exports the settings.
# Sets: root (the repo), D (the deployment directory, absolute), KUBECONFIG, TALOSCONFIG, REGISTRY, PATH
# with tmp/bin first (pinned tools, if fetched there).
root=$(cd "$(dirname "$0")" && git rev-parse --show-toplevel)
[ -f "$root/config.env" ] || { echo "no config.env: copy config.env.example to config.env and fill it in" >&2; exit 1; }
set -a
. "$root/config.env"
set +a
for v in DOMAIN CLOUDFLARE_API_TOKEN WG_ENDPOINT LLM_UPSTREAM_URL LLM_UPSTREAM_KEY LLM_MODEL FIRST_ADMIN DEPLOYMENT_DIR; do
	eval "[ -n \"\${$v:-}\" ]" || { echo "config.env: $v is empty" >&2; exit 1; }
done
case $LLM_UPSTREAM_URL in
http://*|https://*) ;;
*) echo "config.env: LLM_UPSTREAM_URL must start with http:// or https://" >&2; exit 1 ;;
esac
case ${LLM_UPSTREAM_URL#*://} in
*/?*) echo "config.env: LLM_UPSTREAM_URL is scheme://host[:port] only (the API is under /v1)" >&2; exit 1 ;;
esac
LLM_UPSTREAM_URL=${LLM_UPSTREAM_URL%/}
case $WG_ENDPOINT in
*:[0-9]*) ;;
*) echo "config.env: WG_ENDPOINT is host:port" >&2; exit 1 ;;
esac
case $DEPLOYMENT_DIR in /*) D=$DEPLOYMENT_DIR ;; *) D=$root/$DEPLOYMENT_DIR ;; esac
export TZ=${TZ:-UTC} TEST_USERS=${TEST_USERS:-0} LLM_UPSTREAM_URL
export KUBECONFIG=${KUBECONFIG:-$D/kubeconfig}
export TALOSCONFIG=${TALOSCONFIG:-$D/talosconfig}
export REGISTRY=registry.$DOMAIN
PATH=$root/tmp/bin:$PATH
