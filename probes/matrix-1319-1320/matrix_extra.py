"""Measure request-number routing in isolated stores. Python 3.10+. No network.
Usage: python matrix.py EXPORT SCRATCH_OUTPUT [--limit N]
Each subprocess uses -I and explicitly inserts EXPORT/src because -I ignores PYTHONPATH.
"""
import argparse, itertools, json, os, pathlib, re, shutil, subprocess, sys
if os.name == 'nt':
 import ctypes
 ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)

p=argparse.ArgumentParser(); p.add_argument('export'); p.add_argument('output'); p.add_argument('--limit',type=int,default=72); p.add_argument('--start',type=int,default=1); opt=p.parse_args()
export=pathlib.Path(opt.export).resolve(); out=pathlib.Path(opt.output).resolve(); out.mkdir(parents=True,exist_ok=True)
source=str(export/'src'); python=sys.executable
# The parent is itself launched with a freshly built environment; do not inherit it.
env={'SystemRoot':r'C:\Windows','WINDIR':r'C:\Windows','PATH':r'C:\Windows\System32;C:\Windows','TEMP':str(out),'TMP':str(out),'LOCALAPPDATA':str(out),'USERPROFILE':str(out),'PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':source,'AGENTTALK_SELF':'liaison','FAKE_SECRET':'made-up-secret'}
if os.name!='nt': env={'PATH':'/usr/bin:/bin','HOME':str(out),'TMPDIR':str(out),'PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':source,'AGENTTALK_SELF':'liaison','FAKE_SECRET':'made-up-secret'}
shim="import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('agenttalk',run_name='__main__')"
helper=r'''import json,sys
from pathlib import Path
from agenttalk.store import Store
s=Store(Path(sys.argv[1])); mode=sys.argv[2]
if mode == 'messages':
 print(json.dumps([{'id':m.id,'from':m.sender,'to':m.recipient,'kind':m.kind,'body':m.body,'meta':m.meta} for m in s.valid_messages()]))
elif mode == 'web':
 from agenttalk import web
 print(json.dumps(web.build_attention(web.RootDescriptor(s,'team'),actions_enabled=True),default=str))
elif mode == 'leadchat':
 from agenttalk import web
 print(json.dumps(web.build_lead_chat(web.RootDescriptor(s,'team')),default=str))
elif mode == 'dashboard':
 from agenttalk import intents
 i=s.write_intent('reply',{'to_request':'esc-matrix','body':'ANSWER target'}); intents.drain_intents(s,pid=123,max_per_tick=1)
 print(json.dumps(s.read_intent(i['intent_id']),default=str))
elif mode == 'card':
 from agenttalk import web, intents
 items=web.build_attention(web.RootDescriptor(s,'team'),actions_enabled=True).get('items',[])
 choices=[x['answer_escalation'] for x in items if x.get('answer_escalation')]
 if not choices: print(json.dumps({'state':'unavailable','reason':'no answerable operator card'}))
 else:
  choice=choices[0]; payload={'to_request':choice['to_request'],'body':'ANSWER target'}
  if choice.get('question_id'): payload['question_id']=choice['question_id']
  i=s.write_intent('answer_escalation',payload); intents.drain_intents(s,pid=123,max_per_tick=1)
  print(json.dumps({'card':choice,'intent':s.read_intent(i['intent_id'])},default=str))
'''
body_files = {}
for label, body in [('q1','Question 1: choose blue'),('q2','Question 2: choose red'),('first','First answer'),('withdraw','withdraw'),('answer','ANSWER target'),('suggested','ANSWER suggested')]:
 path=out/(label+'.txt'); path.write_text(body,encoding='utf-8'); body_files[body]=str(path)
log=out/'raw.jsonl'
def child(argv,input=None):
 try:
  q=subprocess.run(argv,cwd=str(out),env=env,input=input,text=True,encoding='utf-8',errors='replace',capture_output=True,timeout=40)
  return {'exit':q.returncode,'stdout':q.stdout,'stderr':q.stderr}
 except subprocess.TimeoutExpired: return {'exit':None,'stdout':'','stderr':'TIMEOUT'}
def cli(root,args,stdin=None):
 return child([python,'-I','-c',shim,source,'--root',str(root),*args],stdin)
def api(root,mode):
 code="import sys;sys.path.insert(0,sys.argv.pop(1));"+helper
 return child([python,'-I','-c',code,source,str(root),mode])
def record(f,label,r): f.write(json.dumps({'step':label,**r},ensure_ascii=False)+'\n'); f.flush(); return r
def messages(f,root,label):
 r=record(f,label,api(root,'messages'))
 try: return json.loads(r['stdout'])
 except (ValueError,TypeError): return None
def backup(src,dst): shutil.copytree(src,dst)
def cmd(f,root,label,args,stdin=None): return record(f,label,cli(root,args,stdin))
def extract_action(r):
 # Only literal complete command lines, not placeholders or truncated advice.
 for line in (r['stdout']+'\n'+r['stderr']).splitlines():
  m=re.search(r'agenttalk (reply|relay operator-answer) ([^#\r\n]+)',line)
  if m and '<' not in m.group(2) and '>' not in m.group(2):
   import shlex
   try: return shlex.split(m.group(1)+' '+m.group(2),posix=True)
   except ValueError: pass
 return None

