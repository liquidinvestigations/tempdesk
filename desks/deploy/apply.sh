#!/bin/sh
# Deploys desks to the tempdesk cluster. Usage: desks/deploy/apply.sh [desks image tag]
# The tag defaults to the one desks/build.sh builds for this commit. The guest is the artifact
# desks/guest-push.sh pushes for the last commit that changed guest/. Settings come from config.env.
# The namespace, the ServiceAccount, the RBAC on llm/llm-user-keys and the proxy Secret come with the platform.
set -eu
. "$(dirname "$0")/../../platform/config.sh"
here=$root/desks/deploy
sha=$(git -C "$root" log -1 --format=%h --abbrev=7 -- desks ':!*.md')
dirty=$(git -C "$root" status --porcelain -- desks | grep -q . && echo -dirty || true)
tag=${1:-d-$sha$dirty}
guest=g$(git -C "$root" log -1 --format=%h --abbrev=7 -- guest ':!*.md')
kubectl -n desks create secret generic desks-registry-auth \
  --from-file=auth.json="$D/registry-auth.json" --dry-run=client -o yaml | kubectl apply -f -
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
for f in "$here"/*.yaml; do
	sed -e "s#__REGISTRY__#$REGISTRY#g" -e "s#__DOMAIN__#$DOMAIN#g" -e "s#__TZ__#$TZ#g" \
	    -e "s#__LLM_MODEL__#$LLM_MODEL#g" -e "s#__GUEST_TAG__#$guest#g" "$f" > "$tmp/$(basename "$f")"
done
sed -i "s/newTag: .*/newTag: $tag/" "$tmp/kustomization.yaml"
kubectl apply -k "$tmp"
kubectl -n desks rollout status deploy/desks --timeout=180s
echo "desks $tag with guest $guest"
