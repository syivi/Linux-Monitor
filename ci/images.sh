#!/usr/bin/env bash
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]
image="ghcr.io/${GITHUB_REPOSITORY,,}"
platforms=linux/amd64,linux/arm64

verify_index() {
  docker buildx imagetools inspect --raw "$1" | jq -e '
    [.manifests[].platform | select(.os == "linux") | .architecture] | sort == ["amd64","arm64"]'
}

case "$1" in
  test)
    # Catch outdated installation commands after a repository or owner rename.
    for readme in README.md README.zh-CN.md; do
      example=$(grep '^docker run ' "$readme")
      if [[ "$example" != *" $image:latest" ]]; then
        echo "::error file=$readme::Expected the installation command to use $image:latest"
        exit 1
      fi
    done
    if [[ "$(grep '^docker run ' README.md)" != "$(grep '^docker run ' README.zh-CN.md)" ]]; then
      echo "::error::Chinese and English installation commands differ"
      exit 1
    fi
    python3 -B -m unittest discover -s tests -v
    node --check static/app.js
    node --check monitor_api/view.js
    docker compose --env-file .env.example config -q
    docker compose --env-file .env.example -f compose.yaml -f compose.storage.yaml config -q
    systemd-analyze verify systemd/linux-monitor-storage.socket systemd/linux-monitor-storage.service
    for arch in amd64 arm64; do
      docker buildx build --platform "linux/$arch" --load -t "monitor-test:$arch" .
      bash ci/smoke.sh "monitor-test:$arch" "$arch"
    done
    ;;
  publish)
    if [[ "$GITHUB_REF" == refs/heads/main ]]; then
      version=dev
      tags=(-t "$image:dev")
    elif [[ "$GITHUB_REF" =~ ^refs/tags/v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
      version="$GITHUB_REF_NAME"
      tags=(-t "$image:$version" -t "$image:latest")
    else
      echo 'Unsupported release ref' >&2
      exit 1
    fi
    echo "$GHCR_TOKEN" | docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
    unset GHCR_TOKEN
    trap 'docker logout ghcr.io' EXIT
    docker buildx build --platform "$platforms" --push --provenance=false \
      --label "org.opencontainers.image.source=$GITHUB_SERVER_URL/$GITHUB_REPOSITORY" \
      --label "org.opencontainers.image.revision=$GITHUB_SHA" \
      --label "org.opencontainers.image.version=$version" \
      --annotation "index:org.opencontainers.image.description=Self-hosted Linux system dashboard with disk I/O, traffic and latency charts" \
      "${tags[@]}" .
    verify_index "$image:$version"
    if [[ "$version" != dev ]]; then verify_index "$image:latest"; fi
    ;;
  anonymous)
    # A fresh job with no GHCR login or package permissions.
    docker logout ghcr.io
    verify_index "$image:latest"
    for arch in amd64 arm64; do
      docker pull --platform "linux/$arch" "$image:latest"
      bash ci/smoke.sh "$image:latest" "$arch"
    done
    ;;
  *) exit 2 ;;
esac
