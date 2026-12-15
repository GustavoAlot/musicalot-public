import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {setImmediate} from 'node:timers/promises';
import {Window} from 'happy-dom';
import {createApplication} from '../../src/musicalot/static/ui.mjs';
import {ReviewDrafts, confidencePercent, filterRows, canCreate} from '../../src/musicalot/static/view-model.mjs';

const html = await readFile(new URL('../../src/musicalot/static/index.html',import.meta.url),'utf8');
const candidate = id => ({video_id:id,title:'A song',artists:['Artist'],album:'An album',duration_seconds:200,confidence:.83,official:true,reasons:[]});
function fixture() {
  const tracks = [
    {track:{position:1,title:'A song',artists:['Artist'],album:'An album'},status:'doubtful',decision:null,selected_video_id:null,candidates:[candidate('aaaaaaaaaaa'),candidate('bbbbbbbbbbb')]},
    {track:{position:2,title:'Missing song',artists:['Artist'],album:'An album'},status:'not_found',decision:null,selected_video_id:null,candidates:[]},
    {track:{position:3,title:'Found song',artists:['Artist'],album:'An album'},status:'found',decision:'automatic',selected_video_id:'ccccccccccc',candidates:[candidate('ccccccccccc')]},
  ];
  return {id:'unit-task',status:'review',mode:'transfer',import_id:'unit-import',progress:{name:'Test playlist',stage:'review',total:3,searched:3},
    report:{name:'Test playlist',stage:'review',total:3,source_total:3,searched:3,found:1,doubtful:1,not_found:1,errors:0,added:0,pending:2,skipped:0,tracks}};
}
async function setup(t, task = fixture(), extras = [], intercept = null) {
  const win = new Window({url:'http://127.0.0.1:8765',settings:{disableJavaScriptFileLoading:true,disableJavaScriptEvaluation:true,disableCSSFileLoading:true}});
  win.document.write(html);
  const calls=[];
  const config={csrf:'unit-csrf',connected:true,oauth_configured:true,tokens_saved:true,account:{name:'Unit account'},auth:{stage:'idle'}};
  const request=async(path,init={})=>{
    calls.push({path,...init});
    if (intercept) {
      const response = await intercept(path,init);
      if (response !== undefined) return response;
    }
    if(path==='/config') return structuredClone(config);
    if(path==='/tasks') return structuredClone([task,...extras]);
    const detail = [task,...extras].find(item => path === '/tasks/' + item.id);
    if(detail) return structuredClone(detail);
    if(path.endsWith('/review')){
      const row=task.report.tracks.find(r=>r.track.position===init.body.position);
      row.decision=init.body.skip?'skip':'manual'; row.selected_video_id=init.body.video_id || null;
      task.report.pending--; return structuredClone(task);
    }
    if(path.endsWith('/apply')){ task.status='queued'; return {ok:true}; }
    return structuredClone(task);
  };
  const app=createApplication(win.document,{request,poll:false,selected:task.id});
  await app.ready;
  t.after(async()=>{app.destroy(); await win.happyDOM.abort(); win.close();});
  return {win,document:win.document,app,task,calls,config};
}
async function until(check) {
  for(let i=0;i<40;i++){ if(check())return; await setImmediate(); }
  assert.ok(check(),'Async UI action did not complete');
}

test('transfer is primary, file matching and export are secondary actions',async t=>{
  const {document}=await setup(t);
  assert.ok(document.querySelector('main .workspace #transfer-form'));
  assert.equal(document.querySelectorAll('[role=tablist]').length,0);
  assert.equal(document.getElementById('import-dialog').open,false);
  document.getElementById('open-import').click();
  assert.equal(document.getElementById('import-dialog').open,true);
  assert.ok(document.querySelector('[data-filter=not_found]'));
});

test('choosing a candidate never confirms automatically',async t=>{
  const {document,calls}=await setup(t);
  const radio=document.querySelector('[data-choice="1"][value="bbbbbbbbbbb"]');
  assert.equal(document.querySelector('[data-approve="1"]').disabled,true);
  radio.click();
  assert.equal(document.querySelector('[data-approve="1"]').disabled,false);
  assert.equal(calls.filter(c=>c.path.endsWith('/review')).length,0);
});

