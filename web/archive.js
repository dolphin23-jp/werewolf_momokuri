// Only the command journal is ever restored. A downloaded end report can also
// contain review data, which is never rendered from the file or sent to the engine.
const storagePrefix='momokuri-11:';
let journal=null, storageWarning=false, restoredReplay=false;
const slots={running:null,finished:null};

function loadSlots(){
 for(const slot in slots){
  try{
   const saved=JSON.parse(localStorage.getItem(storagePrefix+slot));
   const data=saved?.record;
   slots[slot]=['momokuri-11.1','momokuri-15.1','momokuri-21.1','momokuri-29.1','momokuri-30.1','momokuri-33.1'].includes(data?.format)&&data.setup&&Array.isArray(data.position)
    &&Array.isArray(data.actions)&&Number.isFinite(saved.at)?saved:null;
  }catch{slots[slot]=null;storageWarning=true}
 }
}
function sameRecord(a,b){
 return !!a?.setup&&!!b?.setup&&a.setup.seed===b.setup.seed&&a.setup.variant===b.setup.variant&&a.setup.human===b.setup.human;
}
function savePosition(record){
 journal=record;
 const slot=game.outcome?'finished':'running';
 const item={record,at:Date.now()};
 slots[slot]=item;
 const completed=game.outcome&&sameRecord(slots.running?.record,record);
 if(completed)slots.running=null;
 try{
  localStorage.setItem(storagePrefix+slot,JSON.stringify(item));
  storageWarning=false;
  if(completed){
   const saved=JSON.parse(localStorage.getItem(storagePrefix+'running'));
   if(sameRecord(saved?.record,record))localStorage.removeItem(storagePrefix+'running');
  }
 }catch{storageWarning=true}
}
function saveFile(data,kind){
 const file=new Blob([JSON.stringify(data,null,2)],{type:'application/json'});
 const link=document.createElement('a');link.href=URL.createObjectURL(file);
 link.download='momokuri-'+kind+'-'+game.variant+'-'+Date.now()+'.json';link.click();
 setTimeout(()=>URL.revokeObjectURL(link.href),5000);
}
function positionLabel(record){
 const [day,phase]=record.position;
 const {variant,human}=record.setup;
 return '特殊'+variant+'　'+day+'日目 '+(phases[phase]||'')+'　'+(human==null?'観戦':names[human]);
}
function archive(){
 if(game){
  modal('対局を保存',`<h3>${esc(positionLabel(journal))}</h3>
  <p>${storageWarning?'この環境では自動保存が使えません。ページを閉じる前にファイルを保存してください。':'このブラウザに自動保存しました。村の設定の「続きから」で再開できます。'}</p>
  ${btn('export',icon('save')+'途中記録をダウンロード','primary wide')}
  <p>ほかの端末に移すときは同じ版の「対局記録」からファイルを開きます。密話と配役の再現に使える情報を含むため、対局中の共有は避けてください。</p>`);
  return;
 }
 const cards=Object.entries(slots).filter(([,item])=>item).map(([key,item])=>{
  const live=key==='running';
  return `<div class="history"><div class="between"><b>${live?'中断した対局':'前回の対局'}</b>
    <small>${esc(new Date(item.at).toLocaleString('ja-JP',{dateStyle:'short',timeStyle:'short'}))}</small></div>
    <p>${esc(positionLabel(item.record))}</p><div class="between">
    ${btn('load:'+key,icon('play')+(live?'続きから':'リプレイ'),live?'primary':'dark')}
    ${btn('forget:'+key,'削除','link')}</div></div>`;
 }).join('');
 modal('対局記録',cards+`<p>${storageWarning?'この環境での記録はページを閉じると消えます。ゲーム内でダウンロードしたJSONを選んでください。':'同じブラウザに途中の対局と終局した対局を各1件保存します。別の端末やブラウザでは保存したJSONを選んでください。'}</p>
 <div class="file-choice"><label for="record-file" class="dark wide">${icon('history')} 記録ファイルを開く</label>
 <input type="file" id="record-file" accept=".json,application/json"></div>
 <p>Phase 11・15・21 の記録に対応しています。再現には少し時間がかかります。</p>`);
}
function overwriteWarning(next){
 modal('中断した対局があります','<p>続けると途中の自動保存が置き換わります。前の対局を残すには、再開して「保存」からダウンロードしてください。</p>'+
   btn(next,'保存を置き換えて続ける','primary wide')+btn('close','戻る','light wide'));
}
let selectedRecord=null;
function restoreRecord(record){
 const finished=record?.position?.[1]==='ended';
 if(!finished&&slots.running&&slots.running.record.checksum!==record?.checksum&&selectedRecord!==record){
  selectedRecord=record;
  overwriteWarning('replace-file');return;
 }
 selectedRecord=null;
 restoredReplay=finished;
 $('modal').close();
 $('load-progress').removeAttribute('value');
 $('restoring').hidden=false;
 $('restore-label').textContent='対局を復元しています…';
 send({type:'restore',record});
}
async function openJournal(file){
 if(!file||pending)return;
 try{
  if(file.size>8*1024*1024)throw Error();
  const data=JSON.parse(await file.text());
  if(pending||game||!$('modal').open)return;
  const record=data.record??data;
  if(!record?.setup||!Array.isArray(record.actions)||!Array.isArray(record.position))throw Error();
  restoreRecord(record);
 }catch{
  modal('記録を開けませんでした','<p>この版で保存した8 MB以下のJSONファイルを選んでください。</p>'+btn('archive','対局記録に戻る','light wide'));
 }
}
function seek(index,seat=game.pov,reveal=game.replay?.reveal??false){
 if(pending)return;
 send({type:'frame',index,seat,reveal});
}
function replayControls(s){
 const r=s.replay;
 const chapter=r.chapters.filter(c=>c.index<=r.index).at(-1);
 return `<div class="between seek-head">
 <select id="chapter" aria-label="場面に移動">${r.chapters.map(c=>opt(c.index,
  c.day+'日目 '+(c.phase==='voting'?'投票 '+c.round:phases[c.phase]),c.index===chapter.index)).join('')}</select>
 ${btn('reveal',r.reveal?'配役を隠す':'配役を見る','link',r.index===r.last?'disabled':'')}
 <small id="position">${r.index+1} / ${r.last+1}</small></div>
 <input id="seek" type="range" min="0" max="${r.last}" value="${r.index}" aria-label="リプレイ位置">
 <div class="line playbar">${btn('prev','前へ','light',r.index===0?'disabled':'')+
 btn('auto',icon(auto?'pause':'play')+(auto?'停止':r.index===r.last?'最初から':'再生'),'dark')+
 btn('speed',speed+'×','light')+btn('next','次へ','light',r.index===r.last?'disabled':'')+
 btn('result','結果へ','primary')}</div>`;
}
loadSlots();
