import ast,contextlib,io,json,os,sys,__future__
from pathlib import Path
from unittest.mock import patch
from agenttalk import cli
from agenttalk.store import Store
from agenttalk.wrapper import loop,obligations
class Patcher:
 def __init__(self):self.stack=contextlib.ExitStack()
 def setattr(self,obj,name,value):self.stack.enter_context(patch.object(obj,name,value))
 def context(self):
  class C:
   def __enter__(self):self.p=Patcher();return self.p
   def __exit__(self,*args):self.p.undo()
  return C()
 def undo(self):self.stack.close()
source=Path('EXPORT_DIR/tests/test_1310_blocked_answer.py').read_text(encoding='utf8')
tree=ast.parse(source);wanted={'run_cli','Seat','sent_then'};tree.body=[x for x in tree.body if isinstance(x,(ast.FunctionDef,ast.ClassDef)) and x.name in wanted];ast.fix_missing_locations(tree)
exec(compile(tree,'selected-test-helpers','exec',flags=__future__.annotations.compiler_flag))
p=Patcher();p.setattr(obligations,'MAX_OPERATION_INFRA_ATTEMPTS',2);seat=Seat(Path('SCRATCH_DIR')/'sent-reset-aside',p)
def earlier(seat):
 where='messages.reset-keep.'+seat.store.load_config()['session_id'];path=sent_then(seat,where,noted=False);seat.no_retry();print('sent file retained:',path.is_file());print('existing id finder:',seat.store._find_message('beta',path.stem));print('nonce finder:',seat.store.find_operation_copy('beta',seat.argv[seat.argv.index('--operation-nonce')+1]))
seat.start(earlier)
print('admission:',seat.admission().get('state'),'blocked_reason:',seat.admission().get('blocked_reason'))
print('notice:',obligations.delivery_failed_for(seat.store,'q-1','alpha'))
print('sent copies:',len(seat.answers()),'later handled:',seat.later)
p.undo()
