import sys,tempfile,os,time,subprocess,psutil,json,urllib.request,statistics,socket
from pathlib import Path
Path("work").mkdir(exist_ok=True)
base=Path(tempfile.mkdtemp(dir='work')).resolve()
with socket.socket() as sock:
 sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
env=dict(os.environ,DP_PORT=str(port),DP_DATA=str(base))
proc=subprocess.Popen([sys.argv[1],'--test'],env=env,creationflags=0x8000000)
try:
 for i in range(100):
    if (base/'connection.json').exists():break
    time.sleep(.05)
 conf=json.loads((base/'connection.json').read_text())
 def call(cmd,**kw):
    a=json.load(urllib.request.urlopen(urllib.request.Request(conf['url'],json.dumps(dict(cmd=cmd,**kw)).encode(),{'Authorization':'Bearer '+conf['admin']}),timeout=25))
    assert 'error' not in a,a
    return a['data']
 ps=psutil.Process(proc.pid)
 print('idle',round(ps.memory_info().rss/1048576,2),ps.cpu_percent(5))
 ids=[call('create',name='Bench'+str(i),size='1280x800',browser='chrome') for i in range(3)]

 import threading
 a,b=ids[:2]
 for k in (a,b):call('start',id=k);call('manual',id=k)
 call('run',id=a,steps=[dict(op='open_browser',url='about:blank')])
 time.sleep(.5)
 result=[]
 def stop():
    result.append(call('stop',id=a))
 worker=threading.Thread(target=stop)
 worker.start();time.sleep(.12)
 t=time.monotonic()
 call('paused',id=b)
 print('pause other workspace ms',round(1000*(time.monotonic()-t),1),'stop still running',worker.is_alive())
 worker.join()
 assert result==['OK']
 assert next(x for x in call('state') if x['id']==b)['mode']=='paused'
finally:
 if 'ids' in globals():
    for x in call('state'):
        if x['online']:call('stop',id=x['id'])
 proc.terminate();proc.wait()
