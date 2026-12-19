"""Four bounded succession steps across native Python and nested Firefox workers."""
import http.server
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tempfile
import time


def step(m):
    if (set(m)!={'program','a','b','state','number','fuel'} or m['program']!='affine8'
            or any(type(v)!=int or v not in range(256) for k,v in m.items() if k!='program')
            or m['fuel']+m['number']!=4 or not m['fuel']):
        raise ValueError("invalid or exhausted module")
    return dict(m,number=m['number']+1,fuel=m['fuel']-1,state=(m['state']*m['a']+m['b'])%256)


def native(m):
    p=subprocess.run([sys.executable,__file__,'native'],input=json.dumps(m),
                     text=True,check=True,stdout=subprocess.PIPE,timeout=6)
    return json.loads(p.stdout)


def run():
    start=dict(program='affine8',a=13,b=17,state=secrets.randbelow(256),number=0,fuel=4)
    expected=[start]
    for _ in range(4):
        expected.append(step(expected[-1]))
    first=native(start)
    if first!=expected[1]:
        raise AssertionError('native handoff')
    path='/'+secrets.token_hex(24)+'/'
    result=[]
    worker=Path(__file__).with_name('portable_worker.js').read_bytes()
    page=("""<script>
    const child=new Worker('worker.js');
    child.onmessage=e=>fetch('return',{method:'POST',body:JSON.stringify(e.data)});
    child.postMessage("""+json.dumps(first)+""");
    </script>""").encode()

    class Site(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            if self.path not in (path,path+'worker.js'):
                return self.send_error(404)
            body=page if self.path==path else worker
            self.send_response(200)
            self.send_header('Content-Type','text/html' if body==page else 'text/javascript')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def do_POST(self):
            size=int(self.headers.get('Content-Length','0'))
            if (result or self.path!=path+'return' or not 0<size<512
                    or self.headers.get('Origin')!=origin):
                return self.send_error(403)
            m=json.loads(self.rfile.read(size))
            if m!=expected[3]:
                return self.send_error(409)
            result.append(native(m))
            self.send_response(204)
            self.end_headers()

    with tempfile.TemporaryDirectory() as profile, http.server.HTTPServer(('127.0.0.1',0),Site) as srv:
        origin='http://127.0.0.1:'+str(srv.server_port)
        srv.timeout=.25
        child=subprocess.Popen(['firefox','--headless','--no-remote','--profile',profile,origin+path],
                               start_new_session=True,stdout=subprocess.DEVNULL)
        try:
            end=time.monotonic()+35
            while not result and time.monotonic()<end and child.poll() is None:
                srv.handle_request()
            if result!=[expected[-1]]:
                raise RuntimeError('handoff incomplete')
            print('Python / Firefox worker / nested worker / Python',
                  [m['state'] for m in expected], 'fuel',result[0]['fuel'],flush=True)
        finally:
            if child.poll() is None:
                os.killpg(child.pid,signal.SIGTERM)
                try:
                    child.wait(5)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid,signal.SIGKILL)
                    child.wait()


if __name__=='__main__':
    if sys.argv[1:]==['native']:
        print(json.dumps(step(json.load(sys.stdin))))
    else:
        run()
