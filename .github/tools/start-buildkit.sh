#!/usr/bin/env bash
# Starts a BuildKit that builds images without privileges and makes it the default builder.
# Meant for the runners of GitHub Actions, which are thrown away after each job.
set -euo pipefail
cd "$(dirname "$0")"

# Ubuntu 24.04 blocks the user namespaces that rootless BuildKit relies on.
sudo sysctl --quiet --write kernel.apparmor_restrict_unprivileged_userns=0

docker compose up --detach buildkitd
docker buildx create --name rootless --driver remote --use docker-container://buildkitd
docker buildx inspect --bootstrap
