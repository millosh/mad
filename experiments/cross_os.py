"""Isolated Genode USB serial round trip. Pass the mad_child ISO path."""
from evolution import Variant, evolve, frame, execute
import os, socket, subprocess, sys, tempfile, time
from pathlib import Path


def exchange(link, data):
    link.sendall(data)
    got=bytearray()
    while len(got)<len(data):
        chunk=link.recv(len(data)-len(got))
        if not chunk:
            raise EOFError
        got.extend(chunk)
    return bytes(got)


def trial(link):
    def probe(v):
        for g in range(5):
            for base in range(0,256,32):
                batch=[frame(v,i,g) for i in range(base,base+32)]
                if exchange(link,b"".join(batch))!=b"".join(execute(v,x) for x in batch):
                    return False
        return True
    old=Variant()
    assert probe(old)
    chosen,events=evolve(old,2,probe)
    assert chosen.mode==1
    print('Genode matched 256 states x 5 generations x 2 modes',flush=True)
    for start in (0,1,127,255):
        p=frame(chosen,start,0)
        trace=[start]
        for step in range(4):
            expected=execute(chosen,p)
            if step%2:
                p=exchange(link,p)
            else:
                p=subprocess.run([sys.executable,__file__,'native'],input=p,
                                 stdout=subprocess.PIPE,timeout=5,check=True).stdout
            assert p==expected
            trace.append(p[4])
        assert exchange(link,p)[7]==0
        print('Linux Genode Linux Genode',trace,'fuel',p[6],flush=True)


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
                trial(link)
        except Exception:
            print(uart.read_text(errors="replace")[-650:])
            raise
        finally:
            guest.terminate()
            try:
                guest.wait(4)
            except subprocess.TimeoutExpired:
                guest.kill()
                guest.wait()


if __name__ == "__main__":
    if not __debug__: raise RuntimeError("assertions required")
    if sys.argv[1]=='native':
        packet=sys.stdin.buffer.read(9)
        if len(packet)!=8: raise ValueError('frame')
        sys.stdout.buffer.write(execute(Variant(mode=1),packet))
    else:
        run(sys.argv[1])
