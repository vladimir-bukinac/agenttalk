import os,errno
from pathlib import Path
from unittest.mock import patch
from agenttalk.store import Store
root=Path('SCRATCH_DIR');folders=['messages','state','checkpoints','sessions'];n=0
class Killed(BaseException):pass
for archive in (False,True):
 used=folders if archive else folders[:3]
 for stop in range(len(used)+1):
  s=Store(root/f'stop-{n}');n+=1;s.init(['alpha','beta'])
  for folder in used:
   d=s.dir/folder;d.mkdir(exist_ok=True);(d/'sentinel').write_text(folder,encoding='utf8')
  real=os.rename;count=[0]
  def cut(src,dst,*a,**kw):
   src,dst=Path(src),Path(dst)
   if src.name in used and '.reset-' in dst.name:
    if count[0]==stop:raise Killed()
    count[0]+=1
   return real(src,dst,*a,**kw)
  if stop==len(used):
   with patch.object(Store,'_reset_new_session',side_effect=Killed):
    try:s.reset(archive=archive)
    except Killed:pass
  else:
   with patch('agenttalk.store.os.rename',cut):
    try:s.reset(archive=archive)
    except Killed:pass
  s.finish_stopped_reset();v=sorted(p.read_text(encoding='utf8') for p in s.dir.rglob('sentinel'));assert v==sorted(used),(archive,stop,v)
  print('PASS stop',archive,stop)
for archive in (False,True):
 used=folders if archive else folders[:3]
 for fail in range(1,len(used)):
  for undo in range(fail):
   s=Store(root/f'undo-stop-{n}');n+=1;s.init(['alpha','beta'])
   for folder in used:
    d=s.dir/folder;d.mkdir(exist_ok=True);(d/'sentinel').write_text(folder,encoding='utf8')
   real=os.rename
   def cutundo(src,dst,*a,**kw):
    src,dst=Path(src),Path(dst)
    if src.name==used[fail] and '.reset-' in dst.name:raise PermissionError(errno.EACCES,'test forward refusal')
    if src.name.startswith(used[undo]+'.reset-') and dst.name==used[undo]:raise Killed()
    return real(src,dst,*a,**kw)
   with patch('agenttalk.store.os.rename',cutundo):
    try:s.reset(archive=archive)
    except Killed:pass
   s.finish_stopped_reset();v=sorted(p.read_text(encoding='utf8') for p in s.dir.rglob('sentinel'));assert v==sorted(used),(archive,fail,undo,v)
   print('PASS undo stop',archive,used[fail],used[undo])
print('cases',n)
