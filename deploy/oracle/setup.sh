#!/usr/bin/env bash
# One-time preparation of a fresh Oracle Cloud Always Free instance
# (VM.Standard.A1.Flex, Ubuntu 22.04/24.04, aarch64) for the deployment in
# deploy/oracle/docker-compose.yml.
#
#   ssh ubuntu@<public-ip>
#   sudo bash deploy/oracle/setup.sh
#
# Three steps, in this order, because the order matters:
#   1. open tcp/80 and tcp/443 in the host firewall, and persist the rules
#   2. install Docker Engine + the compose plugin from Docker's apt repo
#   3. add a swapfile if the instance has none
#
# What this CANNOT do: add the ingress rules to the VCN subnet's security list.
# That is an Oracle-side setting, it is not visible from inside the instance,
# and it is the single most common reason a correctly configured box is
# unreachable. DEPLOY.md, Option 3, step 2.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "run this with sudo:  sudo bash $0" >&2
  exit 1
fi

# shellcheck disable=SC1091
. /etc/os-release
echo "==> $PRETTY_NAME on $(uname -m)"

# --- 1. Host firewall --------------------------------------------------------
# Oracle's own Ubuntu images ship an iptables ruleset whose INPUT chain ends in
#   -A INPUT -j REJECT --reject-with icmp-host-prohibited
# with an explicit ACCEPT for SSH and almost nothing else. Traffic to a
# published Docker port is DNAT'd and traverses FORWARD rather than INPUT, so it
# usually survives that REJECT — but anything run directly on the host would
# not, and betting a demo on that distinction is not worth it.
echo "==> opening tcp/80 and tcp/443 in the host firewall"
for port in 80 443; do
  if iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null; then
    echo "    tcp/$port already allowed"
  else
    iptables -I INPUT -p tcp --dport "$port" -j ACCEPT
    echo "    tcp/$port allowed"
  fi
done

# Persist, or the rules vanish on the next reboot. Oracle's images already have
# iptables-persistent; install it non-interactively if this one does not.
if ! command -v netfilter-persistent >/dev/null 2>&1; then
  echo "==> installing iptables-persistent"
  DEBIAN_FRONTEND=noninteractive apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq iptables-persistent
fi
netfilter-persistent save
echo "==> firewall rules saved"

# --- 2. Docker Engine --------------------------------------------------------
# Installed AFTER the firewall edits on purpose. The daemon inserts its own
# jumps at the head of the FORWARD chain when it starts; reloading the saved
# rules afterwards can push Oracle's FORWARD REJECT back above them, which
# silently breaks all container networking. If you ever edit iptables again,
# `systemctl restart docker` afterwards.
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  echo "==> docker already present: $(docker --version)"
else
  echo "==> installing Docker Engine and the compose plugin"
  DEBIAN_FRONTEND=noninteractive apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ca-certificates curl gnupg
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/${ID}/gpg" -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  cat >/etc/apt/sources.list.d/docker.list <<EOF
deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/${ID} ${VERSION_CODENAME} stable
EOF
  DEBIAN_FRONTEND=noninteractive apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
    docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
  echo "==> installed $(docker --version)"
fi

# Drive docker without sudo from the next login onwards.
TARGET_USER="${SUDO_USER:-ubuntu}"
if id "$TARGET_USER" >/dev/null 2>&1; then
  usermod -aG docker "$TARGET_USER"
  echo "==> added $TARGET_USER to the docker group — log out and back in for it"
fi

# --- 3. Swap -----------------------------------------------------------------
# Oracle's images ship without any. The peaks are the pip install of ortools
# and scipy and the Vite build of the SPA, both during `up --build`; 2 GB of
# swap is cheap insurance against a build that dies at 90%.
if [ "$(swapon --show --noheadings 2>/dev/null | wc -l)" -eq 0 ]; then
  echo "==> creating a 2G swapfile"
  fallocate -l 2G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab
else
  echo "==> swap already configured, leaving it alone"
fi

cat <<'DONE'

==> host is ready.

Next, and none of it can be done from in here:
  1. OCI console -> Networking -> Virtual Cloud Networks -> your VCN -> the
     public subnet -> its security list -> Add Ingress Rules:
        source 0.0.0.0/0, IP protocol TCP, destination port 80
        source 0.0.0.0/0, IP protocol TCP, destination port 443
     Skipping this is the usual reason nothing answers on the public IP.
  2. cp deploy/oracle/.env.example deploy/oracle/.env  and fill in
     JWT_SECRET_KEY (compose will refuse to start without it).
  3. docker compose -f deploy/oracle/docker-compose.yml up -d --build
     The first build takes 10-20 minutes on two OCPUs.
DONE
