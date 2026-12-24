import os,errno,json
from pathlib import Path
from unittest.mock import patch
from agenttalk.store import Store,ResetRefused
root=Path('SCRATCH_DIR'); folders=['messages','state','checkpoints','sessions']; n=0
for archive in (False,True):
 used=folders if archive else folders[:3]
 for failed_idx in range(len(used)):
  for undo_idx in [None,*range(failed_idx)]:
   s=Store(root/f'matrix-{n}');n+=1;s.init(['alpha','beta'])
   for folder in used:
    d=s.dir/folder;d.mkdir(exist_ok=True);(d/'sentinel').write_text(folder,encoding='utf8')
   real=os.rename
   def refusal(src,dst,*a,**kw):
    src,dst=Path(src),Path(dst)
    if src.name==used[failed_idx] and '.reset-' in dst.name: raise OSError(errno.ENOSPC,'injected full disk',str(src))
    if undo_idx is not None and src.name.startswith(used[undo_idx]+'.reset-') and dst.name==used[undo_idx]: raise PermissionError(errno.EACCES,'injected undo refusal',str(src))
    return real(src,dst,*a,**kw)
   try:
    with patch('agenttalk.store.os.rename',refusal): s.reset(archive=archive)
   except ResetRefused as exc:
    matches=list(s.dir.rglob('sentinel'));values=sorted(p.read_text(encoding='utf8') for p in matches)
    assert values==sorted(used),(archive,failed_idx,undo_idx,values)
    assert ('could not be put back' in exc.explain())==(undo_idx is not None)
    if undo_idx is not None:
     s.finish_stopped_reset();values=sorted(p.read_text(encoding='utf8') for p in s.dir.rglob('sentinel'));assert values==sorted(used)
    print('PASS',archive,'fail',used[failed_idx],'undo',None if undo_idx is None else used[undo_idx],'says_file_in_use', 'This file is in use' in exc.explain())
   else: raise AssertionError('expected refusal')
print('cases',n)
