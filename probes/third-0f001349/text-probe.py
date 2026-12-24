import io,os,errno,contextlib
from pathlib import Path
from unittest.mock import patch
from agenttalk.store import Store
root=Path('SCRATCH_DIR');s=Store(root/'archive-error');s.init(['alpha','beta']);m=s.send(sender='alpha',recipient='beta',kind='message',body='important',meta={'request_id':'q'})
sid=s.load_config()['session_id'];os.rename(s.messages_dir,s.dir/f'messages.reset-drop.{sid}')
real=os.rename
def refuse(src,dst,*a,**kw):
 if Path(dst).parent.parent.name=='archived':raise PermissionError(errno.EACCES,'injected archive refusal',str(src))
 return real(src,dst,*a,**kw)
err=io.StringIO()
with contextlib.redirect_stderr(err),patch('agenttalk.store.os.rename',refuse):s.finish_stopped_reset()
print('stderr:',err.getvalue().strip());print('aside still present:',[(p.name,(p/(m.id+'.json')).exists()) for p in s.dir.glob('messages.reset-*')]);print('archived messages:',len(list((s.dir/'archived').rglob(m.id+'.json'))))