test('polling does not replace candidate controls or lose an unconfirmed selection',async t=>{
  const {document,app,task,calls}=await setup(t);
  const picker=document.querySelector('.candidate-picker'); picker.open=true;
  const radio=document.querySelector('[data-choice="1"][value="bbbbbbbbbbb"]'); radio.click(); radio.focus();
  task.report.added=1;
  await app.refresh();
  assert.equal(document.querySelector('[data-choice="1"][value="bbbbbbbbbbb"]'),radio);
  assert.equal(radio.checked,true);
  await app.refresh(true);
  assert.equal(document.querySelector('[data-choice="1"][value="bbbbbbbbbbb"]').checked,true);
  assert.equal(calls.filter(c=>c.path.endsWith('/review')).length,0);
});

test('confirmation submits exactly the candidate the user chose',async t=>{
  const {document,calls}=await setup(t);
  document.querySelector('[data-choice="1"][value="bbbbbbbbbbb"]').click();
  document.querySelector('[data-approve="1"]').click();
  await until(()=>calls.some(c=>c.path.endsWith('/review')));
  const request=calls.find(c=>c.path.endsWith('/review'));
  assert.deepEqual(request.body,{position:1,video_id:'bbbbbbbbbbb'});
});

test('polling keeps task action buttons alive during clicks',async t=>{
  const {document,app,task}=await setup(t);
  const button=document.querySelector('[data-task=unit-task]');
  task.progress.searched=2;
  await app.refresh();
  assert.equal(document.querySelector('[data-task=unit-task]'),button);
});

test('choices can be drafted while searching but cannot be confirmed before the search releases its lock',async t=>{
  const task=fixture(); task.status='running'; task.report.stage='searching';
  const {document,calls}=await setup(t,task);
  document.querySelector('[data-choice="1"][value="bbbbbbbbbbb"]').click();
  assert.equal(document.querySelector('[data-approve="1"]').disabled,true);
  document.querySelector('[data-approve="1"]').click();
  assert.equal(calls.filter(c=>c.path.endsWith('/review')).length,0);
  assert.equal(document.querySelector('[data-skip="2"]').disabled,true);
});

test('closing results stays closed on the next update',async t=>{
  const {document,app}=await setup(t);
  document.querySelector('[data-close-detail]').click();
  await app.refresh();
  assert.equal(document.getElementById('detail').hidden,true);
});

test('playlist creation needs a separate explicit confirmation',async t=>{
  const task=fixture(); task.report.pending=0;
  task.report.tracks[0].decision='manual'; task.report.tracks[0].selected_video_id='aaaaaaaaaaa'; task.report.tracks[1].decision='skip'; task.report.skipped=1;
  const {document,calls}=await setup(t,task);
  document.querySelector('[data-create]').click();
  assert.equal(document.getElementById('confirm-dialog').open,true);
  assert.equal(calls.filter(c=>c.path.endsWith('/apply')).length,0);
  document.getElementById('confirm-create').click();
  await until(()=>calls.some(c=>c.path.endsWith('/apply')));
  assert.deepEqual(calls.find(c=>c.path.endsWith('/apply')).body,{confirm:true});
});

test('drafts are isolated by operation and cannot fabricate unavailable candidates',()=>{
  const drafts=new ReviewDrafts(), row=fixture().report.tracks[0];
  drafts.choose('one',1,'bbbbbbbbbbb');
  assert.equal(drafts.candidate('one',row),'bbbbbbbbbbb');
  assert.equal(drafts.candidate('two',row),null);
  row.candidates=[];
  assert.equal(drafts.candidate('one',row),null);
});

test('quota pause shows saved additions and requires confirmation to continue',async t=>{
  const task=fixture(); task.status='paused';
  Object.assign(task.report,{stage:'paused',playlist_id:'PLtest',pending:0,added:1,error:'Cota esgotada. Retome quando renovar.'});
  Object.assign(task.progress,task.report);
  const {document,calls}=await setup(t,task);
  assert.equal(document.querySelector('[data-action="resume"]'),null);
  assert.match(document.querySelector('.task-message').textContent,/Cota esgotada/);
  assert.equal(document.querySelector('progress').value,1);
  document.querySelector('[data-create]').click();
  assert.equal(document.getElementById('confirm-dialog').open,true);
  assert.equal(calls.filter(c=>c.path.endsWith('/apply')).length,0);
});

test('missing songs and pending decisions have direct filters',()=>{
  const rows=fixture().report.tracks;
  assert.equal(filterRows(rows,'attention').length,2);
  assert.equal(filterRows(rows,'not_found')[0].track.position,2);
  assert.equal(filterRows(rows,'found')[0].track.position,3);
});

