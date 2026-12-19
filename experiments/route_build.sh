#!/bin/bash
# Disposable experiments directory only. Keep the initramfs files private.
set -euo pipefail
umask 077
keys=$(mktemp -d)
trap 'rm -rf "$keys"' EXIT
for site in A B C D E; do
    mkdir "$keys/$site"
    openssl genpkey -algorithm ED25519 -out "$keys/$site/key.pem"
done
python3 - "$keys" <<'PY'
import sys,json
from pathlib import Path
from certified import public
base=Path(sys.argv[1])
root=dict(keys={k:public(base/k/'key.pem') for k in 'ABCDE'})
for site in base.iterdir():
    (site/'trust.json').write_text(json.dumps(root))
PY
sed -e 's/quorum.py vm_node.py/quorum.py vm_node.py domain_node.py certified.py epochs.py market.py routed.py/' \
    -e '/^cp fair/i cp /usr/bin/openssl $root/usr/bin/' \
    -e 's| -u /vm_node.py| -u /routed.py|' \
    -e 's/mad.cpio.gz/base.gz/' vm_build.sh | bash
for site in A B C D E; do
    cp base.gz "route$site.gz"
    (cd "$keys/$site"; find . | cpio -o -H newc | gzip) >> "route$site.gz"
done
