#!/bin/sh
# Proposed NetBSD-only lab test. No host NIC, host IP changes, or external peers.
set -eu
[ "$(uname -s)" = NetBSD ] || { echo "Requires NetBSD rump tools" >&2; exit 77; }
for tool in rump_server rump.ifconfig rump.ping rump.halt; do
    command -v "$tool" >/dev/null || exit 77
done
umask 077
lab=$(mktemp -d /tmp/mad-rump.XXXXXXXX)
cd "$lab"
cleanup() {
    ok=yes
    for x in a b; do
        if [ -S "$x" ]; then RUMP_SERVER="unix://$x" rump.halt || ok=no; fi
    done
    if [ "$ok" = yes ]; then
        rm -f ./a ./b ./bus
        cd /
        rmdir "$lab" || echo "Review $lab" >&2
    else
        echo "Inspect surviving fixture in $lab" >&2
        exit 1
    fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
start() {
    export RUMP_SERVER="unix://$1"
    rump_server -lrumpnet -lrumpnet_net -lrumpnet_netinet -lrumpnet_shmif "$RUMP_SERVER"
    rump.ifconfig shmif0 create
    rump.ifconfig shmif0 linkstr ./bus
    rump.ifconfig shmif0 "$2/24"
}
start a 192.0.2.1
start b 192.0.2.2
RUMP_SERVER=unix://b rump.ping -c 1 -n -w 3 192.0.2.1
RUMP_SERVER=unix://a rump.ping -c 1 -n -w 3 192.0.2.2
