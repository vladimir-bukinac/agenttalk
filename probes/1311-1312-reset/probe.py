import json,errno,os
from pathlib import Path
from unittest.mock import patch
from agenttalk.store import Store,ResetRefused
base=Path('SCRATCH_DIR'); s=Store(base/'missing-id');s.init(['alpha','beta']);m=s.send(sender='alpha',recipient='beta',kind='question',body='important',meta={'request_id':'q'})
cfg=json.loads(s.config_path.read_text(encoding='utf8'));cfg.pop('session_id');s.config_path.write_text(json.dumps(cfg),encoding='utf8'); print('config accepts missing id:',s.load_config().get('session_id'))
real=os.rename
def refuse(src,dst,*a,**kw):
 src,dst=Path(src),Path(dst)
 if src.name=='state' or (src.name.startswith('messages.reset-') and dst.name=='messages'): raise PermissionError(errno.EACCES,'injected refusal',str(src))
 return real(src,dst,*a,**kw)
try:
 with patch('agenttalk.store.os.rename',refuse): s.reset()
except ResetRefused as e: print('reset refusal:',e.explain())
print('before recovery:',[(p.name,(p/(m.id+'.json')).exists()) for p in s.dir.glob('messages.reset-*')]);print('current id before:',s.load_config().get('session_id'))
s.finish_stopped_reset()
print('after recovery: message live=',(s.messages_dir/(m.id+'.json')).exists(),'asides=',[p.name for p in s.dir.glob('messages.reset-*')],'archived=',[p.name for p in (s.dir/'archived').rglob(m.id+'.json')]);print('current id after:',s.load_config().get('session_id'))
