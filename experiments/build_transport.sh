#!/bin/bash
set -eu
umask 077
prefix=$PWD/rump
export LD_LIBRARY_PATH="$prefix/lib"
cc -I"$prefix/include" -L"$prefix/lib" -o transport transport.c -Wl,--whole-archive,-Bstatic -lrumpnet_shmif -lrumpnet_config -lrumpnet_netinet -lrumpnet_net -lrumpnet -lrump -lrumpuser -Wl,--no-whole-archive,-Bdynamic -pthread -ldl -lrt -lm
