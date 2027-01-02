import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const source = fs.readFileSync(new URL('../src/agenttalk/web_static/console.js', import.meta.url), 'utf8');
function extract(name) {
  const start = source.indexOf('function ' + name + '(');
  assert.ok(start >= 0, name);
  const open = source.indexOf('{', start); let depth = 0;
  for (let i = open; i < source.length; i++) {
    if (source[i] === '{') depth++;
    if (source[i] === '}' && --depth === 0) return source.slice(start, i + 1);
  }
  throw new Error('unterminated ' + name);
}
function harness() {
  return new Function(`
    let state={view:'sessions',sessionRid:'r'}, rootGeneration=1, project='p';
    let threadCache={}, threadNotFound={}, threadErrors={}, threadPending={}, threadAgain={}, threadSeq=0, threadShownSeq={};
    const pending=[];
    function currentRootId(){return project} function threadKey(r){return project+':'+r}
    function rootUrl(url){return url} function rootPayloadMatches(){return true} function stampAuxPayload(){}
    function renderActiveViewFromPoll(){} function findThreadMeta(){return null} function threadChip(){return null}
    function transcriptEntry(m){return el('div','entry',m.body)}
    function el(tag,cls,text){return {text:text || '',children:[],appendChild(v){this.children.push(v)}}}
    function transcriptEmpty(title,description){return el('div','empty',title+' '+description)}
    function fetch(){return new Promise(resolve=>pending.push(resolve))}
    ${extract('fetchThread')}
    ${extract('transcriptCard')}
    return {fetchThread,transcriptCard,pending, switchRoot(){project='q';rootGeneration++},
      clearPending(){threadPending={}}};
  `)();
}
const flush = () => new Promise(resolve => setImmediate(resolve));
const good = (extra={}) => ({ok:true,status:200,json:async()=>({request_id:'r',messages:[{body:'answer'}],...extra})});
const error = detail => ({ok:false,status:500,json:async()=>({error:'threads_unavailable',detail})});
const text = node => [node.text, ...node.children.map(text)].join(' ');

test('unreadable before and after a transcript, incomplete, then recovery', async () => {
  const h = harness();
  h.fetchThread('r'); h.pending.shift()(error('<b>locked</b>')); await flush();
  assert.match(text(h.transcriptCard()), /Cannot read this thread now.*<b>locked<\/b>/);
  h.fetchThread('r',true); h.pending.shift()(good()); await flush();
  assert.match(text(h.transcriptCard()), /answer/);
  h.fetchThread('r',true); h.pending.shift()(error('busy')); await flush();
  assert.match(text(h.transcriptCard()), /This may be out of date.*busy.*answer/);
  h.fetchThread('r',true); h.pending.shift()(good({incomplete:2})); await flush();
  assert.match(text(h.transcriptCard()), /This thread may be incomplete: 2 message file\(s\) of this project cannot be read\..*answer/);
  h.fetchThread('r',true); h.pending.shift()(good()); await flush();
  assert.doesNotMatch(text(h.transcriptCard()), /incomplete|out of date|busy/);
});

test('late error cannot replace a newer good answer or cross projects', async () => {
  const h = harness();
  h.fetchThread('r'); h.clearPending(); h.fetchThread('r',true);
  const old = h.pending.shift(), fresh = h.pending.shift();
  fresh(good()); await flush(); old(error('late')); await flush();
  assert.doesNotMatch(text(h.transcriptCard()), /late/);
  h.fetchThread('r',true); const other = h.pending.shift(); h.switchRoot();
  other(error('other project')); await flush();
  assert.doesNotMatch(text(h.transcriptCard()), /other project/);
});
