"""Isolated Genode USB serial round trip. Pass the mad_echo ISO path."""
from interrupted import Receiver, frame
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
    return bytes(received)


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
                path = Path(home)/'receiver.db'
                receiver = Receiver(path)
                command = frame(os.urandom(8), os.urandom(1012))
                # Each fresh driver traps on byte 1302. A first fragment is observed.
                exchange(link, os.urandom(789))
                assert receiver.receive(exchange(link, command[:512])) == 'partial'
                assert receiver.total() == 0
                for cycle in (1, 2):
                    # Send only the next byte. There is no confirmed echo for it.
                    link.sendall(command[512:513] if cycle == 1 else b'!')
                    end = time.monotonic()+25
                    while uart.read_bytes().count(b"attached to ttyUSB0") < cycle+1:
                        if time.monotonic() > end:
                            raise TimeoutError("no replacement")
                        time.sleep(.1)
                    log = uart.read_bytes()
                    assert log.count(b'MAD_TEST_FAULT') == cycle
                    assert log.count(b'unresolvable exception 6') == cycle
                    assert log.count(b"pd='init -> usb_serial -> driver'") >= cycle
                    time.sleep(4)
                    # Discard partial framing, reopen durable effects and verify the path.
                    receiver.db.close()
                    receiver = Receiver(path)
                    exchange(link,os.urandom(277))
                    assert receiver.total() == (0 if cycle == 1 else 1012)
                    result = receiver.receive(exchange(link,command))
                    assert result == ('applied' if cycle == 1 else 'duplicate')
                    assert receiver.total() == 1012
                    print('cycle',cycle,result,receiver.total(),flush=True)
                    # Withhold the first application receipt to simulate reply loss.
                receiver.db.close()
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
    if not __debug__: raise RuntimeError('enable assertions')
    run(sys.argv[1])
