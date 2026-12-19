#!/bin/bash
set -eu
# Build a separate initramfs without changing the earlier three-guest trial.
sed -e 's/quorum.py vm_node.py/quorum.py vm_node.py domain_node.py/' \
    -e 's| -u /vm_node.py| -u /domain_node.py|' \
    -e 's/mad.cpio.gz/domain.cpio.gz/' vm_build.sh | bash
