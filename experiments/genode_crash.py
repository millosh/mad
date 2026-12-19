"""Disposable mad_echo checkout only. The driver is instrumented for a fault test."""
from pathlib import Path
import sys


def stage(name, ms):
    return f"""      + inline
      | + config
      |   + parent-provides
      |     + service CPU
      |     + service LOG
      |     + service PD
      |     + service RM
      |     + service ROM
      |     + service Terminal
      |     + service Usb
      |     + service Timer
      |   + default-route
      |     + any-service
      |       + parent
      |   + start {name} | caps: 180 | ram: 11M
      |     + binary usb_serial
      |     + config
      + sleep | milliseconds: {ms}
"""



def prepare(root):
    linux = Path(root)/'repos/dde_linux'
    source = linux/'src/driver/usb_serial/lx_user.c'
    program = source.read_text()
    marker = 'unsigned long num_bytes = lx_emul_usb_serial_read(read_buffer);'
    if program.count(marker) != 1 or 'MAD_TEST_FAULT' in program:
        raise ValueError('unexpected driver or already instrumented')
    run = (linux/'run/mad_echo.run').read_text()
    prefix, tail = run.split('+ start usb_serial | caps:')
    suffix = tail[tail.index('+ start dump_log_config'):]
    config = """+ start swap_config
  + binary dynamic_rom
  + provides | + service ROM
  + config
    + rom config
""" + stage('driver', 3600000).replace('      |   + start driver', '      |   + heartbeat | rate_ms: 500\n      |   + start driver').replace('      |     + binary usb_serial', '      |     + heartbeat | restart_after_skipped: 3\n      |     + binary usb_serial') + """
+ start usb_serial | caps: 600 | ram: 28M
  + binary init
  + route
    + service ROM      | label: config | + child swap_config
    + service ROM      | label: report | + child report_rom
    + service Terminal                 | + child terminal_crosslink
    + service Usb                      | + child usb
    + service Timer                    | + child timer
    + any-service                      | + parent

"""
    run = prefix + config + suffix
    with (linux/'run/mad_crash.run').open('x') as f:
        f.write(run)
    source.write_text(program.replace(marker, marker + """
    static unsigned long test_count;
    test_count += num_bytes;
    if (test_count >= 1302) {
        printk("MAD_TEST_FAULT\\n");
        __builtin_trap();
    }
"""))


if __name__ == '__main__':
    prepare(sys.argv[1])
