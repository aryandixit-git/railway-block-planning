#!/usr/bin/env bash
# Build the single-container image, run it, and publish it on a public
# Cloudflare Quick Tunnel URL.
#
#   bash deploy/serve.sh              # build + run + tunnel
#   bash deploy/serve.sh --no-build   # reuse the existing image (fast restart)
#   bash deploy/serve.sh --local-only # run on http://localhost:7860, no tunnel
#
# Ctrl-C stops the tunnel only; the app container keeps running (see the
# teardown commands printed at the end).
set -euo pipefail

IMAGE=samanvay:local
CONTAINER=samanvay
NETWORK=samanvay-net
PORT=7860

BUILD=1
TUNNEL=1
for arg in "$@"; do
  case "$arg" in
    --no-build)   BUILD=0 ;;
    --local-only) TUNNEL=0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

cd "$(dirname "${BASH_SOURCE[0]}")/.."   # repo root (the Docker build context)

if [ "$BUILD" = 1 ]; then
  echo "==> building $IMAGE (first build takes several minutes)"
  docker build -t "$IMAGE" .
fi

# Shared network so the cloudflared container can reach the app by name without
# depending on host.docker.internal.
docker network inspect "$NETWORK" >/dev/null 2>&1 || docker network create "$NETWORK" >/dev/null

echo "==> starting $CONTAINER on port $PORT"
docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
docker run -d --name "$CONTAINER" --network "$NETWORK" -p "$PORT:$PORT" "$IMAGE" >/dev/null

echo -n "==> waiting for the API to come up (seeding the demo database)"
for _ in $(seq 1 120); do
  if curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
    echo " ok"
    break
  fi
  if [ -z "$(docker ps -q -f name="^${CONTAINER}$")" ]; then
    echo " container exited:"; docker logs "$CONTAINER" | tail -30; exit 1
  fi
  echo -n "."; sleep 2
done

if ! curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
  echo " timed out:"; docker logs "$CONTAINER" | tail -30; exit 1
fi
curl -s "http://127.0.0.1:$PORT/api/health"; echo

echo "==> local:  http://localhost:$PORT   (login planner1 / Demo@12345)"
if [ "$TUNNEL" = 0 ]; then
  echo "==> stop with: docker rm -f $CONTAINER"
  exit 0
fi

echo "==> opening the Cloudflare tunnel — look for the https://<name>.trycloudflare.com line"
echo "==> Ctrl-C ends the tunnel; afterwards stop the app with: docker rm -f $CONTAINER"
if command -v cloudflared >/dev/null 2>&1; then
  # 127.0.0.1 rather than localhost: pins the origin to the interface we just
  # health-checked, instead of leaving it to name resolution order.
  exec cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$PORT"
else
  echo "    (cloudflared not on PATH — using the cloudflare/cloudflared image)"
  exec docker run --rm -it --network "$NETWORK" cloudflare/cloudflared:latest \
    tunnel --no-autoupdate --url "http://$CONTAINER:$PORT"
fi