test('pending reviews or a disconnected account prevent playlist creation',()=>{
  const task=fixture();
  assert.equal(canCreate(task,true),false);
  task.report.pending=0;
  assert.equal(canCreate(task,false),false);
  assert.equal(canCreate(task,true),true);
});

test('percentages distinguish exactly fifty from a score just above the acceptance limit',()=>{
  assert.equal(confidencePercent(.5),'50');
  assert.equal(confidencePercent(.5001),'50,01');
});

test('history labels the operation type independently of its completion status',async t=>{
  const task=fixture(); task.mode='export'; task.status='complete';
  const imported=fixture(); imported.id='imported-task'; imported.mode='import';
  const transfer=fixture(); transfer.id='transfer-task'; transfer.mode='transfer';
  const {document}=await setup(t,task,[imported,transfer]);
  assert.equal(document.querySelector('[data-id="unit-task"] .operation-tag').textContent,'Só extração');
  assert.equal(document.querySelector('[data-id="imported-task"] .operation-tag').textContent,'Importação de arquivo');
  assert.equal(document.querySelector('[data-id="transfer-task"] .operation-tag').textContent,'Transferência completa');
});

test('viewing a playlist expands that history item without scrolling the page',async t=>{
  const other=fixture(); other.id='second-task'; other.report.name='Another playlist';
  const {document,win,app}=await setup(t,fixture(),[other]);
  let scrollCalls=0;
  win.scrollTo=()=>{scrollCalls++;};
  document.getElementById('detail').scrollIntoView=()=>{scrollCalls++;};
  document.querySelector('[data-task="second-task"]').click();
  await until(()=>app.state.task?.id==='second-task' && !document.getElementById('detail').hidden);
  const detail=document.getElementById('detail');
  assert.equal(detail.closest('.task').dataset.id,'second-task');
  assert.equal(document.querySelector('[data-id="unit-task"] .task-detail-host').childElementCount,0);
  assert.equal(document.querySelector('[data-task="second-task"]').getAttribute('aria-expanded'),'true');
  assert.equal(document.querySelector('[data-task="unit-task"]').getAttribute('aria-expanded'),'false');
  assert.equal(scrollCalls,0);
});

test('the history toggle collapses its own results and stays collapsed after polling',async t=>{
  const {document,app}=await setup(t);
  document.querySelector('[data-task="unit-task"]').click();
  assert.equal(document.getElementById('detail').hidden,true);
  assert.equal(document.querySelector('[data-task="unit-task"]').getAttribute('aria-expanded'),'false');
  await app.refresh();
  assert.equal(document.getElementById('detail').hidden,true);
  document.querySelector('[data-task="unit-task"]').click();
  await until(()=>!document.getElementById('detail').hidden);
  assert.equal(document.getElementById('detail').closest('.task').dataset.id,'unit-task');
});

test('confirming a version returns the song list to its first page and its own top',async t=>{
  const task=fixture();
  task.report.tracks=Array.from({length:30},(_,i)=>({...structuredClone(task.report.tracks[0]),track:{...task.report.tracks[0].track,position:i+1}}));
  Object.assign(task.report,{total:30,source_total:30,searched:30,pending:30,doubtful:30,found:0,not_found:0});
  const {document,win,app,calls}=await setup(t,task);
  let scrollCalls=0;
  win.scrollTo=()=>{scrollCalls++;};
  document.getElementById('detail').scrollIntoView=()=>{scrollCalls++;};
  document.querySelector('[data-page="next"]').click();
  assert.equal(app.state.page,1);
  document.querySelector('.rows').scrollTop=350;
  document.querySelector('[data-choice="26"][value="bbbbbbbbbbb"]').click();
  document.querySelector('[data-approve="26"]').click();
  await until(()=>app.state.page===0 && document.querySelector('.track-row')?.dataset.position==='1');
  assert.equal(document.querySelector('.rows').scrollTop,0);
  assert.equal(app.state.filter,'attention');
  assert.deepEqual(calls.find(c=>c.path.endsWith('/review')).body,{position:26,video_id:'bbbbbbbbbbb'});
  assert.equal(scrollCalls,0);
});

