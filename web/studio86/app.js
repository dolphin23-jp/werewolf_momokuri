'use strict';
const $=id=>document.getElementById(id),D=dataset.cases;
const names=['村長','モモ','レオン','リリィ','シオン','ガルド','ノエル','ルカ','ツバキ','フィン'];
const roles={villager:'村人',seer:'占い師',hunter:'狩人',medium:'霊能者',bat:'蝙蝠',noble:'貴族',magician:'魔術師',slave:'奴隷',fox:'妖狐',wolf:'人狼',spy:'スパイ',madman:'狂人'};
const setup={A:'村2 狼2 占2 狂1 狩1 狐1 蝙1',B:'村3 狼2 占1 霊1 狂1 貴1 奴1',C:'村2 狼2 占1 霊1 狂1 狩1 狐1 魔1',F:'村2 狼2 占1 霊1 狩2 狐1 狂かスパイ1'};
const sides={village:'村勝利',wolves:'狼勝利',fox:'狐勝利',draw:'引き分け'};
const modes={quiet:'宣言せずに投票',declare:'投票を宣言',other:'別の働きかけ',undecided:'発言方針は未定'};
const labels={ask:'質問',why:'根拠の質問',opinion:'意見の質問',ballot:'昨日の投票への質問',suspect:'疑い',support:'支持',nominate:'投票宣言',vote:'投票依頼',guard:'護衛依頼',divine:'占い依頼',revive:'蘇生依頼',withdraw:'撤回',follow:'提案に同意',agree:'賛同',dissent:'反対',counter:'対案',fox:'狐の指摘',answer:'回答',refuse:'回答拒否',pp:'PP'};
const format='momokuri-eval-86.1',storageKey=format+'/'+dataset.id;
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'","&#39;");
const prose=x=>esc(x).replace(/席([0-9])/g,(_,i)=>names[i]);
const face=i=>`<span class="face" style="background-position:${i%5*25}% ${Math.floor(i/5)*100}%"></span>`;
const pct=x=>Math.round(100*x)+'%',pad=n=>String(n).padStart(2,'0');
const ids=d=>d.alive.filter(i=>i!==1);
const opts=(o)=>Object.entries(o).map(([v,t])=>`<option value="${esc(v)}">${esc(t)}</option>`).join('');
const targets=d=>opts(Object.fromEntries(ids(d).map(i=>[i,names[i]])));
const line=e=>`<div class="line">${face(e.actor)}<div><b>${names[e.actor]}</b>${e.claim?'<span class="pill">CO</span>':''}<div>${prose(e.text)}</div></div></div>`;
const table=(h,rows)=>'<table><thead><tr>'+h.map(t=>'<th>'+t+'</th>').join('')+'</tr></thead><tbody>'+rows.map(([r,t])=>'<tr class="'+(t?'diff':'')+'">'+r.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
let answers={},drafts={},pos=0,work=null;
const current=()=>D[pos];
function announce(s){$('alert').textContent=s}
function download(file,data){
 const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
 const a=document.createElement('a');a.href=url;a.download=file;a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
}
function payload(){return {format,queue:dataset.id,answers:D.map(d=>answers[d.key]).filter(Boolean)}}
function parse(file){
 if(file.format!==format||file.queue!==dataset.id||!Array.isArray(file.answers))throw Error('別の評価セットです。');
 const obj={};
 for(const a of file.answers){
  const d=D.find(d=>d.key===a.key);
  if(!d||obj[a.key]||![...ids(d),-1].includes(a.target)||!Object.hasOwn(modes,a.mode)||(a.reactions!=null&&(typeof a.reactions!=='object'||Object.entries(a.reactions).some(([k,v])=>!/^\d-\d$/.test(k)||!['','reasonable','follow','ignore','misread','other'].includes(v))))||!Array.isArray(a.trials)||a.trials.length>10||a.trials.some(t=>!t||typeof t.text!=='string'||typeof t.meaning!=='string'||typeof t.changes!=='number')||
     ![1,2,3].includes(a.confidence)||typeof a.blind!=='boolean'||typeof a.exclude!=='boolean'||
     !['note','post','idea'].every(k=>typeof a[k]==='string'&&a[k].length<=1500))throw Error('無効な評価を検出しました。');
  obj[a.key]=a;
 }
 return obj;
}
function persist(){
 try{localStorage.setItem(storageKey,JSON.stringify(payload()));$('stored').textContent='端末内に保存済み'}
 catch{$('stored').textContent='一時保存中。終了前に書き出してください'}
}
$('save').onclick=()=>download('momokuri-評価-'+dataset.id+'.json',payload());
$('restore').onclick=()=>$('file').click();
$('file').onchange=async e=>{
 const f=e.target.files[0];e.target.value='';if(!f)return;
 try{
  if(f.size>2000000)throw Error('ファイルが大きすぎます。');
  const data=parse(JSON.parse(await f.text()));
  const keys=Object.keys(data).filter(k=>!answers[k]);
  for(const k of keys)answers[k]=data[k];
  persist();render();announce(keys.length+' 件を追加しました。既存の回答は維持しました。');
 }catch(e){announce('読み込めません。'+e.message)}
};
try{const s=localStorage.getItem(storageKey);if(s)answers=parse(JSON.parse(s))}
catch{$('stored').textContent='保存領域を確認できません。評価の書き出しを推奨します'}
const eligible=a=>a.blind&&!a.exclude&&a.target!==-1;
// Same regularized choice model as examples/lab86/feedback.py. Never use outcomes.
const dot=(a,b)=>a.reduce((s,x,j)=>s+x*b[j],0);
function learn(skip){
 const data=D.filter(d=>d!==skip&&answers[d.key]&&eligible(answers[d.key]));
 const vote=Array(11).fill(0),declare=Array(12).fill(0);
 let voiced=0;
 for(let step=0;step<60;step++){
  const vg=vote.map(()=>0),dg=declare.map(()=>0);
  let vm=0,dm=0;voiced=0;
  for(const d of data){
   const a=answers[d.key],w=a.confidence;
   const mass=ids(d).map(i=>Math.exp(dot(vote,d.pref[i]))),sum=mass.reduce((s,v)=>s+v,0);
   ids(d).forEach((i,k)=>d.pref[i].forEach((v,j)=>vg[j]+=w*(Number(a.target===i)-mass[k]/sum)*v));
   vm+=w;
   if(a.mode==='declare'||a.mode==='quiet'){
    const row=[1,...d.pref[a.target]],err=Number(a.mode==='declare')-1/(1+Math.exp(-dot(declare,row)));
    row.forEach((v,j)=>dg[j]+=w*err*v);dm+=w;voiced++;
   }
  }
  for(const [vec,g,n] of [[vote,vg,vm],[declare,dg,dm]])vec.forEach((v,j)=>vec[j]+=.35*(g[j]/Math.max(1,n)-.2*v));
 }
 return {vote,declare,used:data.length,voiced};
}
function fitText(d){
 const m=learn(d);
 if(!m.used)return '他の局面の回答が集まると、ここにあなたの選びそうな案を表示します。';
 const best=ids(d).sort((a,b)=>dot(m.vote,d.pref[b])-dot(m.vote,d.pref[a]))[0];
 const talk=m.voiced?(dot(m.declare,[1,...d.pref[best]])>=0?'、宣言する':'、宣言しない'):'';
 return '他の回答 '+m.used+' 件から予想したあなたの選択　'+names[best]+talk+'。勝率予測ではありません。';
}
function log(d){
 const claims={},days={};
 for(const e of d.events){
  if(e.type==='howl')continue;
  let text='';
  if(e.type==='dawn'){
   const howls=d.events.filter(x=>x.type==='howl'&&x.night===e.day-1).length;
   text='前夜の遠吠え '+howls+'回　／　朝の不在　'+(e.missing.map(i=>names[i]).join('・')||'なし')+(e.revived!=null?' ／ 蘇生 '+names[e.revived]:'');
  }else if(e.type==='ballot'){
   text=e.round+'回目　'+e.votes.map(([a,t])=>names[a]+'→'+names[t]).join('　')+' ／ '+(e.executed==null?'再投票':names[e.executed]+' 処刑');
  }else if(e.type==='speech'){
   if(e.claim)claims[e.actor]=e.claim.retract?null:roles[e.claim.role];
  }else continue;
  const rows=days[e.day]??=[];
  rows.push(text?'<div class="event">'+text+'</div>':line(e));
 }
 const people=names.map((n,i)=>`<div class="person ${!d.alive.includes(i)?'dead':i===1?'self':''}">${face(i)}<b>${n}</b><small>${i===1?'村人・あなた':!d.alive.includes(i)?'不在':claims[i]||'―'}</small></div>`).join('');
 $('board').innerHTML=`<section><h2>公開情報</h2><div class="muted">${setup[d.variant]}</div><div class="people">${people}</div><small>他席の役職名は本人の申告です。村長は初日犠牲者です。</small></section>
 <section><h2>ここまでの議論</h2>${Object.entries(days).map(([k,rows])=>+k===d.day?rows.join(''):`<details><summary>${k}日目の議論と投票</summary>${rows.join('')}</details>`).join('')}</section>`;
}
function form(d){
 $('answer').innerHTML=`<section><div class="eyebrow">あなたの判断　／　村人 モモ</div>
 <h2>今日、誰に投票しますか？</h2><p class="muted">現時点での第一候補で構いません。結果は登録後に開きます。</p>
 <form id="rate">
 <label>投票先<select name="target" required><option value="">選択してください</option>${targets(d)}<option value="-1">まだ絞れない・保留</option></select></label>
 <label>投票までの方針<select name="mode"><option value="undecided">発言方針は未定</option><option value="declare">投票を宣言する</option><option value="quiet">宣言せずに投票する</option><option value="other">別の働きかけをする</option></select></label>
 <label>確信度<select name="confidence"><option value="1">低い</option><option value="2" selected>中程度</option><option value="3">高い</option></select></label>
 <label>争点・判断の根拠（任意）<textarea maxlength="1000" name="note" placeholder="何が分かれば方針を変えますか？"></textarea></label>
 <label>試したい発言・別の進行案（任意）<textarea maxlength="320" name="idea" placeholder="例　レオン、誰を疑ってる？"></textarea></label>
 <small>初回の選択は比較のために固定します。後から補足や学習対象外への変更ができます。</small>
 <button class="primary submit" type="submit">判断を記録して分岐を見る →</button>
 </form><button class="submit" id="skip">回答せずに結果を見る（以後は学習対象外）</button></section>`;
 const f=$('rate');
 for(const [k,v] of Object.entries(drafts[d.key]||{}))f.elements[k].value=v;
 f.oninput=()=>drafts[d.key]=Object.fromEntries(new FormData(f));
 function submit(blind){
  const a=Object.fromEntries(new FormData(f));
  answers[d.key]={...a,key:d.key,target:blind?Number(a.target):-1,confidence:Number(a.confidence),blind,exclude:!blind,post:'',trials:[]};
  persist();render();$('answer').scrollIntoView({block:'start'});
 }
 f.onsubmit=e=>{e.preventDefault();submit(true)};
 $('skip').onclick=()=>submit(false);
}
function stats(d){
 const a=answers[d.key];
 const order=ids(d).sort((i,j)=>Math.max(...d.values[j])-Math.max(...d.values[i]));
 const t=order[0],declare=d.values[t][1]>d.values[t][0];
 const pick=i=>names[i];
 $('answer').innerHTML=`<section><div class="eyebrow">登録した判断</div><h2>${!a.blind?'未回答で開示':a.target===-1?'保留':names[a.target]+' ／ '+modes[a.mode]}</h2>
 <p>${esc(a.note)}</p><p>${esc(a.idea)}</p>
 ${a.blind&&a.target!==-1?`<label class="check"><input type="checkbox" id="exclude" ${a.exclude?'checked':''}>この回答を学習から除く</label>`:'<small>学習対象外です。</small>'}
 <p class="note">${fitText(d)}</p>
 <button class="primary submit" id="jump">分岐を比較する ↓</button></section>
 <section><h2>AIはどう見ていたか</h2>
 <p>${d.sample==='random'?'比較のため残りの候補から無作為に抽出。':'意見の分かれ方と候補の接戦度から抽出。'}学習した戦略3本の第一候補は ${d.votes.map(pick).join('・')}。</p>
 <p>平均評価では <b>${names[t]}に投票し、${declare?'宣言する':'宣言しない'}</b> 案が首位。2位の人物との差は ${d.margin.toFixed(3)}。</p>
 ${table(['生存者','現行の狼率','補正後','予想被票'],order.map(i=>[[names[i],pct(d.base[i]),pct(d.adjusted[i]),d.pressure[i].toFixed(1)],i===t]))}
 <small>狼率と被票は今すぐ開票する想定での公開推理。順位は簡易村で学んだ相対評価で、勝率や確定情報ではありません。</small></section>
 <section><h3>開示後の補足</h3><textarea id="post" maxlength="1200" placeholder="反論の妥当性、見落とした戦術、意図の読み違いなど">${esc(a.post)}</textarea>
 <small>自動保存。初回の選好学習とは分けて記録します。</small></section>`;
 $('post').oninput=e=>{a.post=e.target.value;persist()};
 if($('exclude'))$('exclude').onchange=e=>{a.exclude=e.target.checked;persist();progress()};
 $('jump').onclick=()=>$('after').scrollIntoView({behavior:'smooth'});
}
function readout(r){
 const e=r.lines[0];if(r.kind==='quiet')return 'モモは黙って見守る';
 if(!e||e.actor!==1)return '追加発言なし';
 const msg=e.dialogue;
 if(e.argument)return '進行案　'+prose(e.text);
 if(!msg)return '自由文（定型の意図を認識せず）　'+esc(e.text);
 return (labels[msg.kind]||esc(msg.kind))+(msg.to!=null?' ／ 宛先 '+names[msg.to]:'')+(msg.target!=null?' ／ 対象 '+names[msg.target]:'')+'　'+prose(e.text);
}
function compare(a,b,box){
 const changed=Object.keys(a.votes).filter(i=>i!=='1'&&a.votes[i]!==b.votes[i]);
 const support=r=>Object.entries(r.votes).filter(([i,t])=>i!=='1'&&t===r.target).length;
 const end=x=>x==null?'再投票':names[x]+'を処刑';
 const count=r=>r.endings.filter(x=>x==='village').length;
 const improvement=b.endings.filter((s,i)=>s==='village'&&a.endings[i]!=='village').length;
 const decline=a.endings.filter((s,i)=>s==='village'&&b.endings[i]!=='village').length;
 const column=(r,k)=>`<div class="result"><h3>${k}　${end(r.executed)}</h3><p>${readout(r)}</p>
 <p>モモ → ${names[r.target]}　発言消費 ${r.cost}秒</p><p>${names[r.target]}に入れたAI　${support(r)}人</p>
 <p class="stat">${r.side?sides[r.side]:'初票まで実行'}</p>
 <p>軽量AIの続行　村勝ち ${count(r)} / ${r.endings.length}</p>
 <details><summary>初票までのやり取り（${r.lines.length}件）</summary>${r.lines.map(line).join('')||'追加の発言なし'}</details>
 <button data-down="${k}">${r.record?'終局リプレイ':'初票後の記録'} ↓</button></div>`;
 box.innerHTML=`<div class="columns">${column(a,'左')}${column(b,'右')}</div>
 <h3 class="test">初票が変わったAI　${changed.length}人</h3>
 ${table(['投票者','左の投票先','右の投票先'],Object.keys(a.votes).map(i=>[[names[i],names[a.votes[i]],names[b.votes[i]]],a.votes[i]!==b.votes[i]]))}
 <p class="test">${a.target===b.target?'モモの実票は同じです。':'モモの実票も異なります。発言だけの差は判断できません。'}${a.cost!==b.cost?'発言時間の消費量も異なります。':''}</p>
 <small>軽量AIで左から右に変えると、村勝ちに変化 ${improvement}回 ／ 村勝ちから変化 ${decline}回。同じ配牌で初票以降の行動だけを変えた対応試行です。初票で終局した場合は全回同じです。未知の内訳を含めた勝率ではありません。</small>`;
 box.querySelectorAll('[data-down]').forEach(el=>el.onclick=()=>{
  const r=el.dataset.down==='左'?a:b;
  download('phase86-'+pad(pos+1)+'-'+el.dataset.down+'.json',{record:r.record||r.resume});
 });
}
function branches(d){
 const a=answers[d.key],R=d.results;
 const options=opts(R.map(r=>({quiet:'沈黙',declare:'投票宣言',neutral:'中立発言',argue:'進行案を発言'})[r.kind]+' → '+names[r.target]+'に実票'));
 $('after').innerHTML=`<section><div class="eyebrow">同一局面からの分岐</div><h2>発言と投票を比べる</h2>
 <p>どの分岐でも同じ時点から再開します。左と右を選び、AIの返答と初票を見比べてください。中立発言と投票宣言はどちらも15秒を消費します。</p>
 <div class="columns"><label>左の進行<select id="left">${options}</select></label><label>右の進行<select id="right">${options}</select></label></div>
 <p class="muted">各進行を通常AIで1回終局まで再生。候補別の先読みは各${d.record.setup.samples}試行（通常版の初期設定は4試行）。モモは介入後の発言を控え、次回以降は現行AIが票を決めます。進行案と実際の票が異なる場合があります。加えて、初票の後を軽量AIで48回試します。</p>
 <div id="pair"></div>
 <label>この比較でのAIの反応は妥当ですか？（任意）<select id="reaction"></select></label>
 <small>左右の組み合わせごとに記録します。開示後の所感は初回の判断と分けて扱います。</small><button class="submit" id="resume">この局面から自分でプレイする記録 ↓</button>
 <small>JSONは同梱ゲームの「対局記録」から開けます。</small></section>
 <section id="custom"><div class="eyebrow">追加実験　／　端末内で計算</div><h2>自分の発言で試す</h2>
 <p>モモの票を固定し、黙った場合と今回の発言を比べます。通常AIで初票まで進め、以降は軽量AIで48回続行します。沈黙の事前計算がある場合は左にその終局結果も表示します。</p>
 <div class="columns"><label>実際に入れる票<select id="actual">${targets(d)}</select></label>
 <label>介入内容<select id="speech"><option value="custom">自分の発言</option><option value="declare">指定先への投票を宣言</option>${d.options.map((t,i)=>`<option value="${i}">進行案 ${i+1}　${prose(t)}</option>`).join('')}</select></label></div>
 <textarea maxlength="320" id="message" placeholder="例　レオン、誰を疑ってる？">${esc(a.idea)}</textarea><p id="sample"></p>
 <small>文章は短い一文で入力してください。自由文として記録された場合、主張の中身は定型の意思決定に渡りません。計算に数分かかることがあります。</small>
 <div class="row test"><button class="primary" id="run">二つの進行を実行</button><button hidden id="cancel">中止</button><span role="status" id="status"></span></div>
 <div id="live"></div><div id="history"></div></section>
 <button class="primary submit" id="more">次の未評価局面へ →</button>`;
 const reactions={'':'未評価',reasonable:'納得できる',follow:'根拠のわりに追随しすぎる',ignore:'重要な根拠を無視している',misread:'意図を取り違えている',other:'その他・補足あり'};
 $('reaction').innerHTML=opts(reactions);
 const pairKey=()=>[$('left').value,$('right').value].sort().join('-');
 $('reaction').onchange=()=>{
  a.reactions??={};
  a.reactions[pairKey()]=$('reaction').value;
  persist();
 };
 const refresh=()=>{
  compare(R[$('left').value],R[$('right').value],$('pair'));
  $('reaction').value=a.reactions?.[pairKey()]||'';
 };
 $('left').value='5';$('right').value='1';$('left').onchange=$('right').onchange=refresh;refresh();
 $('resume').onclick=()=>download('phase86-'+pad(pos+1)+'-開始.json',{record:d.record});
 $('actual').value=String(a.target===-1?d.compare[0]:a.target);
 $('speech').onchange=()=>{
  const k=$('speech').value;
  $('message').hidden=k!=='custom';
  $('sample').innerHTML=k==='declare'?'実票と同じ相手への投票を宣言します。':k==='custom'?'':prose(d.options[k]);
 };
 $('run').onclick=()=>experiment(d);
 $('cancel').onclick=()=>{stop();$('status').textContent='中止しました';$('run').disabled=false;$('cancel').hidden=true};
 $('more').onclick=()=>{const i=D.findIndex(d=>!answers[d.key]);if(i!==-1)go(i);else $('save').click()};
 if(D.every(d=>answers[d.key]))$('more').textContent='評価を書き出す ↓';
 historyList(a);
}
function historyList(a){
 $('history').innerHTML=(a.trials||[]).length?'<details><summary>試した発言の記録</summary>'+a.trials.map(t=>'<p>'+esc(t.text)+' ／ '+esc(t.meaning)+' ／ AIの票の変化 '+esc(t.changes)+'人</p>').join('')+'</details>':'';
}
function stop(){if(work){work.terminate();work=null}}
function experiment(d){
 const target=Number($('actual').value),value=$('speech').value,text=$('message').value.trim();
 const input=names.reduce((s,n,i)=>s.replaceAll(n,'席'+i),text);
 const cmd=value==='custom'?{kind:'custom',text:input}:value==='declare'?{kind:'declare'}:{kind:'argue',index:Number(value)};
 if(value==='custom'&&!text){$('status').textContent='発言を入力してください';return}
 const quiet=d.results.find(r=>r.kind==='quiet'&&r.target===target);
 const commands=quiet?[cmd]:[{kind:'quiet'},cmd];
 const a=answers[d.key];
 stop();$('run').disabled=true;$('cancel').hidden=false;$('status').textContent='対戦エンジンを準備中…';$('live').replaceChildren();
 const finish=msg=>{stop();$('run').disabled=false;$('cancel').hidden=true;$('status').textContent=msg};
 try{
 const url=URL.createObjectURL(new Blob([source],{type:'text/javascript'}));
 const engine=work=new Worker(url);URL.revokeObjectURL(url);
 engine.onmessage=({data})=>{
  if(engine!==work)return;
  if(data.error){finish(data.error.slice(-250));return}
  if(data.ready){$('status').textContent='局面を再現中…';engine.postMessage({record:d.record,target,commands});return}
  if(data.progress){$('status').textContent='再現・比較中　'+data.progress.done+' / '+data.progress.total;return}
  const left=quiet||data.results[0],right=data.results.at(-1);
  compare(left,right,$('live'));
  const e=right.lines[0],meaning=e.argument?'進行案':e.dialogue?(labels[e.dialogue.kind]||e.dialogue.kind):'自由文';
  const changes=Object.keys(left.votes).filter(i=>left.votes[i]!==right.votes[i]).length;
  a.trials=[...(a.trials||[]),{target,text:e.text,meaning,changes,cmd,base:left.votes,actual:right.votes}].slice(-10);
  historyList(a);persist();finish('比較が完了しました');
 };
 engine.onerror=()=>finish('エンジンを起動できません。別のブラウザで試してください。');
 engine.postMessage({bundle:runtime});
 }catch(e){finish(e.message)}
}
function progress(){
 const count=Object.keys(answers).length;
 $('progress').textContent='開示 '+count+' / '+D.length+'　学習対象 '+Object.values(answers).filter(eligible).length+' 件';
 $('steps').innerHTML=D.map((d,i)=>`<button aria-label="局面 ${i+1}" data-n="${i}" class="${i===pos?'current':answers[d.key]?'done':''}">${pad(i+1)}</button>`).join('');
 $('steps').querySelectorAll('button').forEach(b=>b.onclick=()=>go(Number(b.dataset.n)));
}
function render(){
 stop();announce('');progress();
 const d=current();
 $('prev').disabled=!pos;$('next').disabled=pos===D.length-1;
 $('title').textContent='特殊'+d.variant+'　'+d.day+'日目の昼　'+d.alive.length+'人生存';
 $('case').textContent='局面 '+pad(pos+1)+'　／　議論の残り '+Math.floor(d.minutes/60)+'分'+d.minutes%60+'秒';
 log(d);$('after').replaceChildren();
 if(answers[d.key]){stats(d);branches(d)}else form(d);
}
function go(i){
 if(work&&!confirm('計算を中止して移動しますか？'))return;
 pos=i;render();window.scrollTo(0,0);
}
$('prev').onclick=()=>go(pos-1);$('next').onclick=()=>go(pos+1);
pos=Math.max(0,D.findIndex(d=>!answers[d.key]));render();
