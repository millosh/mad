"""Explicit local peer enrollment. One durable recovery credit per enrolled target."""
import fcntl,json,os,sqlite3,subprocess,sys,time
from pathlib import Path

class Recovery:
    def __init__(self,home):
        self.home=home
        self.next=0
        self.children=[]
        self.entry=Path(__file__).with_name('network.py').resolve()

    def tick(self):
        if time.monotonic()<self.next: return
        self.next=time.monotonic()+.25
        self.children=[p for p in self.children if p.poll() is None]
        try:
            targets=json.loads((self.home/'peers.json').read_text())
            if type(targets)!=dict: return
            for label,module in targets.items():
                if not label.isalnum() or label==self.home.name: continue
                dest=self.home.parent/label
                if dest.is_symlink() or not dest.is_dir():continue
                try: self.recover(dest,module)
                except (OSError,ValueError,sqlite3.Error): continue
        except (OSError,ValueError): return

    def recover(self,dest,module):
        # A missing reply is insufficient. Acquire the actual owner lock.
        with (dest/'lock').open('r+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            cfg=json.loads((dest/'manifest.json').read_text())
            if cfg.get('module')!=module or cfg.get('service')!='net.echo8':return
            if not (dest/'state.db').is_file():return
            db=sqlite3.connect(dest/'state.db',timeout=.25)
            try:
                with db:
                    row=db.execute('SELECT cfg,generation FROM config WHERE k=1').fetchone()
                    if not row or row[0]!=json.dumps(cfg,sort_keys=True): return
                    db.execute('CREATE TABLE IF NOT EXISTS recoveries(slot INTEGER PRIMARY KEY,previous,peer)')
                    if not db.execute('INSERT OR IGNORE INTO recoveries VALUES(1,?,?)',
                                      (row[1],self.home.name)).rowcount:return
            finally: db.close()
            fd=lock.fileno()
            self.children.append(subprocess.Popen([sys.executable,str(self.entry),str(dest)],
                pass_fds=(fd,),env=dict(os.environ,MAD7_HANDOFF=str(fd)),
                start_new_session=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL))
