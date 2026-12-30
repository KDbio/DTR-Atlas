import subprocess,time,os,socket,urllib.request,json,signal
from pathlib import Path
def check(timeout):
 p=subprocess.Popen(['bash','start.sh','--minutes','1'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
 try:
  for line in p.stdout:
   if line.startswith("http://"):
    u=line.split()[0];port=int(u.rsplit(':',1)[1])
    break
  else:raise ValueError('启动失败')
  t=time.monotonic()
  assert json.load(urllib.request.urlopen(u+'/api/v1/health',timeout=4))['status']=='ok'
  if not timeout:p.send_signal(signal.SIGINT)
  assert p.wait(timeout=80)==0
  with socket.socket() as s:
   assert s.connect_ex(('127.0.0.1',port))!=0
  duration=round(time.monotonic()-t,2)
  if timeout:assert 59<=duration<80
  return ('自动关闭' if timeout else '中断退出')+f'  PASS，{duration} 秒，原端口无法再连接'
 finally:
  if p.poll() is None:p.terminate();p.wait(timeout=15)
results=[check(False),check(True)]
print(results)
Path('docs/端口验证.txt').write_text('\n'.join(results)+'\n')
