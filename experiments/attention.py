"""Local decision interface. Row creation represents one simulated interruption."""
import sqlite3
from contract import check,name

class Interface:
    def __init__(self,path):
        self.db=sqlite3.connect(path,isolation_level=None)
        self.db.execute('''CREATE TABLE IF NOT EXISTS prompts(
          person TEXT, incident TEXT, scope TEXT, at_tick INTEGER,
          PRIMARY KEY(person,incident,scope))''')

    def report(self,key,t,*,reachable,available,authorized,deadline):
        check(len(key)==3 and all(map(name,key)),'key')
        if t>=deadline: return 'expired'
        if authorized: return 'covered'
        if not reachable or not available: return 'deferred'
        added=self.db.execute('INSERT OR IGNORE INTO prompts VALUES(?,?,?,?)',(*key,t))
        return 'prompt' if added.rowcount else 'duplicate'

    def count(self):
        return self.db.execute('SELECT count(*) FROM prompts').fetchone()[0]

    def effort(self,low,high):
        check(0<=low<=high,'range')
        return (self.count()*low,self.count()*high)

    def close(self):
        self.db.close()
