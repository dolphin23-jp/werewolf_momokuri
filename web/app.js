'use strict';
const $ = id => document.getElementById(id);
const bundle=JSON.parse($('engine-data').textContent);
const source=URL.createObjectURL(new Blob([$('worker-code').textContent],{type:'text/javascript'}));
const worker=new Worker(source);
URL.revokeObjectURL(source);
worker.postMessage({bundle});

const names = ['村長','モモ','レオン','リリィ','シオン','ガルド','ノエル','ルカ','ツバキ','フィン'];
const people = ['村の創始者の家系。初日の襲撃先。','花屋の看板娘。季節の草花に詳しい。','旅の剣士。村外れの道を見張っている。','焼き菓子が自慢のパン職人。','古い記録を守る図書館司書。','祭りの準備に忙しい鍛冶屋。','星の動きを追う旅の占星家。','森と村を行き来する薬草採り。','遠い国から来た人形師。','噂を集めて歌にする吟遊詩人。'];
const habits = ['調停　複数の人が推す候補を優先','共感　対立する二人の意見を聞く','追及　自分を疑う相手に理由を問う','慎重　意見を出していない人の判断を保留','検証　再投票での票替えを点検','決断　支持の集まる候補に票を寄せる','洞察　不自然な連携を重視','独立　多数派への便乗を避ける','観察　昨日の票と今日の提案を比較','揺さぶり　疑われていない提案者にも注目'];
const ids = names.map((_,i)=>i);
const icons = {
 save:'M12 3V16M6 10L12 16L18 10M3 15V21H21V15',
 history:'M3 12A9 9 0 1 1 6 19M3 5V12H10M12 7V12L16 15',
 player:'M16 8a4 4 0 1 0-8 0a4 4 0 1 0 8 0M4 21v-2c0-8 16-8 16 0v2',
 eye:'M2 12Q12 -3 22 12Q12 27 2 12M15 12a3 3 0 1 0-6 0a3 3 0 1 0 6 0',
 book:'M12 6Q7 3 2 5V19Q7 17 12 20Q17 17 22 19V5Q17 3 12 6V20',
 full:'M8 3H3V8M16 3H21V8M3 16V21H8M21 16V21H16',
 next:'M4 12H20M14 6L20 12 14 18',
 close:'M6 6L18 18M6 18L18 6',
 sun:'M17 12a5 5 0 1 0-10 0a5 5 0 1 0 10 0M12 1V4M12 20V23M1 12H4M20 12H23M4 4l2 2M18 18l2 2M4 20l2-2M18 6l2-2',
 moon:'M20 16A9 9 0 0 1 8 4A9 9 0 1 0 20 16Z',
 play:'M6 4L19 12 6 20Z',pause:'M8 5V19M16 5V19',step:'M4 5L15 12 4 19ZM19 5V19',
 send:'M2 4 22 12 2 20 5 12ZM5 12H15',
 village:'M2 11 12 3 22 11M5 9V21H19V9M10 21V14H14V21',
 wolf:'M3 3 9 6H15L21 3 19 11 21 15 16 16 12 21 8 16 3 15 5 11ZM8 11L10 12M16 11L14 12M11 16H13',
 magic:'M15 3 16 7 20 9 16 10 14 14 13 10 9 8 13 7ZM4 20 11 13M5 4V8M3 6H7M18 16V20M16 18H20',
 shield:'M12 2 20 5V12Q19 18 12 22Q5 18 4 12V5ZM12 6V17',
 mask:'M2 5 10 8H14L22 5 20 15 16 17 12 14 8 17 4 15ZM7 11l2 1M17 11l-2 1',
 fox:'M2 3 9 7H15L22 3 19 13 12 21 5 13ZM5 13 12 17 19 13M8 11l1 1M16 11l-1 1',
 bat:'M2 4Q7 5 9 10L10 7 12 9 14 7 15 10Q17 5 22 4L21 15Q15 12 12 20Q9 12 3 15Z',
 crown:'M3 6 8 11 12 4 16 11 21 6 19 18H5ZM6 21H18',
 orb:'M20 10a8 8 0 1 1-16 0a8 8 0 1 1 16 0M6 21H18M8 9 10 6',
 link:'M10 14Q7 11 11 7L14 4Q20 0 22 7L18 12M14 10Q17 13 13 17L10 20Q4 24 2 17L6 12',
 people:'M14 8a4 4 0 1 0-8 0a4 4 0 1 0 8 0M3 21V19Q4 13 10 14Q16 13 17 19V21M17 4Q23 8 17 12M19 15Q22 16 22 20',
 sliders:'M3 6H7M12 6H21M3 17H13M18 17H21M7 3H12V9H7ZM13 14H18V20H13Z'
};
const roles={
 villager:['村人','village','#38765a','発言と票から狼を探して処刑する。村の勝利には、妖狐も先に退場させる必要がある。'],
 wolf:['人狼','wolf','#ac313b','仲間と相談し、毎晩一人を襲撃。生きた狼が人間以上の人数になれば勝利。妖狐の生存に注意。'],
 seer:['占い師','orb','#80559f','毎晩一人を占う。狼なら黒、それ以外は白。妖狐を占うと呪殺できる。'],
 medium:['霊能者','eye','#475ab0','処刑された人が狼だったかを夜が明けると知る。村側。'],
 hunter:['狩人','shield','#386d98','2日目の夜から自分以外の一人を護衛し、襲撃を防げる。呪殺は防げない。村側。'],
 madman:['狂人','mask','#95528a','人狼側だが、占い結果は白。人狼が誰かは分からない。'],
 fox:['妖狐','fox','#ad5a15','襲撃を受けても生き残る。占われると死亡。村か狼が勝利条件を満たしたときに生存していれば勝利。'],
 bat:['蝙蝠','bat','#655497','陣営を問わず、引き分けを除く決着時に生存していれば個人勝利。'],
 noble:['貴族','crown','#ae7116','襲撃されたとき、生存する奴隷が代わりに犠牲になる。村側。'],
 slave:['奴隷','link','#73604f','貴族が誰かを知る。村が勝ち、かつ貴族が死亡していれば個人勝利。'],
 magician:['魔術師','magic','#276c95','3日目の夜から死亡者を選んで蘇生を試みる。成功率は通常30%、初日犠牲者60%。村側。'],
 spy:['スパイ','mask','#852749','人狼を知る。2日目の夜以降に任務を終えて離脱し、狼側の勝利を目指す。']
};
const extra={A:['seer','hunter','madman','fox','bat'],B:['villager','medium','madman','noble','slave'],C:['medium','hunter','magician','fox','madman'],F:['medium','hunter','hunter','fox','spy']};
const deck=variant=>['villager','villager','wolf','wolf','seer',...extra[variant]];
const roleTypes=v=>[...new Set([...deck(v),...(v==='F'?['madman']:[])])];
const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const icon=id=>`<svg aria-hidden="true" viewBox="0 0 24 24" class="icon" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[id]}"/></svg>`;
const btn=(act,label,cls='',attrs='')=>`<button type="button" class="${cls}" data-act="${act}" ${attrs}>${label}</button>`;
const fullName=i=>`${i} ${names[i]}`;
const avatars=i=>`<span class="face" style="--fx:${(i%5)*25}%;--fy:${Math.floor(i/5)*100}%"></span>`;
const roleIcon=r=>`<span class="role-icon" style="--role:${roles[r][2]}">${icon(roles[r][1])}</span>`;
const opt=(v,label,selected=false)=>`<option value="${v}" ${selected?'selected':''}>${esc(label)}</option>`;
const seatOpts=(list,value)=>list.map(i=>opt(i,fullName(i),value===i)).join('');
const crest='<svg class="crest" viewBox="0 0 180 120"><use href="#crest"/></svg>';
const resultLabel={village:'村の勝利',wolves:'人狼の勝利',fox:'妖狐の勝利',draw:'引き分け'};
const actions={divine:'占い',vote:'投票',guard:'護衛',revive:'蘇生',attack:'襲撃',depart:'任務完了'};
const phases={day:'昼の議論',voting:'投票',night:'夜の行動',ended:'終局'};
const faction=r=>['wolf','spy','madman'].includes(r)?'人狼陣営':r==='fox'?'妖狐陣営':r==='bat'?'単独勝利':'村人陣営';
const alive=i=>!game||game.alive.includes(i);
const label=s=>esc(s).replace(/席([0-9])(?![0-9])/g,(_,n)=>names[Number(n)]);
const percent=x=>Math.round(x*100)+'%';
const lobby={variant:'A',human:1,requested:''};
let game=null,ready=false,pending=null,tab='log',draft='',timer=null,auto=false,speed=1;
let alertTimer,reviewSeat=1;


