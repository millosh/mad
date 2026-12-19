"""Generate a nested driver supervisor for the prepared MAD Genode echo guest."""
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


def generate(root):
    runs = Path(root) / 'repos/dde_linux/run'
    s = (runs/'mad_echo.run').read_text()
    prefix, tail = s.split('+ start usb_serial | caps:')
    suffix = tail[tail.index('+ start dump_log_config'):]
    config = """+ start swap_config
  + binary dynamic_rom
  + provides | + service ROM
  + config
    + rom config
""" + stage('first', 16000) + stage('second', 3600000) + """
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
    (runs/'mad_swap.run').write_text(prefix + config + suffix)


if __name__ == '__main__':
    generate(sys.argv[1])
