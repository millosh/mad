"""In a disposable checkout with a prepared Genode PC depot, create run/mad_echo."""
from pathlib import Path
import sys


def prepare(root):
    linux = Path(root) / 'repos/dde_linux'
    output = linux / 'run/mad_echo.run'
    driver = linux / 'src/driver/usb_serial/lx_emul.c'
    original = driver.read_text()
    source = (linux / 'run/usb_serial.run').read_text()
    scenario, sep, _ = source.partition('append qemu_args')
    if (not sep or scenario.count('stdin: /log') != 1
            or scenario.count('+ terminal\n') != 1 or original.count('new_termios.c_lflag') != 1
            or 'new_termios.c_iflag = 0' in original):
        raise ValueError('unexpected or already patched Genode sources')
    scenario = scenario.replace('stdin: /log', 'stdin: /terminal')
    scenario = scenario.replace('+ terminal\n', '+ terminal | raw: yes\n')
    offset = original.index('\n', original.index('new_termios.c_lflag'))
    update = '\n            new_termios.c_iflag = 0; new_termios.c_oflag = 0;'
    with output.open('x') as f:
        f.write(scenario)
    driver.write_text(original[:offset] + update + original[offset:])


if __name__ == '__main__':
    prepare(sys.argv[1])
