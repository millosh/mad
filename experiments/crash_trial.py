"""Isolated Genode USB serial round trip. Pass the mad_echo ISO path."""
import os, socket, subprocess, sys, tempfile, time
from pathlib import Path


def exchange(link, data):
    link.sendall(data)
    received = bytearray()
    while len(received) < len(data):
        part = link.recv(len(data) - len(received))
        if not part:
            raise EOFError
        received.extend(part)
    if received != data:
        raise ValueError(("loopback mismatch", len(data), received[:24]))
    print("exact echo", len(data), flush=True)


def run(iso):
    with tempfile.TemporaryDirectory() as home, socket.socket(socket.AF_UNIX) as server:
        channel = home + "/usb"
        uart = Path(home) / "uart"
        uart.touch()
        server.bind(channel)
        server.listen(1)
        server.settimeout(12)
        guest = subprocess.Popen([
            "qemu-system-x86_64", "-display", "none", "-accel", "tcg",
            "-nic", "none", "-monitor", "none", "-serial", "file:" + str(uart),
            "-chardev", "socket,id=trial,path=" + channel,
            "-device", "nec-usb-xhci,id=xhci",
            "-device", "usb-serial,chardev=trial,bus=xhci.0",
            "-m", "800", "-cdrom", iso, "-machine", "q35", "-cpu", "max", "-no-reboot"])
        try:
            with server.accept()[0] as link:
                end = time.monotonic() + 25
                while b"attached to ttyUSB0" not in uart.read_bytes():
                    if time.monotonic() > end:
                        raise TimeoutError("attachment")
                    time.sleep(.2)
                time.sleep(5)
                link.settimeout(8)
                for packet in (b"MAD " + os.urandom(8).hex().encode() + b"\n",
                               bytes(range(256)), os.urandom(1024)):
                    exchange(link, packet)
                for cycle in (1, 2):
                    start = time.monotonic()
                    # Each new instance traps at 1,302 total input bytes.
                    link.sendall(b"!" if cycle == 1 else b"!" * 22)
                    while uart.read_bytes().count(b"attached to ttyUSB0") < cycle+1:
                        if time.monotonic()-start > 23:
                            raise TimeoutError("no replacement")
                        time.sleep(.1)
                    log = uart.read_bytes()
                    if (log.count(b"MAD_TEST_FAULT") != cycle or
                        log.count(b"unresolvable exception 6") != cycle or
                        log.count(b"pd='init -> usb_serial -> driver'") < cycle or
                        log.count(b"attached to ttyUSB0") != cycle+1):
                        raise AssertionError("fault or attachment evidence")
                    print("fault",cycle,"reattachment ms",round((time.monotonic()-start)*1000))
                    time.sleep(4)
                    exchange(link, os.urandom(1024))
                    exchange(link, bytes(range(256)))
                    print("verified ms",round((time.monotonic()-start)*1000),flush=True)
        except Exception:
            print(uart.read_text(errors="replace")[-1600:])
            raise
        finally:
            guest.terminate()
            try:
                guest.wait(4)
            except subprocess.TimeoutExpired:
                guest.kill()
                guest.wait()


if __name__ == "__main__":
    run(sys.argv[1])