// Adapted from Are-you-werewolf's council/seating.ts. Walk by arc length so
// that the two ends of a very wide oval still fit portraits. The player sits south.
function seatLayout(){
 const board=$('board'),w=board.clientWidth,h=board.clientHeight;
 const size=Math.max(44,Math.min(142,h*.207,w*.17,(w+h)*.09));
 const rx=Math.max(1,(w-size-26)/2),ry=Math.max(1,(h-size*1.34-14)/2);
 for(const [key,value] of Object.entries({size,rx,ry}))board.style.setProperty('--'+key,value+'px');
 const point=t=>[-rx*Math.sin(t),ry*Math.cos(t)];
 const path=[0];let prev=point(0);
 for(let i=1;i<=360;i++){
  const xy=point(i*Math.PI/180);
  path.push(path[i-1]+Math.hypot(xy[0]-prev[0],xy[1]-prev[1]));
  prev=xy;
 }
 let j=1;
 const south=game?.human??lobby.human??1;
 const order=[south,...ids.filter(i=>i!==0&&i!==south)];order.splice(5,0,0);
 order.forEach((id,i)=>{
   const d=path[360]*i/10;
   while(path[j]<d)j++;
   const [x,y]=point((j-1+(d-path[j-1])/(path[j]-path[j-1]))*Math.PI/180);
   const seat=$('seat'+id);
   if(seat){seat.style.left=(x+w/2)+'px';seat.style.top=(y+h/2)+'px'}
 });
}
new ResizeObserver(seatLayout).observe($('board'));
window.addEventListener('resize',()=>{
 if(game?.replay&&tab==='log')$('scroll').scrollTop=$('scroll').scrollHeight;
});
function roster(v){
 const list=deck(v);
 return `<div class="roster">${[...new Set(list)].map(r=>btn('role:'+r,
    roleIcon(r)+(v==='F'&&r==='spy'?'スパイ / 狂人':roles[r][0])+`<span class="count">× ${list.filter(x=>x===r).length}</span>`,'role-row')).join('')}</div>`;
}
function showLobby(){
 const {variant:v,human,requested}=lobby;
 $('panel').className='paper lobby';
 $('panel').innerHTML=`<div class="between"><h2>村の設定</h2><span class="muted flex">${icon('people')}10人村</span></div>
 <div class="segment">${btn('join',icon('player')+'参加する','','aria-pressed="'+(human!==null)+'"')+btn('watch',icon('eye')+'観戦する','','aria-pressed="'+(human===null)+'"')}</div>
 <div><div class="between field-label"><span class="field">配役ルール</span>${btn('guide','役職一覧','link')}</div>
 <div class="variants">${Object.keys(extra).map(r=>btn('variant:'+r,'特殊'+r,'','aria-pressed="'+(r===v)+'"')).join('')}</div>
 ${roster(v)}${v==='F'?btn('trends','戦術履歴　'+trendLog.length+'局','link'):''}</div>
 ${human!==null?`<div><label for="requested" class="field">希望役職</label>
 <select id="requested">${opt('','おまかせ（ランダム）')+roleTypes(v).map(r=>opt(r,roles[r][0],requested===r)).join('')}</select></div>`:
 '<div><h3>AI同士の対局を観戦</h3><p>全体の公開情報と各席の視点を切り替えられます。</p></div>'}
 ${btn('start',(pending?'準備中…':human!==null?'入村する':'観戦を始める')+icon('next'),'primary wide','id="start" '+(pending?'disabled':''))}`;
}
function renderTable(){
 const s=game, human=s?s.human:lobby.human;
 $('center').classList.remove('enter-stage');
 const last=s?.events.at(-1);
 const current=s?.phase==='day'&&last?.type==='speech'?last:null;
 const ended=!!s?.outcome;
 const all=s?.roles||[];
 $('seats').innerHTML=ids.map(i=>{
   const me=i===human,role=all[i];
   const co=s?.claims[i],targeted=s?.need&&s.targets.includes(i);
   const badge=role?roles[role][0]:co?roles[co][0]+'CO':!s&&me?'あなた':!s&&i===0?'初日':'';
   const css=['seat',me&&'mine',!alive(i)&&'dead',current?.actor===i&&'speaking',targeted&&'targeted'].filter(Boolean).join(' ');
   const seatLabel=esc(names[i]);
   return btn('seat:'+i,avatars(i)+`<span class="number">${i}</span><span class="seat-label">${alive(i)?'':'† ' }${seatLabel}</span>`+
     (badge?`<span class="badge">${badge}</span>`:''),css,`id="seat${i}" aria-label="席${i} ${seatLabel} ${badge}${alive(i)?'':' 退場'}"`);
 }).join('');
 $('center').innerHTML=!s?crest+'<h2>桃栗村</h2><div class="ornament">10人の円卓</div>':
 ended?crest+`<h2>${resultLabel[s.outcome.side]}</h2><div class="ornament">${s.human!=null&&s.outcome.side!=='draw'?(s.outcome.winners.includes(s.human)?'あなたの勝利':'あなたの敗北'):'終局'}</div>`:
 current?`<div class="bubble"><b>${names[current.actor]}</b><p>${label(current.text)}</p></div>`:
 `<div class="stage">${icon(s.phase==='night'?'moon':s.phase==='day'?'sun':'link')}</div><h2>${s.day}日目</h2><div class="ornament">${s.phase==='voting'?'第'+s.round+'回投票':phases[s.phase]}</div>`;
 $('under').innerHTML=!s?(human==null?icon('eye')+' 観戦モード　全席AI':icon('player')+`<b>${names[human]}</b>${btn('character','キャラ変更') } · AI 8人 ＋ 初日犠牲者`):
 `<b>特殊${s.variant}</b> · 生存 ${s.alive.length}人 · ${ended?'終局':s.day+'日目 '+phases[s.phase]}${s.phase==='day'?' · 残り '+Math.floor(s.minutes/60)+'時間'+(s.minutes%60?s.minutes%60+'分':''):''}`;
 seatLayout();
}
function render(){
 const records=game?(game.outcome||game.replay?'':btn('archive',icon('save')+(storageWarning?'手動保存':'保存'),'glass')):
  btn('archive',icon('history')+'対局記録','glass')+(slots.running?btn('load:running','続きから','glass resume'):'');
 $('nav').innerHTML=records+(game&&!game.replay?btn('leave','退村','glass'):'')+btn('help',icon('book')+'<span>遊び方</span>','glass','aria-label="遊び方"')+
   (document.fullscreenEnabled?btn('full',icon('full'),'glass square','title="全画面を切り替える" aria-label="全画面を切り替える"'):'');
 document.body.classList.toggle('playing',!!game);
 document.body.classList.toggle('light-sky',game?.phase==='day'||game?.phase==='voting');
 renderTable();
 if(game)showMatch();else showLobby();
}
function notify(text){
 const n=$('notice');n.hidden=false;n.textContent=text;
 clearTimeout(alertTimer);alertTimer=setTimeout(()=>n.hidden=true,4500);
}
function animateChange(before,after){
 if(!before||speed===8&&auto||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
 if(after.replay&&before.replay&&after.replay.index!==before.replay.index+1)return;
 if(after.phase!==before.phase||after.round!==before.round){
  $('center').classList.add('enter-stage');
  for(const i of ids){
   if(before.alive.includes(i)!==after.alive.includes(i))$('seat'+i).classList.add(alive(i)?'new-life':'departed');
  }
 }else if(before.events.length<after.events.length){
  $('center').querySelector('.bubble')?.classList.add('arrive');
  $('scroll').querySelector('.comment:last-child')?.classList.add('arrive');
 }
}
function modal(title,content){
 stopAuto();
 const dialog=$('modal');
 dialog.innerHTML=`<div class="between"><h2 id="modal-title">${esc(title)}</h2>${btn('close',icon('close'),'square','aria-label="閉じる"')}</div>`+content;
 dialog.showModal();dialog.scrollTop=0;
}
function guide(focus=null){
 const all=roleTypes(game?.variant||lobby.variant);
 const list=focus?[focus]:all;
 modal(focus?roles[focus][0]:'役職一覧　特殊'+(game?.variant||lobby.variant),list.map(r=>`<div class="role-info"><h3 class="flex">${roleIcon(r)} ${roles[r][0]}　<small>${faction(r)}</small></h3><p>${roles[r][3]}</p></div>`).join('')+
  ((game?.variant||lobby.variant)==='F'?'<p>特殊Fのスパイと狂人はどちらか一人が登場します。</p>':'')+(focus?btn('guide','一覧を見る','light wide'):''));
}
function help(){
 modal('遊び方',`<p>昼は議論して一人に投票し、夜は各役職の能力を使います。あなたの勝利条件は役職ごとに異なります。</p>
 ${btn('guide',icon('book')+'役職と勝利条件','dark wide')}
 <h3>夜と初日犠牲者</h3><p>初日の襲撃先は村長です。村長は人狼以外のどの役職にもなり、生存・蘇生時はAIとして行動します。狼同士は夜だけ相談できます。</p>
 <h3>議論と投票</h3><p>「次へ」でAIが発言します。自動進行はいつでも停止できます。昼は仮想12時間。発言で時間が進み、同票なら再投票し、初回を含む4回目も同票なら引き分けます。</p>
 <h3>進行の議論</h3><p>朝の申告や提案から争点が生まれると、「質問・依頼」に「進行を議論する」が現れます。理由を選んで提案し、「次へ」で他の席の反応を聞きましょう。投票宣言は別に伝えます。</p>
 <h3>話しかける</h3><p>「質問・依頼」から選ぶか、「レオン、リリィをどう思う？」「席4、席5を占って」「なぜ？」などと送ります。疑いや支持、対案などを文型に沿って読み取ります。認識できない文章もログに残ります。役職や判定の宣言は「CO」から行います。</p>
 <h3>投票をたどる</h3><p>3日目から「レオン、昨日の投票理由は？」と聞けます。直前の提案には「根拠は？」「私もその人に入れる」と返せます。AIの判断傾向は入村前に顔を押して確認できます。</p>
 <h3>円卓と観戦</h3><p>入村前に肖像を押すと参加キャラを変更できます。対局中は発言者やCO、退場者が分かります。観戦時と終局後は各席の視点を選べます。発言の返信番号から元の発言を確認できます。</p>
 <h3>保存とリプレイ</h3><p>操作のたびにこの端末に自動保存します。保存が制限される環境では「手動保存」でJSONを保存してください。「対局記録」から再開できます。終局後の「リプレイ」では議論を巻き戻し、当時の視点と実際の配役を見比べられます。</p>
 <details><summary>動作環境とライセンス</summary><p>対局はこの端末で実行されます。通信とAPIキーは不要です。</p><pre>${esc($('licenses').textContent)}</pre></details>`);
}


function describePrivate(e){
 if(e.type==='whisper')return '密話　'+names[e.actor]+'「'+label(e.text)+'」';
 return (actions[e.ability]||'霊能')+'　'+names[e.target]+(e.is_wolf==null?'':e.is_wolf?' ● 人狼':' ○ 人狼以外');
}
function speech(e,number){
 const tags=e.argument?(e.argument.kind==='question'?'争点':e.argument.kind==='challenge'?'異議':e.argument.kind==='defend'?'再反論':e.argument.kind==='concede'?'案の撤回':'進行案'):e.claim?'CO':e.reason?'指摘':e.rebuttal?'反論':e.cites?'推理':e.dialogue?({ask:'質問',why:'質問',ballot:'投票確認',opinion:'見解',suspect:'疑い',support:'支持',follow:'同調',counter:'対案',agree:'賛成',refuse:'保留',dissent:'反対',answer:'回答',fox:'狐告発',pp:'PP',withdraw:'撤回',nominate:'提案'}[e.dialogue.kind]||'依頼'):e.nomination!=null?'提案':e.trust!=null?'支持':'';
 const reply=e.argument?.reply_to||e.dialogue?.reply_to||e.rebuttal?.reply_to;
 const ref=reply?[e.day,reply]:e.cites;
 return `<article class="comment ${e.actor===game.human?'self':''}">
  ${btn('info:'+e.actor,avatars(e.actor),'tiny-face','aria-label="'+names[e.actor]+'"')}
  <div><b>${names[e.actor]}</b> ${number?'<small class="ordinal">#'+number+'</small>':''} ${tags?'<small class="tag">'+tags+'</small>':''}
  ${ref?btn('reference:'+ref[0]+'-'+ref[1],'↩ '+(ref[0]===e.day?'':ref[0]+'日目 ')+'#'+ref[1],'reference'):''}
  <div>${label(e.text)}</div></div></article>`;
}
function ballot(e){
 return `<div class="history"><b>${e.day}日目　第${e.round}回投票</b><p>${e.executed!=null?names[e.executed]+' を処刑':'同票'}</p>
 ${e.votes.map(([a,b])=>`<div class="between"><span>${fullName(a)}</span> → <span>${fullName(b)}</span></div>`).join('')}</div>`;
}
function eventLog(e,number){
 if(e.type==='speech')return speech(e,number);
 const text=e.type==='dawn'?`${e.day}日目 朝　${e.missing.length?e.missing.map(i=>names[i]).join('・')+' が行方不明':'全員が無事でした'}${e.revived==null?'':' ／ '+names[e.revived]+' が蘇生'}`:
 e.type==='howl'?e.night+'日目 夜　アオーン…':
 e.type==='ballot'?'第'+e.round+'回投票　'+(e.executed==null?'同票':names[e.executed]+' を処刑'):'議論を2時間進めました';
 return `<div class="system">${text}</div>`;
}
function welcome(s){
 if(s.replay||s.phase!=='night'||s.day!==1)return '';
 const me=s.human,role=s.roles[me];
 if(me==null)return '<div class="history"><h3>観戦モード</h3><p>AIの対局を自動で進めます。公開視点から各席の視点に切り替えると、その席の役職や能力結果を確認できます。</p></div>';
 return `<div class="welcome"><div class="large-face">${avatars(me)}</div>
   <small>${names[me]} ・ ${faction(role)}</small>
   <h2>${roleIcon(role)} ${roles[role][0]}</h2>
   <p>${roles[role][3]}</p>
   ${s.roles.map((r,i)=>r&&i!==me?'<b>'+names[i]+' は '+roles[r][0]+'</b>':'').join('')}
   <p>${s.need?'円卓から対象を選んでください。':role==='wolf'?'今夜は村長を襲います。':'今夜の行動はありません。'}</p>
   </div>`;
}
function logContent(){
 const s=game,empty=text=>`<div class="empty">${text}</div>`;
 if(tab==='votes')return s.events.filter(e=>e.type==='ballot').map(ballot).reverse().join('')||empty('開票後に全員の投票先が表示されます。');
 if(tab==='co')return s.events.filter(e=>e.claim).map(e=>`<small>${e.day}日目</small>`+speech(e)).join('')||empty('まだ誰もCOしていません。');
 if(tab==='private'){
  const who=s.pov; if(who===null)return empty('視点を選ぶと本人だけの情報が見られます。');
  const role=s.roles[who];
  return `<div class="history"><h3 class="flex">${roleIcon(role)}${names[who]}　${roles[role][0]}</h3><p>${roles[role][3]}</p>${s.roles.map((r,i)=>r&&i!==who&&!s.outcome?'<p>'+names[i]+' は '+roles[r][0]+'</p>':'').join('')}</div>`+
   s.private.map(e=>`<p class="secret">${e.night}日目 夜<br>${describePrivate(e)}</p>`).join('');
 }
 if(tab==='result')return `<div class="between"><h3>勝者と配役</h3>${btn('download','記録を保存','link')}</div>`+
  ids.map(i=>btn('info:'+i,`${avatars(i)}<b>${fullName(i)}</b><span>${roles[s.roles[i]][0]}</span>${s.outcome.winners.includes(i)?'<small class="won">勝利</small>':''}`,'result-row')).join('')+
  s.review.reports.map(n=>`<div class="history"><b>${n.night}日目の夜</b><p>襲撃先　${names[n.attack]}<br>
  ${n.deaths.map(([i,c])=>names[i]+'（'+({attack:'襲撃',substitute:'身代わり',curse:'呪殺'}[c])+'）').join('・')||'死者なし'}
  ${n.revived!=null?'<br>蘇生　'+names[n.revived]:''}${n.departed!=null?'<br>離脱　'+names[n.departed]:''}</p></div>`).join('');
 if(tab==='thoughts')return thoughts();
 const intro=`<div class="system">特殊${s.variant}　1日目の夜が始まりました</div>`;
 const secrets=night=>s.pov===null||s.outcome?'':s.private.filter(e=>e.night===night)
   .map(e=>`<p class="secret"><b>本人のみ</b>　${describePrivate(e)}</p>`).join('');
 let number=0;
 const timeline=s.events.map(e=>{
   if(e.type==='dawn')number=0;
   if(e.type==='speech')number++;
   return eventLog(e,number)+(e.type==='dawn'?secrets(e.day-1):'');
 }).join('');
 return intro+welcome(s)+timeline+(s.phase==='night'?secrets(s.day):'');
}
function openingReview(plans){
 if(!plans?.length)return '';
 return `<details class="history"><summary>初日狐の戦術探索　${plans.length}案</summary>
 <p>村側が正直に申告した場合に、騙り方を変えても残る狼の候補ペアが最も少ない案を選びました。先頭が採用案です。</p>
 <p>「・」でつないだ役職はまとめて申告します。全役職をまとめると全潜伏と同じです。</p>
 ${plans.map(p=>`<div class="history"><b>${esc(p.label)}</b><br>騙りの配分 ${p.responses}通り ／ 狼の候補 最大${p.pairs}組<br>村側と分かる人数 最低${p.cleared}人</div>`).join('')}
 </details>`;
}
function trendReview(study){
 if(!study)return '';
 const role=r=>r?roles[r][0]:'なし';
 const pair=p=>p.map(role).join('・');
 const options=study.options||[];
 const total=options.reduce((a,[,w])=>a+w,0);
 return `<details class="history"><summary>対戦から学んだ傾向　${study.local}局</summary>
 <p>対局開始時の端末の履歴に、開発時の38局を${study.reference}局分の重みで加えました。</p>
 <p>多かった狼の騙り　<b>${pair(study.common)}</b><br>
 村の初票が集まったCO　${role(study.vote)}<br>
 占われやすかったCO　${role(study.scan)}</p>
 <p>村は過去の騙りを投票と占いの参考にします。詰み筋はすべての内訳で確認します。</p>
 ${study.sample?`<p>今回の狼のCO　<b>${pair(study.sample.slice(0,2))}</b></p>`:'<p>今回は履歴の集計対象外です。</p>'}
 ${options.length?`<details><summary>AI狼2人が選ぶ騙りの割合</summary>
 <p>初票や占いが集中した役職と、負けが続いた組み合わせを選びにくくします。人間が狼のときは本人との相談を優先します。</p>
 ${options.map(([p,w])=>`<div class="between"><span>${pair(p)}</span><b>${(100*w/total).toFixed(1)}%</b></div>`).join('')}</details>`:''}
 </details>`;
}
function endgameReview(review){
 const study=review.endgame;
 if(!study)return '';
 const {village:v,pack:p}=study.policy;
 const raids=review.decisions.filter(d=>d.criterion==='counter_raid');
 return `<details class="history"><summary>詰み筋と狼の対抗策</summary>
 <p>村側が正直にCOし、投票と能力の指定を守ると仮定した初票の提案です。最大3回の投票を先読みします。</p>
 ${study.lines.map(l=>`<div class="history"><b>${l.day}日目　${names[l.target]}を処刑する案</b>
 <p>${l.depth?'投票'+l.depth+'回以内で詰み'+(l.branches?' ／ 翌朝の分岐 '+l.branches+'通り':''):'内訳の評価で選択'}</p>
 ${l.inspections?.length?`<p>占い　${l.inspections.map(([i,t])=>names[i]+'→'+names[t]).join('、')}</p>`:''}
 ${l.scan?`<p>占い　${names[l.scan[0]]}→${names[l.scan[1]]}</p>`:''}
 ${l.guards.length?`<p>護衛　${l.guards.map(([i,t])=>names[i]+'→'+names[t]).join('、')}</p>`:''}</div>`).join('')}
 ${raids.length?'<p>狼は公開された護衛案から襲撃先を比較しました。各狼の欄で根拠を確認できます。</p>':''}
 <details><summary>自己対戦で選んだ重み</summary>
 <p>村の投票　人狼 +${v.wolf} ／ 狂人・スパイ +${v.helper} ／ 狩人 −${v.hunter} ／ 占い師 −${v.seer}</p>
 ${p?`<p>狼の騙り　候補の多さ ${p.ambiguity} ／ 役職の確定を防ぐ ${p.disrupt}<br>襲撃　占い師 ${p.oracle} ／ 狩人 ${p.hunter}</p>`:''}
 <p>短縮対戦の候補を通常対戦で検証し、初期案を採用しました。対局中に重みは変化しません。</p></details></details>`;
}
function researchReview(study){
 if(!study)return '';
 const parts=study.markdown.trim().split('\n\n').slice(1);
 return `<details class="history"><summary>戦術研究レポート</summary>
 ${btn('study-file','Markdownを保存','link')}
 ${parts.map(p=>p.startsWith('## ')?'<h4>'+label(p.slice(3))+'</h4>':'<p>'+label(p)+'</p>').join('')}
 </details>`;
}
function socialReview(d){
 if(!d.social)return '';
 const axes=[['village','村陣営'],['claim','役職の申告'],['reasoning','推理の根拠'],['candor','申告の誠実さ'],
             ['consistency','宣言と初票'],['leadership','賛同の獲得'],['cooperation','対話への応答']];
 const score=(v,i)=>v==null?'—':i<2?percent(v):Math.round(100*v)+'点';
 const actor=names[d.actor],proposal=d.memory?.proposal;
 const commitment=proposal==null?'候補の表明なし':(d.social.pledged?'投票宣言':'候補への言及')+'　'+names[proposal];
 return `<details class="relations"><summary>他者理解と信用　${d.social.others.length}人</summary>
 <p>${commitment}。開票前の${actor}の見立てです。相手の本心は読めません。</p>
 <p>上の2項目は推定値。残りは50点を基準にした行動の目安で、材料がない項目は「—」です。</p>
 ${d.social.others.map(r=>{
  const other=names[r.other];
  const vote=r.likely_vote==null?'複数の候補が同率':names[r.likely_vote]+' '+percent(r.vote_share);
  const evidence=(who,notes)=>notes.length?'<p><b>'+who+'</b>　'+notes.map(label).join(' ／ ')+'</p>':'';
  return `<details><summary>${other}　投票予想　${vote}</summary>
  <p>${other}が${actor}を狼と疑う度合いは${percent(r.suspicion_of_me)}、投票する見込みは${percent(r.vote_for_me)}。</p>
  <table><thead><tr><th>項目</th><th>${actor}から<br>${other}へ</th><th>${other}から<br>${actor}へ（推定）</th></tr></thead>
  <tbody>${axes.map(([key,name],i)=>`<tr><th>${name}</th><td>${score(r.trust[key],i)}</td><td>${score(r.perceived[key],i)}</td></tr>`).join('')}</tbody></table>
  ${evidence(other+'の行動',r.trust.evidence)}${evidence(actor+'の行動',r.perceived.evidence)}
  </details>`;
 }).join('')}</details>`;
}
function commitments(book,day,review=false){
 const speech=game.events.filter(e=>e.type==='speech'&&e.day===day);
 const ballot=review&&game.events.find(e=>e.type==='ballot'&&e.day===day&&e.round===1);
 const night=review&&game.review.reports.find(r=>r.night===day);
 function line(actor,kind,target,n){
  let actual;
  if(review){
   if(kind==='vote')actual=ballot&&ballot.votes.find(([i])=>i===actor)?.[1];
   else if(night){
    if(kind==='revive')actual=game.roles[actor]==='magician'?night.revival_target:null;
    else actual=(kind==='guard'?night.guards:night.divinations).find(([i])=>i===actor)?.[1];
   }
  }
  const result=!review?'':actual==null||actual===false?' ／ 実行記録なし':
    actual===target?' ／ 一致':' ／ 実際は'+names[actual];
  return '<p>#'+n+' '+names[actor]+'　'+(kind==='vote'?'初票':actions[kind])+' → '+names[target]+result+'</p>';
 }
 const rows=book.votes.map(([i,t,n])=>line(i,'vote',t,n)).concat(book.powers.map(([i,k,t,n])=>line(i,k,t,n)));
 const changes=book.changes.map(([a,b])=>'<p>'+names[speech[a-1].actor]+'　#'+a+' '+label(speech[a-1].text)+' → #'+b+' '+label(speech[b-1].text)+'</p>');
 return (rows.join('')||'<p>有効な宣言・約束はありません。</p>')+
  (changes.length?'<details><summary>変更・撤回の履歴</summary>'+changes.join('')+'</details>':'');
}
function showCommitments(){
 const book=game.commitments;
 modal('今日の宣言と約束','<p>本人の投票宣言と、引き受けた夜の依頼を表示します。投票先の変更は再宣言で伝えられます。投票済みの票は変わりません。</p>'+
  commitments(book,game.day)+(book.votes.some(([i])=>i===game.human)?btn('reply:投票宣言を撤回します','投票宣言を撤回','light wide'):''));
}
function deliberationReview(d){
 const r=d.revision;
 if(!r)return '';
 const n=r.night_plan;
 const lines=[];
 if(n){
  const guard=d.kind==='guard';
  const first=guard?'判定役狙い':'通常護衛',second=guard?'判定役を避ける襲撃':'判定役を優先する護衛';
  lines.push('<b>昼の案から今夜の行動へ</b>');
  lines.push(names[n.executed]+'の処刑後、結果を聞きたい候補は '+n.watched.map(i=>names[i]).join('、')+'。');
  lines.push(first+'だけを想定すると '+names[n.normal]+'。'+second+'も考えると '+names[d.preferred]+'。同じ'+n.deals+'配役での本人の勝数を比較。');
  for(const b of n.rows)lines.push((b.target===d.preferred?'◎ ':'')+names[b.target]+'　'+first+' '+b.normal+'勝 ／ '+second+' '+b.denial+'勝');
 }
 const notes=new Set((r.followup||[]).map(x=>x.text));
 for(const note of notes)lines.push(label(note));
 const prob=p=>p==null?'—':(100*p).toFixed(1)+'%';
 if(r.hypotheses?.length)lines.push('<b>提案時の利害を再検討</b><br>当日の初票時点から現在までの両狼の推定。動機そのものの確率ではありません。');
 for(const x of r.hypotheses||[]){
  const parts=[x.day+'日目#'+x.number+' '+names[x.speaker]+'は'+names[x.target]+'を推し、'+names[x.other]+'を残す案。初票は'+(names[x.vote]??'不明')+'。'];
  for(const [key,seat,why] of [['rescue',x.other,'仲間を残す'],['bus',x.target,'身内切り']]){
   if(x.after[key]!=null)parts.push(names[seat]+'との両狼（'+why+'） '+prob(x.before?.[key])+' → '+prob(x.after[key]));
  }
  lines.push(parts.join('<br>'));
 }
 return lines.length?'<details class="deliberation"><summary>進行の続きと利害の再検討</summary><p>'+lines.join('</p><p>')+'</p></details>':'';
}
function horizonReview(d){
 const h=d.revision?.horizon;
 if(!h)return '';
 const count=Object.entries(h.slots).map(([n,p])=>n+'回（'+percent(p)+'）').join(' ／ ');
 const rows=[...h.rows].sort((a,b)=>Number(b.target===d.target)-Number(a.target===d.target)||a.loss+a.overnight-b.loss-b.overnight);
 return '<details class="horizon"><summary>残りの吊り数と対抗策</summary>'+
  '<p>今日を含む吊りの目安　'+count+'<br>狼を吊るのに余裕がない内訳　'+percent(h.tight)+'</p>'+
  '<p>狐を人数から除き、毎晩人間が一人減る想定。護衛・呪殺・蘇生などで変わります。以下は候補が実際に処刑された場合の村視点の損益です。</p>'+
  (h.deals?'<p>通常の襲撃だけなら '+names[h.normal]+' に投票。判定役狙いも含めると '+names[d.target]+'。同じ '+h.deals+' 配役で二通りの襲撃方針を比較しました。</p>'+
  '<p>襲撃候補　'+h.readers.map(i=>names[i]).join('、')+'。勝数はこの席が一票を投じた後の本人の勝利数です。票が割れて別の人が吊られる展開も含みます。</p>':'')+
  rows.map(b=>'<div class="history"><b>'+(b.target===d.target?'◎ ':'')+names[b.target]+'</b>'+
   '<p>処刑直後　村勝ち '+percent(b.win)+' ／ 村負け '+percent(b.loss)+'<br>夜の一死で追加の村負け '+percent(b.overnight)+
   '<br>占・霊・狩・魔を失う '+percent(b.power)+' ／ 余裕がなく人間を吊る '+percent(b.miss)+'</p>'+
   (h.deals?'<p>通常 '+b.normal+'勝 ／ 判定役狙い '+b.denial+'勝（各'+h.deals+'回）</p>':'')+'</div>').join('')+'</details>';
}
function revisionReview(d){
 const r=d.revision;
 if(!r)return '';
 const estimate=p=>p>0&&p<.001?'&lt;0.1%':p<1&&p>.999?'>99.9%':(100*p).toFixed(1)+'%';
 const changes=r.change,test=r.experiment,lines=[];
 if(r.release)lines.push(label(r.release));
 for(const [n,sources] of Object.entries(r.premises||{})){
  if(sources.length)lines.push('#'+n+' の前提　'+sources.map(b=>
   b.day+'日目#'+b.number+' '+names[b.actor]+'の'+roles[b.role][0]+
   (b.target==null?'':' → '+names[b.target]+(b.black?'●':'○'))+(b.active?'':'（失効）')).join('、'));
 }
 if(changes){
  lines.push('<b>'+changes.day+'日目の初票からの変化</b>');
  if(changes.facts.length)lines.push('新しい情報の一部　'+changes.facts.map(label).join(' ／ '));
  for(const b of changes.claims)lines.push(names[b.actor]+'の'+esc(b.role)+'申告　'+estimate(b.before)+' → '+
    (b.after==null?'失効':estimate(b.after))+'　'+esc(b.reason));
  if(changes.claims.length)lines.push('追加報告を含む申告全体が成立する内訳の重みです。本人の誠実さとは別です。');
  for(const b of changes.suspects.slice(0,3))lines.push(names[b.actor]+'の狼推定　'+estimate(b.before)+' → '+estimate(b.after));
 }
 if(test){
  lines.push('<b>占い先　'+names[test.original]+(test.selected===test.original?'を維持':' → '+names[test.selected])+'</b>');
  lines.push('先読みの勝ち・引き分け・陣営成績と呪殺の見込みを下げない範囲で、申告の検証に役立つ候補を優先。');
  for(const b of test.alternatives)lines.push(names[b.target]+'を占うと '+names[b.source]+'の申告の整合度は '+estimate(b.prior)+
    ' → ●なら '+estimate(b.black)+' ／ ○なら '+estimate(b.white)+'（情報量 '+b.bits.toFixed(3)+' bit）');
 }
 return lines.length?'<details class="revision"><summary>推理と方針の見直し</summary><p>'+lines.join('</p><p>')+'</p></details>':'';
}
function argumentReview(d){
 if(!d.judgments?.length)return '';
 const before=d.without_argument_weight;
 return '<details class="judgments"><summary>進行案をどう評価したか</summary>'+
 d.judgments.map(j=>{
  const speech=game.events.filter(e=>e.day===d.day&&e.type==='speech')[j.number-1];
  return '<div class="history"><b>#'+j.number+' '+names[j.speaker]+'　'+esc(j.status)+'</b>'+
   '<p>'+label(speech.text)+'</p><p>'+label(j.reason)+'</p>'+
   '<p class="secret">利害　'+label(j.interest)+'<br>意図の仮説　'+label(j.intent)+'</p></div>';
 }).join('')+'<p>進行案の直接加点を外すと '+names[before]+'、実際の初票は '+names[d.target]+'。議論と先読みの結果は固定して比較しています。</p></details>';
}
function neuralReview(c){
 if(!c?.days?.length)return '';
 const table=(headers,rows)=>'<table><thead><tr>'+headers.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.join('')+'</tbody></table>';
 const line=(s,r)=>`<tr class="${r.actual===1&&r.i!=null?'is-wolf':''}"><th>${s}</th><td>${percent(r.base)}</td><td>${percent(r.net)}</td><td>${percent(r.fit)}</td></tr>`;
 const day=d=>{
  const scores=d.scores.map(x=>x.toFixed(3));
  const sort=[...d.seats].sort((a,b)=>b.fit-a.fit);
  return `<details><summary>${d.day}日目　推定誤差 ${scores[0]} → ${scores[2]}</summary>
   <h4>各席が人狼である確率</h4>
   ${table(['生存者','現行','単独','補正'],sort.map(r=>line(names[r.i]+(r.actual?' 狼':''),r)))}
   <p>誤差　現行 ${scores[0]} ／ 単独 ${scores[1]} ／ 補正 ${scores[2]}</p>
   <h4>実際の初票に付けた確率</h4>
   ${table(['投票者 → 投票先','現行','単独','補正'],d.votes.map(r=>line(names[r.actor]+' → '+names[r.actual],r)))}
   <small>投票の表では実際に投じた先の確率が高いほど、その票をよく予測できました。人間の票は対象外です。</small>
  </details>`;
 };
 return `<details class="neural"><summary>深層学習で人狼と票を読む</summary>
 <p>初票を開く前に、全員に見える情報だけで予測しました。研究用の予測は対局中の判断に使っていません。</p>
 <p><b>現行</b>　実戦版の公開推理<br><b>単独</b>　高速対戦で学んだニューラルネット<br><b>補正</b>　現行とニューラルネットを通常対戦で追加学習した結果</p>
 <small>各日の数値は生存者についての人狼確率のブライアスコア。小さいほど正確です。狼の印は終局後に付けた正解です。</small>
 ${c.days.map(day).join('')}<small>Phase 81 ・ ${esc(c.model)}</small></details>`;
}
function forecastReview(c){
 if(!c?.rows?.length)return '';
 const score=(rows,key)=>(rows.reduce((s,r)=>s+r[key].brier,0)/rows.length).toFixed(3);
 const one=p=>p.top.map(i=>names[i]).join('・')+'（実際の投票先に '+percent(p.assigned)+'）';
 const daily=[...new Set(c.rows.map(r=>r.day))].map(day=>{
  const rows=c.rows.filter(r=>r.day===day);
  return `<details><summary>${day}日目　${score(rows,'before')} → ${score(rows,'after')}</summary>`+
   rows.map(r=>`<div class="history"><b>${names[r.actor]}の初票 → ${names[r.actual]}</b>
   <p>従来の予測　${one(r.before)}<br>学習後の予測　${one(r.after)}</p></div>`).join('')+'</details>';
 }).join('');
 return `<details class="forecast"><summary>学習前後の投票予測</summary>
 <p>この村の予測誤差　${score(c.rows,'before')} → ${score(c.rows,'after')}</p>
 <p>公開情報から初票の開票前に予測しました。各日の数値はAIの投票に対するブライアスコアで、小さいほど正確です。</p>
 <p>${c.active?'学習後の予測をAIの判断に使用。':'学習後の予測は比較のみ。'}同じ場面での比較なので、対局の勝率差は分かりません。</p>
 ${daily}<small>モデル　${esc(c.model)}</small></details>`;
}
function motiveReview(rows){
 if(!rows?.length)return '';
 const heading=p=>p.question?names[p.actor]+'が問い直す直前（#'+p.question+'）':'初回投票の予測';
 return '<details class="motives"><summary>投票宣言と本心の見立て</summary>'+
 '<p>公開情報から立てた仮説です。数値は宣言先への投票予測で、嘘の確率ではありません。</p>'+
 rows.map(p=>`<div class="history"><b>${p.day}日目 #${p.ref}　${names[p.speaker]} → ${names[p.target]}</b>
 <p>${heading(p)}<br>${esc(p.mode)}<br>${label(p.fact)}${label(p.rival)}</p>
 <p>宣言を通常どおり扱うと ${percent(p.literal)}<br>別の意図も考慮すると ${percent(p.forecast)}</p>
 <p>${p.reply?'その後　'+label(p.reply)+'<br>':''}実際の初票　${names[p.actual]??'開票なし'}</p></div>`).join('')+
 '<p>初票が違っても、ブラフか心変わりかは判別できません。</p></details>';
}
function persuasionReview(review,seat){
 const rows=(review.persuasion||[]).filter(p=>p.actor===seat);
 if(!rows.length)return '';
 const method={preserve:'能力役を残す',inspect:'占い先を指定する',verify:'霊能と照合する',delay:'狐勝ちを避ける',survive:'吊り余裕を比べる',pressure:'疑う根拠を示す',defend:'提案を維持する',concede:'提案を撤回する'};
 return '<details class="persuasion"><summary>誰をどう説得しようとしたか</summary>'+
 rows.map(p=>`<h3>${p.day}日目 #${p.number}　${names[p.listener]}へ</h3>
 <p>注目した発言は #${p.ref}（${esc(p.focus)}）。<br>狙い　${esc(p.aim)}<br>選んだ対応　${method[p.kind]}</p>
 ${p.cues.length?'<p>相手の考えを推測した手がかり<br>'+p.cues.map(c=>'#'+c.number+'　'+esc(c.basis)+(c.subject==null?'':'（'+names[c.subject]+'）')).join('<br>')+'</p>':''}
 <p>発言直前に予想した相手の投票先<br>${names[p.target]} ${percent(p.vote)} ／ ${names[p.other]} ${percent(p.alternative)}<br>
 実際の初票　${names[p.actual]??'記録なし'}</p>`).join('')+
 '<p>ほかの投票先は省略。発言後の初票だけでは、説得の効果は判定できません。</p></details>';
}
function thoughts(){
 const s=game,ds=s.review.decisions.filter(d=>d.actor===reviewSeat);
 const moves=s.review.plans.filter(p=>p.actor===reviewSeat&&p.tactic);
 return `<p>各席の判断時点の記録。襲撃先は各狼の提案です。候補の数値は、簡略化した先読みで本人が勝った割合です。少数の試行では大きく変動します。</p>
 ${s.review.commitments?.length?'<details><summary>宣言と実行を照合</summary>'+s.review.commitments.map(b=>'<h3>'+b.day+'日目</h3>'+commitments(b,b.day,true)).join('')+'</details>':''}
 ${neuralReview(s.review.neural)}${forecastReview(s.review.calibration)}${motiveReview(s.review.motives)}${researchReview(s.review.research)}${trendReview(s.review.adaptation)}${openingReview(s.review.search)}${endgameReview(s.review)}<select aria-label="判断を見たい席" id="review-seat">${seatOpts(ids.filter(i=>i!==s.human),reviewSeat)}</select>`+
 `<p class="secret">${habits[reviewSeat]}</p>`+persuasionReview(s.review,reviewSeat)+
 moves.map(p=>`<p class="secret">${p.day}日目　${({rally:'対抗候補への票合わせ',defend:'擁護',bus:'身内切り',feud:'偽装対立',distance:'ライン切り',decoy:'誘導',split:'対立の利用'})[p.tactic]||'提案'}　→ ${names[p.target]}</p>`).join('')+
 (ds.map(d=>{
  const q=d.perspective;
  return `<div class="history"><b>${d.day}日目 ${d.round&&d.kind==='vote'?'第'+d.round+'回':''}${d.kind==='attack'?'襲撃案':actions[d.kind]}　→ ${names[d.target]??'見送り'}</b>
  ${q?`<p>予想被票 ${q.pressure.toFixed(1)}票${q.trust==null?'':' ／ 申告の信用 '+percent(q.trust)}</p>`:''}
  ${d.memory?`<p>${d.memory.proposal==null?'候補の宣言なし':'議論で挙げた候補　'+names[d.memory.proposal]}<br>判断　${label(d.memory.private_reason)}</p>
  <p class="secret">${d.memory.cover?'本音を隠す説明案':'村での説明案'}　${label(d.memory.account)}</p>`:''}
  ${deliberationReview(d)}${horizonReview(d)}${revisionReview(d)}${argumentReview(d)}${socialReview(d)}
  ${d.adjustments.filter(a=>a.code!=="horizon"||a.target===d.target).map(a=>`<p>${label(a.reason)}</p>`).join('')}
  <details><summary>候補別の先読み結果（各${d.samples}試行）</summary>
  ${d.ranking.map(o=>`<div class="between"><span>${o.target===d.target?'◎ ':''}${names[o.target]??'見送り'}</span>${Math.round(o.win*d.samples)}勝 / ${d.samples}回（${percent(o.win)}）</div>`).join('')}</details>
  ${q?.observers?.length?`<details><summary>自分への投票を予想</summary>${q.observers.map(o=>`<div class="between"><span>${names[o.seat]}</span>${percent(o.vote)}</div>`).join('')}</details>`:''}
  </div>`;
 }).join('')||'<p>この席にAIの判断記録はありません。</p>');
}
function mayPlay(){return game.human!==null&&alive(game.human)&&!game.outcome}
function mayStep(){
 const s=game;
 if(s.replay)return s.replay.index<s.replay.last;
 return !s.outcome&&!s.need&&!(s.phase==='day'&&mayPlay()&&s.discussion_done);
}
function blockAuto(){
 return !game||!mayStep()||(mayPlay()&&game.phase==='night')||$('modal').open;
}
function controls(){
 const s=game,me=mayPlay();
 if(s.replay)return replayControls(s);
 if(s.outcome)return '<div class="line">'+btn('replay',icon('history')+'リプレイ','dark')+btn('again','もう一度遊ぶ','primary')+'</div>';
 let tools='';
 if(s.phase==='day'&&me){
   tools=`<div class="line tools">${btn('claim','CO','light')+btn('ask','質問・依頼'+(s.unanswered.length?' '+s.unanswered.length:''),s.unanswered.length?'primary':'light')+btn('challenge','指摘・反論','light',(!s.challenges.length&&!s.replies.length)?'disabled':'')+
   btn('vote',s.own_vote==null?'投票':'投票済','light',s.own_vote==null?'':'disabled')}</div>
   ${s.clarify==null?'':'<div class="line">'+btn('confirm-call:'+s.clarify,names[s.clarify]+'に投票すると再宣言','light')+btn('drop-call','宣言を撤回','light')+'</div>'}
   <form id="say" class="flex"><input id="text" autocomplete="off" spellcheck="false" placeholder="発言する（例　席3、誰を疑う？）" aria-label="発言" maxlength="240" value="${esc(draft)}"><button class="dark" aria-label="送信">${icon('send')}</button></form>
   <small id="interpret" role="status" hidden></small>`;
 }
 if(s.phase==='night'&&me&&s.roles[s.human]==='wolf')tools+=btn('whisper','仲間と相談する','light wide');
 if(s.need)return tools+btn('action',s.need==='depart'?'任務の判断をする':actions[s.need]+'先を選ぶ','primary wide');
 if(me&&s.phase==='night')return tools+btn('step','夜を進める '+icon('next'),'primary wide');
 if(me&&s.discussion_done)return tools+btn('end_day','議論を終えて投票へ','primary wide');
 const step=btn('step',icon('step')+'次へ','dark','title="1発言進める"');
 const pace=btn('speed',speed+'×','light','aria-label="再生速度を変更"');
 return tools+`<div class="line playbar">${btn('auto',icon(auto?'pause':'play')+(auto?'停止':'自動'),'light')}${pace}${step}${me&&s.phase==='day'?btn('end_day','投票へ','primary'):''}</div>`;
}


function showMatch(){
 const s=game, end=!!s.outcome&&!s.replay, who=s.pov;
 const wasTyping=document.activeElement?.id==='text', cursor=$('text')?.selectionStart;
 const prev=$('scroll');
 const scroll=prev?.dataset.tab===tab?prev:null;
 const bottom=!scroll||scroll.scrollHeight-scroll.clientHeight-scroll.scrollTop<40;
 const offset=scroll?.scrollTop||0;
 const options=end?{result:'結果',log:'議論',votes:'投票',private:'個人',thoughts:'思考'}:{log:'議論',co:'CO',votes:'投票',private:'個人'};
 $('panel').className='paper match';
 $('panel').innerHTML=`<div class="between head-row"><h2>${s.replay?'リプレイ':end?'対局結果':s.day+'日目　'+phases[s.phase]}</h2>
   ${s.human==null||end?`<select id="pov" aria-label="観戦視点">${opt('','公開視点',who===null)+seatOpts(ids,who)}</select>`:
   btn('role:'+s.roles[s.human],roleIcon(s.roles[s.human])+roles[s.roles[s.human]][0],'role-row')}</div>
   <div class="tabs">${Object.entries(options).map(([k,v])=>btn('tab:'+k,v,'','aria-pressed="'+(k===tab)+'"')).join('')}</div>
   <div id="scroll" data-tab="${tab}" tabindex="0">${logContent()}</div>
   <div class="controller">${controls()}</div><div id="progress" role="status" hidden>AIが考えています…</div>`;
 const el=$('scroll');
 el.scrollTop=bottom&&['log','co','private'].includes(tab)?el.scrollHeight:offset;
 if(wasTyping&&$('text')){ $('text').focus({preventScroll:true});$('text').setSelectionRange(cursor,cursor); }
 loading();
}
function loading(){
 if($('progress'))$('progress').hidden=!pending;
 document.querySelectorAll('.controller button:not([data-act="auto"]),#pov,#start,#chapter,#seek').forEach(b=>{
  if(pending&&!b.disabled){b.disabled=true;b.dataset.waiting=1}
  else if(!pending&&b.dataset.waiting){b.disabled=false;delete b.dataset.waiting}
 });
}
function stopAuto(){auto=false;clearTimeout(timer);if(game&&$('panel').classList.contains('match'))showMatch()}
function schedule(){
 clearTimeout(timer);
 if(!auto||pending)return;
 if(blockAuto()){stopAuto();return}
 timer=setTimeout(()=>game.replay?seek(game.replay.index+1):send({type:'step'}),speed===8?30:1800/speed);
}
let previewTimer, previewSerial=0;
function seatText(value){
 names.forEach((n,i)=>{value=value.replaceAll(n,'席'+i)});
 return value.trim();
}
function previewSpeech(){
 clearTimeout(previewTimer);
 const serial=++previewSerial, hint=$('interpret'), text=seatText(draft);
 if(!hint)return;
 hint.hidden=true;
 if(!text||pending||!['momokuri-21.1','momokuri-29.1','momokuri-30.1','momokuri-33.1','momokuri-34.1','momokuri-38.1','momokuri-40.1','momokuri-41.1','momokuri-43.1','momokuri-47.1','momokuri-50.1','momokuri-53.1','momokuri-56.1','momokuri-60.1','momokuri-64.1','momokuri-68.1','momokuri-76.1'].includes(journal?.format))return;
 previewTimer=setTimeout(()=>{
  if(serial===previewSerial&&!pending&&$('interpret'))worker.postMessage({type:'interpret',text,serial});
 },160);
}
function showMeaning({preview:p,serial}){
 const hint=$('interpret');
 if(serial!==previewSerial||!hint||pending)return;
 const kinds={ask:'疑う相手を質問',why:'根拠を質問',opinion:'印象を質問',ballot:'昨日の投票理由を質問',
  suspect:'疑いを表明',support:'信頼を表明',nominate:'投票宣言',vote:'投票を依頼（自分の投票宣言なし）',
  agree:'賛成',dissent:'反対',answer:'回答',refuse:'保留',counter:'対案',follow:'提案に同意',
  pp:'PPを提案',withdraw:'投票宣言を撤回',fox:['momokuri-41.1','momokuri-43.1','momokuri-47.1','momokuri-50.1','momokuri-53.1','momokuri-56.1','momokuri-60.1','momokuri-64.1','momokuri-68.1','momokuri-76.1'].includes(journal?.format)?'狐の指摘（投票宣言なし）':'狐の指摘・投票宣言',divine:'占いを依頼',guard:'護衛を依頼',revive:'蘇生を依頼'};
 hint.textContent=p.message||(p.kind?[kinds[p.kind],p.to!=null?names[p.to]+'へ':'',names[p.target]].filter(Boolean).join('　'):
  '自由文として記録します。AIに伝えるには「質問・依頼」も使えます。');
 hint.hidden=false;
}
function send(action){
 previewSerial++;
 if(pending)return;
 pending=action;loading();
 if(!game)showLobby();
 if(ready)worker.postMessage(action);
}
function handleError(message){
 const error=message.split('\n').filter(Boolean).at(-1).replace(/^\w+Error: /,'');
 const mapped={'invalid night for this ability':'その夜はまだ能力を使えません。','a report must concern another seat and a completed night':'自分以外の対象と、過去の夜を選んでください。','a joint play has already been agreed for this night':'今夜の作戦は相談済みです。'};
 $('restoring').hidden=true;
 const restoring=pending?.type==='restore';
 pending=null;stopAuto();render();notify(restoring?'復元できませんでした。'+error:mapped[error]||error);
}
worker.onerror=()=>handleError('AIの起動に失敗しました。最新のブラウザで再読み込みしてください。');
worker.onmessage=({data})=>{
 if(data.preview)return showMeaning(data);
 if(data.ready){ready=true;if(pending)worker.postMessage(pending);return}
 if(data.progress){
  const {done,total}=data.progress;
  $('load-progress').max=total;$('load-progress').value=done;
  $('restore-label').textContent='対局を復元しています　'+done+' / '+total;
  return;
 }
 $('restoring').hidden=true;
 if(data.error){
  if(data.fatal){
   pending=null;showLobby();
   modal('起動できませんでした','<p>最新のChrome、Edge、Safariで開き直してください。</p><p>'+esc(data.error)+'</p>');
  }else handleError(data.error);
  return;
 }
 const action=pending,prev=game;
 game=data.state;pending=null;
 if(data.record)savePosition(data.record);
 rememberTrends(action,prev,game,data.record);
 if(action.type==='speak'||game.phase!=='day')draft='';
 if(['start','restore'].includes(action.type)){
  tab='log';auto=game.human==null&&action.type==='start';
  Object.assign(lobby,{human:game.human,variant:game.variant,requested:journal.setup.requested||''});
  reviewSeat=ids.find(i=>i!==game.human&&i!==0);
 }
 if(!game.replay&&game.outcome&&(!prev?.outcome||action.type==='result'))tab='result';
 if(game.replay&&!prev?.replay)tab='log';
 if(action.type==='pov'&&game.pov!==null&&tab!=='thoughts')tab='private';
 if(action.type==='whisper')tab='private';
 if(action.type==='argue'||action.type==='speak'||action.type==='claim'||action.type==='rebut'||action.type==='challenge')tab='log';
 if(action.type==='step'&&game.phase==='day'&&prev?.phase==='night')tab='log';
 if(blockAuto())auto=false;
 render();schedule();
 if(action.type==='restore'&&restoredReplay&&game.outcome){seek(0,null);return}
 if(game.replay&&tab==='log')$('scroll').scrollTop=$('scroll').scrollHeight;
 animateChange(prev,game);
};
function openAction(value=null,early=false){
 const s=game,kind=early?'vote':s.need;
 const list=s.targets;
 const skip=kind==='depart'||kind==='revive';
 if(!kind||(!list.length&&!skip)){notify('対象を選べません。');return}
 const action=kind==='depart'?'任務を完了して離脱する':actions[kind]+'する';
 modal(kind==='depart'?'任務を完了しますか？':actions[kind]+'先の選択',
  `<form id="choose"><p>${kind==='depart'?roles.spy[3]:early?'先に投票しても議論には参加できます。投票の変更はできません。':'円卓の席番号と名前を確認してください。'}</p>
   ${kind==='depart'?'':`<div class="picker">${list.map(i=>`<label><input type="radio" name="target" value="${i}" ${i===value?'checked':''} required><span>${avatars(i)}${fullName(i)}</span></label>`).join('')}</div>`}
   ${list.length||kind==='depart'?`<button class="primary wide">${action}</button>`:''}
   ${skip?btn('skip',kind==='depart'?'村に残る':'今夜は見送る','light wide'):''}
   </form>`);
}
function claimForm(){
 const s=game,own=s.claims[s.human],me=s.roles[s.human],types=roleTypes(s.variant);
 modal('役職を宣言する',`<p>公開する役職を選びます。実際と違う役職や結果も宣言できます。</p>
 <form id="claim-form"><label for="claim-role">役職</label>
 <select id="claim-role">${types.map(r=>opt(r,roles[r][0],r===(own||me))).join('')}</select>
 <div id="report"></div><button class="primary wide">COする</button>
 ${own?btn('retract',roles[own][0]+'COを撤回','light wide'):''}</form>`);
 reportInputs();
}
function reportInputs(){
 const role=$('claim-role').value,min={seer:1,medium:2,hunter:2,magician:3}[role],s=game;
 const result=['seer','medium'].includes(role),ability={seer:'divine',medium:'medium',hunter:'guard',magician:'revive'}[role];
 const last=s.private.findLast(e=>e.ability===ability);
 $('report').innerHTML=min<s.day?`<label for="reading">結果報告</label>
 <select id="reading">${opt('','役職だけを宣言')+(result?opt('white','○ 人狼以外',last?.is_wolf===false)+opt('black','● 人狼',last?.is_wolf===true):opt('target','対象も報告',!!last))}</select>
 <div id="read-fields"><label for="read-night">行動した夜</label><select id="read-night">${Array.from({length:s.day-min},(_,i)=>opt(min+i,(min+i)+'日目 夜',min+i===(last?.night??s.day-1))).join('')}</select>
 <label for="read-target">対象</label><select id="read-target">${seatOpts(ids.filter(i=>i!==s.human),last?.target)}</select></div>`:'';
 if($('reading'))$('read-fields').hidden=!$('reading').value;
}
function responses(){
 const today=game.events.filter(e=>e.type==='speech'&&e.day===game.day);
 return game.unanswered.map(n=>{
  const e=today[n-1],{kind,target}=e.dialogue;
  const options=[['回答拒否','保留']];
  if(kind==='opinion')options.unshift(['席'+target+'が少し気になる','疑っている'],['席'+target+'を信じたい','信じている']);
  else if(!['ask','why','ballot'].includes(kind))options.unshift(['賛成','賛成'],['反対','反対']);
  const picks=game.targets.filter(i=>i!==target);
  const counter=['vote','pp'].includes(kind);
  return `<div class="history"><b>${names[e.actor]}　#${n}</b><p>${label(e.text)}</p>
   <div class="line">${options.map(([cmd,title])=>btn('reply:#'+n+' '+cmd,title,'light')).join('')+
    (['ask','why','opinion','ballot'].includes(kind)?btn('write:'+n,'理由を書く','dark'):'')}</div>
   ${(counter||['ask','why'].includes(kind))&&picks.length?`<form class="flex" data-response="${n}" data-counter="${counter}">
    <select aria-label="候補を選ぶ">${seatOpts(picks)}</select><button class="light">${counter?'対案を出す':'候補を答える'}</button></form>`:''}</div>`;
 }).join('');
}
function debateForm(){
 const issues=new Set(game.objections||[]);
 const buttons=game.arguments.map((text,i)=>btn('argue:'+i,label(text),'wide light argument'));
 const rows=(issues.size?'<h3>気になる前提を問い直す</h3>'+buttons.filter((_,i)=>issues.has(i)).join('')+'<h3>ほかの進行案・返答</h3>':'')+
 buttons.filter((_,i)=>!issues.has(i)).join('');
 modal('進行を議論する','<p>発言したい案を選んでください。投票宣言や夜の依頼とは別に、理由を添えて二つの進行を比べます。</p>'+rows);
}
function askForm(i=null){
 const others=game.targets;
 modal('質問・依頼',(game.arguments?.length?btn('debate','進行を議論する','dark wide'):'')+(game.commitments?btn('pledges','今日の宣言と約束','light wide'):'')+responses()+`<form id="request">
 <label for="topic">話したいこと</label><select id="topic">
 ${Object.entries({ask:'質問　誰を疑う？',opinion:'質問　この人をどう思う？',why:'質問　理由を教えて',...(game.day>=3&&journal.format!=='momokuri-11.1'?{ballot:'質問　昨日の投票理由は？'}:{}),suspect:'気になる人を挙げる',support:'信頼を伝える',nominate:'処刑候補を提案',vote:'投票を依頼',divine:'占い先を依頼',
 ...(game.variant!=='B'?{guard:'護衛先を依頼'}:{}),...(game.variant==='C'&&game.day>=3?{revive:'蘇生先を依頼'}:{}),
 fox:'狐を告発',pp:'PPを呼びかける',...(others.some(n=>game.claims[n])?{trust:'COした人を支持する'}:{})}).map(([k,v])=>opt(k,v)).join('')}</select>
 <div id="addr"><label for="to">発言相手</label><select id="to">${seatOpts(others,i)}</select></div>
 <div id="obj" hidden><label for="object">対象</label><select id="object"></select></div>
 <button class="dark wide">発言する</button></form>`);
}
function requestInputs(){
 const topic=$('topic').value,solo=['nominate','fox','pp','support','suspect'].includes(topic);
 let to=Number($('to').value);
 $('addr').hidden=solo;
 $('obj').hidden=['ask','why','trust','ballot'].includes(topic);
 if(topic==='trust')$('to').innerHTML=seatOpts(game.targets.filter(i=>game.claims[i]),to);
 else if($('to').options.length!==game.targets.length)$('to').innerHTML=seatOpts(game.targets,to);
 to=Number($('to').value);
 const options=topic==='revive'?ids.filter(i=>!alive(i)):(solo?game.targets:game.alive.filter(i=>i!==to&&(topic!=="vote"||i!==game.human)));
 $('object').innerHTML=seatOpts(options);
}


function whisperForm(){
 const s=game,pack=ids.filter(i=>alive(i)&&s.roles[i]==='wolf');
 const allowPlay=pack.length===2&&!s.private.some(e=>e.type==='whisper'&&e.play&&e.night===s.day);
 modal('狼の密話',`<form id="whisper-form">
  ${s.private.filter(e=>e.type==='whisper'&&e.night===s.day).map(e=>`<p>${describePrivate(e)}</p>`).join('')}
  ${s.day===1?`<label for="fake">占い師の騙り担当</label><select id="fake">${opt('','指定しない')+seatOpts(pack)}</select>`:''}
  ${allowPlay?`<label for="play">明日の作戦</label><select id="play"><option value="">指定しない</option><option value="distance">ライン切り</option><option value="feud">偽装対立</option></select>`:''}
  <label for="whisper-text">仲間への発言</label><textarea id="whisper-text" rows="2" maxlength="160" placeholder="明日はどうする？"></textarea>
  <button class="primary wide">相談を送る</button></form>`);
}
function info(i){
 const s=game;
 if(!s){
  modal(names[i],`<div class="flex"><div class="large-face">${avatars(i)}</div><p>${people[i]}</p></div><div><h3>AIの判断傾向</h3><p>${habits[i]}</p></div>
  ${i?btn('pick:'+i,'このキャラで参加する','primary wide'):'<p>村長は初日犠牲者専用の席です。</p>'}`);
  return;
 }
 const self=i===s.human,privateRole=s.roles[i];
 const speeches=s.events.filter(e=>e.actor===i&&e.type==='speech');
 modal(fullName(i),`<div class="flex"><div class="large-face">${avatars(i)}</div>
 <div><b>${alive(i)?'生存':'退場'}　${self?'あなた':''}</b>
 ${privateRole?'<p>役職　'+roles[privateRole][0]+'</p>':''}<p>CO　${s.claims[i]?roles[s.claims[i]][0]:'なし'}</p></div></div>
 ${s.phase==='day'&&mayPlay()&&alive(i)&&!self?`<div class="line">${btn('contact:'+i,'質問・依頼','dark')}${s.own_vote==null?btn('early:'+i,'投票候補にする','light'):''}</div>`:''}
 ${!s.human||s.outcome?btn('look:'+i,'この席の視点を見る','light wide'):''}
 <h3>これまでの発言</h3>${speeches.map(e=>`<p class="secret">${e.day}日目　${label(e.text)}</p>`).join('')||'<p>まだ発言はありません。</p>'}`);
}
function startMatch(){
 const seed=crypto.getRandomValues(new Uint32Array(1))[0];
 loadTrends();
 send({type:'start',variant:lobby.variant,seed,history:lobby.variant==='F'?trendLog.map(t=>t.row):null,human:lobby.human,requested:lobby.human?lobby.requested:null});
}
function back(){
 clearTimeout(timer);auto=false;draft='';tab='log';game=null;journal=null;render();
}
document.addEventListener('click',event=>{
 const button=event.target.closest('[data-act]');
 if(!button)return;
 const [a,v]=button.dataset.act.split(':'),i=Number(v),dialog=$('modal');
 if(a==='close'){dialog.close();return}
 if(a==='full'){
  (document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen()).catch(()=>notify('全画面に切り替えられません。'));return;
 }
 if(a==='help'){help();return}
 if(a==='guide'||a==='role'){guide(v||null);return}
 if(a==='auto'){
  auto=!auto;
  if(game.replay&&auto&&game.replay.index===game.replay.last)return seek(0);
  showMatch();schedule();return;
 }
 if(a==='speed'){speed=({1:2,2:4,4:8,8:1})[speed];showMatch();schedule();return}
 if(a==='tab'){tab=v;showMatch();return}
 if(pending){notify('AIの処理が終わるまでお待ちください。');return}
 dialog.close();
 if(a==='archive')return archive();
 if(a==='seat'||a==='info'){
  if(a==='seat'&&game?.need&&game.targets.includes(i)&&game.need!=='depart')openAction(i);
  else info(i);return;
 }
 if(!game){
  if(a==='trends')return trendSettings();
  if(a==='reset-trends')return modal('戦術履歴を消しますか？','<p>次の新規対局から初期の傾向を使います。保存済みの対局とリプレイは変わりません。</p>'+btn('erase-trends','消す','primary wide')+btn('trends','戻る','light wide'));
  if(a==='erase-trends'){
   try{localStorage.removeItem(trendKey)}catch{storageWarning=true}
   trendLog=[];render();return trendSettings();
  }
  if(a==='load')return restoreRecord(slots[v].record);
  if(a==='replace-file')return restoreRecord(selectedRecord);
  if(a==='forget')return modal('この記録を削除しますか？','<p>この端末の'+(v==='running'?'中断した対局':'前回の対局')+'を削除します。</p>'+btn('delete:'+v,'削除','primary wide')+btn('archive','戻る','light wide'));
  if(a==='delete'){
   try{localStorage.removeItem(storagePrefix+v)}catch{}
   slots[v]=null;render();return archive();
  }
  if(a==='variant'){lobby.variant=v;if(!roleTypes(v).includes(lobby.requested))lobby.requested=''}
  if(a==='watch')lobby.human=null;
  if(a==="join"&&!lobby.human)lobby.human=1;
  if(a==='pick')lobby.human=i;
  if(a==='character')return modal('キャラを選ぶ','<p>参加する席を選んでください。役職はキャラに関係なく決まります。</p><div class="picker">'+ids.slice(1).map(j=>btn('pick:'+j,avatars(j)+names[j],'person')).join('')+'</div>');
  if(a==='start'&&slots.running)return overwriteWarning('replace-match');
  if(a==='start'||a==='replace-match')return startMatch();
  render();return;
 }
 stopAuto();
 if(a==='reference'){
  const [day,n]=v.split('-').map(Number);
  const source=game.events.filter(e=>e.day===day&&e.type==='speech')[n-1];
  if(source)modal(day+'日目の発言　#'+n,'<h3>'+names[source.actor]+'</h3><p>'+label(source.text)+'</p>');
  return;
 }
 if(game.replay){
  const r=game.replay;
  if(a==='leave'||a==='result')send({type:'result'});
  if(a==='prev'||a==='next')seek(r.index+(a==='prev'?-1:1));
  if(a==='look')seek(r.index,i);
  if(a==='reveal')seek(r.index,game.pov,!r.reveal);
  return;
 }
 switch(a){
  case 'replay':seek(0,null);break;
  case 'export':saveFile({record:journal},'save');break;
  case 'again':case 'exit':back();break;
  case 'leave':
   if(game.outcome)back();
   else modal('村の設定に戻りますか？','<p>'+(storageWarning?'ページを閉じると中断した対局が消えます。保存する場合は先にダウンロードしてください。':'中断した対局は「続きから」で再開できます。')+'</p>'+btn('exit','中断して退村する','primary wide')+btn('close','対局を続ける','light wide'));break;
  case 'look':send({type:'pov',seat:i});break;
  case 'step':case 'end_day':send({type:a});break;
  case 'action':openAction();break;
  case 'vote':case 'early':openAction(a==='early'?i:null,true);break;
  case 'skip':send({type:'night',target:null});break;
  case 'claim':claimForm();break;
  case 'retract':send({type:'claim',role:game.claims[game.human],retract:true});break;
  case 'contact':case 'ask':askForm(a==='contact'?i:null);break;
  case 'debate':debateForm();break;
  case 'confirm-call':send({type:'speak',text:'席'+i+'に投票する'});break;
  case 'drop-call':send({type:'speak',text:'投票宣言を撤回する'});break;
  case 'argue':send({type:'argue',index:i});break;
  case 'pledges':showCommitments();break;
  case 'reply':send({type:'speak',text:v});break;
  case 'write':draft='#'+v+' 回答 ';$('text').value=draft;$('text').focus();break;
  case 'whisper':whisperForm();break;
  case 'challenge':modal('発言を選ぶ',game.replies.map((m,j)=>btn('answer:'+j,label(m),'light wide')).join('')+
    game.challenges.map((m,j)=>btn('cite:'+j,label(m),'light wide')).join(''));break;
  case 'answer':case 'cite':send({type:a==='answer'?'rebut':'challenge',index:i});break;
  case 'study-file':saveFile(game.review.research.markdown,'research','md');break;
  case 'download':saveFile({...game,names,record:journal},'review');break;
 }
});
// Pause before an IME starts composing text so the input is never replaced mid-composition.
document.addEventListener('focusin',e=>{
 if(e.target.id==='text'&&auto){
   clearTimeout(timer);auto=false;
   const toggle=document.querySelector('[data-act="auto"]');
   if(toggle)toggle.innerHTML=icon('play')+'自動';
 }
});
document.addEventListener('input',e=>{
 if(e.target.id==='text'){draft=e.target.value;if(auto)stopAuto();previewSpeech()}
 if(e.target.id==='seek')$('position').textContent=(Number(e.target.value)+1)+' / '+(game.replay.last+1);
});
document.addEventListener('pointerdown',e=>{
 if(['seek','chapter','pov'].includes(e.target.id)&&auto){
  auto=false;clearTimeout(timer);
  const toggle=document.querySelector('[data-act="auto"]');
  if(toggle)toggle.innerHTML=icon('play')+(game.replay?'再生':'自動');
 }
});
document.addEventListener('change',e=>{
 const {id,value}=e.target;
 if(id==='record-file')return openJournal(e.target.files[0]);
 if(id==='seek'||id==='chapter'){stopAuto();return seek(Number(value))}
 if(id==='requested')lobby.requested=value;
 if(id==='pov'){
  stopAuto();const seat=value===''?null:Number(value);
  if(game.replay){tab=seat===null?'log':'private';return seek(game.replay.index,seat)}
  send({type:'pov',seat});
 }
 if(id==='review-seat'){reviewSeat=Number(value);showMatch();$('scroll').scrollTop=0}
 if(id==='claim-role')reportInputs();
 if(id==='reading')$('read-fields').hidden=!value;
 if(id==='topic'||id==='to')requestInputs();
});
document.addEventListener('submit',e=>{
 e.preventDefault();
 if(pending)return;
 const id=e.target.id;
 let action;
 if(e.target.dataset.response){
  const q='席'+e.target.querySelector('select').value;
  action={type:'speak',text:'#'+e.target.dataset.response+' '+(e.target.dataset.counter==='true'?'反対、'+q+'を吊ろう':q+'を疑う')};
 }
 if(id==='say'){
   const text=seatText($('text').value);if(!text)return;
   action={type:'speak',text};
 }
 if(id==='choose'){
   const field=new FormData(e.target).get('target');
   action={type:game.phase==='night'?'night':'vote',target:game.need==='depart'?game.human:Number(field)};
 }
 if(id==='claim-form'){
   action={type:'claim',role:$('claim-role').value};
   const result=$('reading')?.value;
   if(result)Object.assign(action,{night:Number($('read-night').value),target:Number($('read-target').value),is_wolf:result==='target'?null:result==='black'});
 }
 if(id==='request'){
   const to=Number($('to').value),topic=$('topic').value,target=$('object').value;
   if(!$('obj').hidden&&!target){$('modal').close();notify('対象がいません。');return}
   const p='席'+to+'、',q='席'+target;
   action={type:'speak',text:({ask:p+'誰を疑う？',opinion:p+q+'をどう思う？',suspect:q+'が少し気になる',support:q+'を信じたい',why:p+'理由を教えて',ballot:p+'昨日の投票理由は？',vote:p+q+'に投票して',divine:p+q+'を占って',guard:p+q+'を護衛して',revive:p+q+'を蘇生して',nominate:q+'を吊ろう',fox:q+'は狐',pp:'PP '+q,trust:'席'+to+'の発言を支持します。'})[topic]};
   if(topic==='trust')action.trust=to;
 }
 if(id==='whisper-form'){
   const play=$('play')?.value||null,fake_seer=Number($('fake')?.value)||null;
   let text=$('whisper-text').value.trim();
   if(fake_seer)text+=' 席'+fake_seer+'が占いを騙ろう。';
   if(play)text+=play==='feud'?' お互いに疑うふりをしよう。':' 片方だけ相方を疑おう。';
   if(!text){$('whisper-text').focus();$('whisper-text').placeholder='相談内容を入力してください';return}
   action={type:'whisper',text,play,fake_seer};
 }
 if(action){$('modal').close();stopAuto();send(action)}
});
render();
