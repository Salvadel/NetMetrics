"""Run inside unshare -Urn. Two isolated network namespaces, raw Ethernet relay.
Usage: unshare -Urn python experiment.py /path/to/app
Loss is applied to forward TCP/UDP IPv4 packets carrying >500 bytes of transport payload.
"""
import os,sys,socket,struct,subprocess,time,threading,random,csv,json,statistics,select
from pathlib import Path
APP=Path(sys.argv[1]).resolve();OUT=Path(__file__).resolve().parent
PY=sys.executable
A='10.77.0.1';B='10.77.0.2';PORT=46200

def sh(*args):return subprocess.check_output(args,text=True)
def ns(pid,*args):return sh('nsenter','-t',str(pid),'-n',*args)
def checksum(d):
 if len(d)%2:d+=b'\0'
 x=sum(struct.unpack('!%dH'%(len(d)//2),d));x=(x&65535)+(x>>16);x=(x&65535)+(x>>16);return (~x)&65535
class Link:
 def __init__(self):
  self.socks=[socket.socket(socket.AF_PACKET,socket.SOCK_RAW,socket.htons(3)) for _ in range(2)]
  for s,name in zip(self.socks,['r0','r1']):s.bind((name,0))
  self.stop=False;self.pct=0;self.rng=random.Random(0);self.count=0;self.dropped=0;self.retx=0;self.seen=set();self.error=None;self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start()
 def reset(self,pct,rep):self.pct=pct;self.rng=random.Random(46200+rep);self.count=self.dropped=self.retx=0;self.seen=set()
 def loop(self):
  try:
   while not self.stop:
    for s in select.select(self.socks,[],[],.05)[0]:
     data,addr=s.recvfrom(65536)
     if addr[2]==socket.PACKET_OUTGOING:continue
     idx=self.socks.index(s);d=bytearray(data)
     if d[12:14]==b'\x08\x00' and len(d)>=34:
      ip=14;ihl=(d[ip]&15)*4;end=ip+int.from_bytes(d[ip+2:ip+4],'big');t=ip+ihl;proto=d[ip+9]
      if proto in (6,17) and end<=len(d):
       h=(d[t+12]>>4)*4 if proto==6 else 8;payload=end-t-h
       if idx==0 and payload>500:
        self.count+=1
        if proto==6:
         key=(bytes(d[t:t+4]),bytes(d[t+4:t+8]));self.retx+=key in self.seen;self.seen.add(key)
        if self.rng.random()<self.pct/100:self.dropped+=1;continue
       # Recompute transport checksum, because veth can expose checksum-offloaded packets.
       off=t+(16 if proto==6 else 6);d[off:off+2]=b'\0\0';pseudo=bytes(d[ip+12:ip+20])+bytes([0,proto])+struct.pack('!H',end-t);ck=checksum(pseudo+bytes(d[t:end]));d[off:off+2]=struct.pack('!H',ck or 65535)
      d[ip+10:ip+12]=b'\0\0';d[ip+10:ip+12]=struct.pack('!H',checksum(bytes(d[ip:ip+ihl])))
     self.socks[1-idx].send(d)
  except Exception as e:self.error=repr(e)
 def close(self):self.stop=True;self.thread.join();[s.close() for s in self.socks]

def kernel_retx(pid):
 lines=[x.split() for x in ns(pid,'cat','/proc/net/snmp').splitlines() if x.startswith('Tcp:')]
 return int(lines[1][lines[0].index('RetransSegs')])

def main():
 hosts=[subprocess.Popen(['unshare','-n','sleep','600']) for _ in range(2)];server=None;link=None
 try:
  time.sleep(.15)
  for i,(p,ip) in enumerate(zip(hosts,[A,B])):
   sh('ip','link','add',f'r{i}','type','veth','peer','name',f'h{i}');sh('ip','link','set',f'h{i}','netns',str(p.pid));sh('ip','link','set',f'r{i}','up');ns(p.pid,'ip','link','set','lo','up');ns(p.pid,'ip','addr','add',ip+'/24','dev',f'h{i}');ns(p.pid,'ip','link','set',f'h{i}','up')
  for i,p in enumerate(hosts):
   print(ns(p.pid,PY,str(OUT/'offload.py'),f'h{i}'),end='',flush=True)
  print(sh(PY,str(OUT/'offload.py'),'r0','r1'),end='',flush=True)
  link=Link();server=subprocess.Popen(['nsenter','-t',str(hosts[1].pid),'-n',PY,str(APP/'netmetrics.py'),'server','--bind',B,'--port',str(PORT)],stdout=subprocess.PIPE,text=True);print(server.stdout.readline().strip(),flush=True)
  (OUT/'topology.txt').write_text('Client namespace:\n'+ns(hosts[0].pid,'ip','-br','addr')+'Server namespace:\n'+ns(hosts[1].pid,'ip','-br','addr')+'Relay namespace:\n'+sh('ip','-br','link'))
  for name in ['native.csv','virtual_trials.csv']:(OUT/name).unlink(missing_ok=True)
  rows=[]
  for pct in [0,1,5,10]:
   for rep in range(1,6):
    for proto in (['TCP','UDP'] if rep%2 else ['UDP','TCP']):
     link.reset(pct,rep);before=kernel_retx(hosts[0].pid);start=time.perf_counter();p=subprocess.run(['nsenter','-t',str(hosts[0].pid),'-n',PY,str(APP/'netmetrics.py'),'client','--host',B,'--port',str(PORT),'--protocol',proto,'--duration','0.5','--rate-mbps','2','--rtt-samples','10','--repeats','1','--cooldown','0','--output',str(OUT/'native.csv')],capture_output=True,text=True,timeout=25);wall=time.perf_counter()-start
     if p.returncode or link.error:raise RuntimeError((p.stderr,link.error))
     r=json.loads(p.stdout.splitlines()[0]);r.update(target_loss_pct=pct,repetition=rep,eligible_ip_packets=link.count,dropped_ip_packets=link.dropped,repeated_tcp_sequence_starts=link.retx,client_wall_s=wall,kernel_tcp_retrans_segments=kernel_retx(hosts[0].pid)-before);rows.append(r)
     with (OUT/'virtual_trials.csv').open('a',newline='') as f:
      w=csv.DictWriter(f,fieldnames=r.keys());
      if len(rows)==1:w.writeheader()
      w.writerow(r)
     print(pct,rep,proto,r['messages_sent'],r['messages_received'],link.count,link.dropped,link.retx,round(wall,3),flush=True)
  g=[]
  for pct in [0,1,5,10]:
   for proto in ['TCP','UDP']:
    a=[r for r in rows if r['target_loss_pct']==pct and r['protocol']==proto];sent=sum(r['messages_sent'] for r in a);recv=sum(r['messages_received'] for r in a);g.append(dict(protocol=proto,target=pct,sent=sent,received=recv,eligible=sum(r['eligible_ip_packets'] for r in a),dropped=sum(r['dropped_ip_packets'] for r in a),repeated=sum(r['repeated_tcp_sequence_starts'] for r in a),kernel_retx=sum(r['kernel_tcp_retrans_segments'] for r in a),loss=100*(sent-recv)/sent if proto=='UDP' else None,app_goodput=statistics.median(r['goodput_mbps'] for r in a),wall=statistics.median(r['client_wall_s'] for r in a)))
  (OUT/'virtual_summary.json').write_text(json.dumps(g,indent=2));print(json.dumps(g,indent=2))
 finally:
  if server:server.terminate();server.wait()
  if link:link.close()
  for p in hosts:p.terminate();p.wait()
if __name__=='__main__':main()
