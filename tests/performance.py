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
 vals=[];pids=[]
 for i in range(int(sys.argv[2])):
    k=ids[i%3];start=time.perf_counter()
    call('start',id=k);call('manual',id=k)
    call('run',id=k,steps=[dict(op='list_windows')])
    pids.extend(ps.children(recursive=True))
    call('stop',id=k)
    vals.append(time.perf_counter()-start)
    if i%10==9:print(i+1,round(statistics.median(vals)*1000),round(ps.memory_info().rss/1048576,2))
 time.sleep(2)
 print('children',[(x.pid,x.name()) for x in set(pids) if x.is_running()])
 print('cycles',len(vals),'median_ms',round(statistics.median(vals)*1000),'remaining',sum(x.is_running() for x in set(pids)))
finally:
 if 'ids' in globals():
    for x in call('state'):
        if x['online']:call('stop',id=x['id'])
 proc.terminate();proc.wait()