test('background updates preserve the position inside an expanded list',async t=>{
  const {document,app,task}=await setup(t);
  const host=document.getElementById('detail').parentElement;
  document.querySelector('.rows').scrollTop=125;
  task.report.added=1;
  await app.refresh();
  assert.equal(document.querySelector('.rows').scrollTop,125);
  assert.equal(document.getElementById('detail').parentElement,host);
});

test('an explicit refresh after confirmation waits for an older poll and then loads the new decision',async t=>{
  const task=fixture();
  let hold=false, release;
  const intercept=async path=>{
    if(hold && path==='/tasks/unit-task'){
      hold=false;
      const snapshot=structuredClone(task);
      return await new Promise(resolve=>{release=()=>resolve(snapshot);});
    }
  };
  const {document,app,calls}=await setup(t,task,[],intercept);
  document.querySelector('[data-choice="1"][value="bbbbbbbbbbb"]').click();
  hold=true;
  const polling=app.refresh();
  await until(()=>Boolean(release));
  document.querySelector('[data-approve="1"]').click();
  await until(()=>calls.some(c=>c.path.endsWith('/review')));
  release();
  await polling;
  await until(()=>app.state.task.report.tracks[0].decision==='manual');
  assert.equal(app.state.task.report.pending,1);
});

test('normal sign-in never asks an end user to upload client credentials',async t=>{
  const {document,app,config,calls}=await setup(t);
  config.connected=false; config.tokens_saved=false; config.oauth_configured=false;
  await app.refresh();
  document.getElementById('connect').click();
  await until(()=>!document.getElementById('notice').hidden);
  assert.equal(document.getElementById('google-dialog').open,false);
  assert.match(document.getElementById('notice-text').textContent,/quem mantém o Musicalot/);
  assert.equal(calls.some(c=>c.path==='/auth/start'),false);
  document.getElementById('open-settings').click();
  assert.equal(document.getElementById('google-dialog').open,true);
});

test('a configured app takes a single Google button click to start authorization',async t=>{
  const response={stage:'waiting',method:'browser',url:'https://accounts.google.com/o/oauth2/v2/auth?client_id=unit-test'};
  const {document,win,calls}=await setup(t,fixture(),[],async path=>path==='/auth/start'?response:undefined);
  const popup={location:{href:''},close(){}};
  win.open=()=>popup;
  document.getElementById('connect').click();
  await until(()=>popup.location.href===response.url);
  assert.equal(calls.filter(c=>c.path==='/auth/start').length,1);
  assert.equal(calls.filter(c=>c.path==='/auth/client').length,0);
  assert.equal(document.getElementById('google-dialog').open,false);
});

test('public signed-out view offers login and clears the previous history',async t=>{
  const {document,app,config,calls}=await setup(t);
  Object.assign(config,{mode:'public',logged_in:false,account_id:null,connected:false,tokens_saved:false});
  const before=calls.length;
  await app.refresh(true);
  assert.equal(document.getElementById('public-welcome').hidden,false);
  assert.equal(document.querySelector('.workspace').hidden,true);
  assert.equal(document.getElementById('open-settings').hidden,true);
  assert.equal(document.getElementById('public-policy').hidden,false);
  assert.equal(document.querySelectorAll('.task').length,0);
  assert.equal(document.getElementById('detail').textContent,'');
  assert.equal(calls.slice(before).some(call=>call.path==='/tasks'),false);
});

test('switching public accounts discards drafts and the old expanded playlist',async t=>{
  const {document,app,config}=await setup(t);
  Object.assign(config,{mode:'public',logged_in:true,account_id:'first'});
  await app.refresh(true); await app.openTask('unit-task');
  app.drafts.choose('unit-task',1,'bbbbbbbbbbb');
  config.account_id='second';
  await app.refresh(true);
  assert.equal(app.state.selected,null);
  assert.equal(app.drafts.choices.size,0);
  assert.equal(document.getElementById('detail').hidden,true);
  assert.equal(document.querySelector('.workspace').hidden,false);
});

test('public data deletion needs its own confirmation',async t=>{
  const {document,app,config,calls}=await setup(t);
  Object.assign(config,{mode:'public',logged_in:true,account_id:'first'});
  await app.refresh(true);
  document.getElementById('delete-account').click();
  assert.equal(document.getElementById('delete-dialog').open,true);
  assert.equal(calls.some(call=>call.path==='/account/delete'),false);
  document.getElementById('confirm-delete').click();
  await until(()=>calls.some(call=>call.path==='/account/delete'));
  assert.equal(calls.filter(call=>call.path==='/account/delete').length,1);
});