def main():
 histories=list(itertools.product((1,2),('single','repeat','different'),('ordinary','operator'),('direct','group'),('open','answered','withdrawn')))[opt.start-1:opt.start-1+opt.limit]
 with log.open('w',encoding='utf-8') as f:
  template=out/'template'; template.mkdir(exist_ok=True)
  for label,args in [('init',['init','--agents','alice,bob,liaison,other','--no-packs']),('role',['roster','set-role','liaison','lead']),('operator',['roster','set-operator-facing','liaison']),('group',['roster','set-group','audience','liaison,other'])]:
   r=cmd(f,template,'template/'+label,args)
   if r['exit']!=0: raise RuntimeError('template setup failed: '+label)
  results=[]
  for i,(askers,kind,mark,delivery,first) in enumerate(histories,opt.start+72):
   name=f'{i:02d}-{askers}-{kind}-{mark}-{delivery}-{first}'; root=out/name; backup(template,root)
   row={'id':i,'history':name,'setup':[],'views':{},'actions':{}}
   def ask(who,text):
    meta=['--meta','request_id=esc-matrix']+(['--meta','needs_operator=true'] if mark=='operator' else [])
    if delivery=='direct': args=['send','--from',who,'--to','liaison','--kind','question',*meta,'--print-id','--file',body_files[text]]
    else: args=['broadcast','--from',who,'--to-group','audience','--kind','question',*meta,'--print-id','--file',body_files[text]]
    r=cmd(f,root,name+'/ask-'+who,args); row['setup'].append({'args':args,'exit':r['exit']}); return r
   a=ask('alice','Question 1: choose blue')
   initial=messages(f,root,name+'/messages-first')
   q1=next((m for m in initial or [] if m['from']=='alice' and m['to']=='liaison' and m['kind']=='question'),None)
   if a['exit']!=0 or not q1: row['error']='first question not created'; results.append(row); continue
   if first=='answered':
    r=cmd(f,root,name+'/answer-first',['reply','--from','liaison','--to-id',q1['id'],'--file',body_files['First answer'],'--quiet']); row['setup'].append({'first_answer':r['exit']})
   elif first=='withdrawn':
    r=cmd(f,root,name+'/withdraw-first',['rescind','--from','alice','--to-request','esc-matrix','--to-id',q1['id'],'--file',body_files['withdraw'],'--quiet']); row['setup'].append({'first_withdraw':r['exit']})
   if kind!='single' or askers==2:
    who='alice'; text='Question 1: choose blue' if kind=='repeat' else 'Question 2: choose red'
    a=ask(who,text)
    if a['exit']!=0: row['error']='second question refused during setup'; results.append(row); continue
   if askers==2:
    a=ask('bob','Question 2: choose red')
    if a['exit']!=0: row['error']='second asker refused during setup'; results.append(row); continue
   for label,args in [('status',['status','--json']),('sync',['sync','--for','liaison','--json']),('threads',['threads','--for','liaison','--all','--json']),('attention',['attention','--for','liaison','--json'])]:
    r=cmd(f,root,name+'/view-'+label,args); row['views'][label]=r
   row['views']['dashboard']=record(f,name+'/view-dashboard',api(root,'web'))
   row['views']['open_decisions']=record(f,name+'/view-open-decisions',api(root,'leadchat'))
   before=messages(f,root,name+'/before-actions'); row['questions']=[m for m in before or [] if m['kind']=='question' and m['to']=='liaison']
   for mode in ('reply','relay','dashboard','card'):
    branch=out/(name+'-'+mode); backup(root,branch)
    if mode=='reply': action=cmd(f,branch,name+'/reply',['reply','--from','liaison','--to-request','esc-matrix','--file',body_files['ANSWER target']])
    elif mode=='relay': action=cmd(f,branch,name+'/relay',['relay','operator-answer','--from','liaison','--to-request','esc-matrix','--file',body_files['ANSWER target']])
    else: action=record(f,name+'/'+mode+'-answer',api(branch,mode))
    after=messages(f,branch,name+'/'+mode+'-after')
    original={m['id'] for m in before or []}; sent=[m for m in after or [] if m['id'] not in original and m['from']=='liaison']
    result={'result':action,'sent':sent,'suggestion':None,'suggestion_result':None}
    if action['exit'] not in (0,None):
     parsed=extract_action(action)
     if parsed:
      result['suggestion']=parsed; result['suggestion_result']=cmd(f,branch,name+'/'+mode+'-suggestion',parsed+['--file',body_files['ANSWER suggested']])
    for view,args in [('threads',['threads','--for','liaison','--all','--json']),('attention',['attention','--for','liaison','--json'])]:
     result['after_'+view]=cmd(f,branch,name+'/'+mode+'-after-'+view,args)
    row['actions'][mode]=result
   results.append(row); (out/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
   print(name,flush=True)
  (out/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__': main()






