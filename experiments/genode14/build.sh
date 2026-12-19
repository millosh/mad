#!/bin/bash
# Use the disposable prepared mad_echo checkout, with its raw serial settings.
set -eu
app="$GENODE/repos/libports/src/app/mad_child"
run="$GENODE/repos/dde_linux/run"
mkdir "$app"
cp genode14/target.mk genode14/main.cc "$app/"
sed -e '/src\/stdin2out/d' -e 's|build { driver/usb_serial }|build { driver/usb_serial app/mad_child }|' \
    -e 's/start stdin2out/start mad_child/' "$run/mad_echo.run" >"$run/mad_child.run"
make -C "$BUILD" KERNEL=nova BOARD=pc run/mad_child
