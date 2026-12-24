import os,json,errno
from pathlib import Path
from unittest.mock import patch
from agenttalk import store as mod
from agenttalk.store import Store,ResetRefused
root=Path('SCRATCH_DIR')
for which in ('missing','null'):
 s=Store(root/f'extra-{which}');s.init(['alpha','beta']);m=s.send(sender='alpha',recipient='beta',kind='message',body='keep');cfg=s.load_config()
 if which=='missing':cfg.pop('session_id')
 else:cfg['session_id']=None
 s.config_path.write_text(json.dumps(cfg),encoding='utf8'); real=os.rename
 def refuse(src,dst,*a,**kw):
  src,dst=Path(src),Path(dst)
  if src.name=='state' or (src.name.startswith('messages.reset-') and dst.name=='messages'):raise PermissionError(errno.EACCES,'test refusal')
  return real(src,dst,*a,**kw)
 try:
  with patch('agenttalk.store.os.rename',refuse):s.reset()
 except ResetRefused:pass
 s.finish_stopped_reset(); found=list((s.dir/'archived').rglob(m.id+'.json'));assert len(found)==1;print('PASS',which,'preserved')
for action in ('reset','init'):
 s=Store(root/f'extra-after-{action}');s.init(['alpha','beta']);m=s.send(sender='alpha',recipient='beta',kind='message',body='old');original=mod.shutil.rmtree
 def fail(path,*a,**kw):
  if Path(path).name.startswith('messages.reset-drop.'):raise PermissionError(errno.EACCES,'test deletion refusal')
  return original(path,*a,**kw)
 with patch('agenttalk.store.shutil.rmtree',fail):s.reset()
 assert len(list(s.dir.glob('messages.reset-drop.*')))==1
 if action=='reset':s.reset();print('PASS second reset after failed deletion; prior requested deletion completed')
 else:
  s.init(['alpha','beta'],force=True);s.finish_stopped_reset();found=list((s.dir/'archived').rglob(m.id+'.json'));assert len(found)==1;print('PASS forced init after failed deletion; old message archived')
class Killed(BaseException):pass
s=Store(root/'cleanup');s.init(['alpha','beta']);m=s.send(sender='alpha',recipient='beta',kind='question',body='archived');src=s.messages_dir/(m.id+'.json');dest=s.compacted_dir/src.name;rename=os.rename;unlink=os.unlink

def cross(a,b,*x,**k):
 if Path(a)==src:raise OSError(errno.EXDEV,'cross device')
 return rename(a,b,*x,**k)
def cut(p,*x,**k):
 if Path(p)==src:raise Killed()
 return unlink(p,*x,**k)
try:
 with patch('agenttalk.store.os.rename',cross),patch('agenttalk.store.os.unlink',cut):s.archive_messages_below('9')
except Killed:pass
assert src.exists() and dest.exists() and src.read_bytes()==dest.read_bytes();s.archive_messages_below('9');copies=list(s.compacted_dir.glob(src.name+'*'));assert not src.exists() and len(copies)==1;print('PASS cross-device stopped copy cleanup one retained')
