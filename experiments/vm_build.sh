#!/bin/bash
# Debian 12 amd64, unprivileged. Run inside a disposable copy of experiments.
set -eu
K=$(uname -r)
test -r "/boot/vmlinuz-$K"
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
mkdir -p "$root"/{bin,proc,sys,dev,state,tmp,usr/bin,usr/lib}
cp -L /bin/busybox "$root/bin/"
ln -s busybox "$root/bin/sh"
cp -L /usr/bin/python3.11 "$root/usr/bin/"
cp -a /usr/lib/python3.11 "$root/usr/lib/"
find "$root/usr/lib" -name __pycache__ -type d -prune -exec rm -rf '{}' +
ldd /bin/busybox /usr/bin/python3.11 /usr/lib/python3.11/lib-dynload/*.so |
  awk '/=> \//{print $3} $1 ~ /^\// && $1 !~ /:$/ {print $1}' | sort -u |
  while read -r lib; do cp -L --parents "$lib" "$root"; done
cp fair.py durable.py budget.py quorum.py vm_node.py "$root/"
cat >"$root/init" <<'INIT'
#!/bin/sh
/bin/busybox --install -s /bin
export PATH=/bin:/usr/bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
exec </dev/console >/dev/console 2>&1
INIT
for m in virtio_blk virtio_pci ext4 e1000; do
    /usr/sbin/modprobe --show-depends "$m"
done | awk '$1=="insmod"&&!seen[$2]++ {print $2}' |
while read -r f; do
    cp "$f" "$root/"
    echo "insmod /${f##*/}" >>"$root/init"
done
cat >>"$root/init" <<'INIT'
sleep 1
mount /dev/vda /state || exit 1
ip link set lo up
exec /usr/bin/python3.11 -u /vm_node.py
INIT
chmod 755 "$root/init"
(cd "$root";find . -print0 | cpio --null -o -H newc | gzip -1) > mad.cpio.gz
