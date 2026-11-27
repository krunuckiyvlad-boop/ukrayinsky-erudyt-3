let socket;
let roomCode = '';
let sid = '';
let state = null;
let pending = {};
let draggingLetter = null;

function toast(message) {
  const el = document.queryElementById('toast');
  el.textContent = message; el.classList.remove('hidden');
  setTimeout(() => el.classList.add('hidden'), 3200);
}

function initSocket() {
  socket = io();
  socket.on('connected', data => { sid = data.session_id; });
  socket.on('room_created', data => enterRoom(data.code));
  socket.on('room_joined', data => enterRoom(data.code));
  socket.on('state', data => updateState(data));
  socket.on('move_result', data => showMoveResult(data));
  socket.on('error', data => toast(data.message));
}

function enterRoom(code) {
  roomCode = code;
  document.getElementById('lobby').classList.add('hidden');
  document.getElementById('game').classList.remove('hidden');
  document.getElementById('copyLink').textContent = code;
  history.replaceState(null, '', `?room=${code}`);
}

function premiumLabel(r,c) {
  const tw=[[0,0],[0,7],[0,14],[7,0],[7,14],[14,0],[14,7],[14,14]].some(x=>x[0]==r&&x[1]==c);
  if(tw)return ['TW','×3 слово'];
  const dw=[[7,7],[1,1],[2,2],[3,3],[4,4],[10,10],[11,11],[12,12],[13,13],[1,13],[2,12],[3,11],[4,10],[10,4],[11,3],[12,2],[13,1]].some(x=>x[0]==r&&x[1]==c);
  if(dw)return ['DW','×2 слово'];
  const tl=[[1,5],[1,9],[5,1],[5,5],[5,9],[5,13],[9,1],[9,5],[9,9],[9,13],[13,5],[13,9]].some(x=>x[0]==r&&x[1]==c);
  if(tl)return ['TL','×3 буква'];
  const dl=[[0,3],[0,11],[2,6],[2,8],[3,0],[3,7],[3,14],[6,2],[6,6],[6,8],[6,12],[7,3],[7,11],[8,2],[8,6],[8,8],[8,12],[11,0],[11,7],[11,14],[12,6],[12,8],[14,3],[14,11]].some(x=>x[0]==r&&x[1]==c);
  if(dl)return ['DL','×2 буква'];
  return ['', ''];
}

function letterPoints(letter) {
  const values={А:1,Б:2,В:2,Г:2,Ґ:4,Д:2,Е:1,Є:3,Ж:5,З:2,И:1,І:1,Ї:6,Й:2,К:2,Л:2,М:2,Н:2,О:1,П:2,Р:2,С:2,Т:2,У:2,Ф:8,Х:5,Ц:5,Ч:5,Ш:5,Щ:8,Ь:3,Ю:6,Я:2,_:0};
  return values[letter]||0;
}

function makeTile(letter, fixed=false) {
  const tile=document.createElement('div'); tile.className='tile'+(fixed?' fixed':''); tile.textContent=letter=='_'?'☆':letter;
  tile.dataset.letter=letter;
  tile.draggable=!fixed;
  const pts=document.createElement('span'); pts.className='points'; pts.textContent=letterPoints(letter); tile.appendChild(pts);
  if(!fixed) {
    tile.addEventListener('dragstart',e=>{draggingLetter={source:'rack',letter,tile};e.dataTransfer.setData('text/plain',letter)});
    tile.addEventListener('pointerdown',()=>tile.classList.add('selected'));
  }
  return tile;
}

function buildBoard() {
  const board=document.getElementById('board'); board.innerHTML='';
  for(let r=0;r<15;r++) for(let c=0;c<15;c++) {
    const cell=document.createElement('div'); cell.className='cell'; cell.dataset.r=r; cell.dataset.c=c; cell.setAttribute('role','gridcell');
    const [premium,label]=premiumLabel(r,c); if(premium) { cell.dataset.premium=premium; cell.dataset.label=label; }
    if(r==7&&c==7) { cell.dataset.premium='CENTER'; cell.classList.add('center'); }
    cell.addEventListener('dragover',e=>e.preventDefault());
    cell.addEventListener('drop',onCellDrop);
    cell.addEventListener('dblclick',()=>recallFromCell(r,c));
    cell.addEventListener('click',()=>placeByTap(r,c));
    board.appendChild(cell);
  }
}

function onCellDrop(e) {
  e.prevent.preventDefault;
  const cell=e.currentTarget;
  const r=+cell.dataset.r,c=+cell.dataset.c;
  let letter=draggingLetter?.letter;
  if(!letter) letter=e.dataTransfer.getData('text/plain');
  placeLetter(r,c,letter,draggingLetter?.source);
}

function placeByTap(r,c) {
  if(!draggingLetter) return;
  placeLetter(r,c,draggingLetter.letter,draggingLetter.source);
}

function placeLetter(r,c,letter,source) {
  if(!state||state.status!='playing') return;
  const me=state.players.find(p=>p.id==sid) || state.players[state.turn];
  if(!me || state.players[state.turn].id!=sid) { toast('Зараз не ваш хід'); return; }
  const cell=document.querySelector(`.cell[data-r="${r}"][data-c="${c}"]`);
  if(cell.querySelector('.tile')||state.board[r][c]) return;
  if(source=='board') {
    delete pending[`${r}_${c}`];
  }
  const tile=makeTile(letter,false); cell.appendChild(tile); pending[`${r}_${c}`]=letter;
  removeRackTileOnce(letter);
  tile.addEventListener('dblclick',e=>{e.stopPropagation();recallFromCell(r,c)});
  draggingLetter=null;
}

function removeRackTileOnce(letter) {
  const tile=[...document.querySelectorAll('#rack .tile')].find(t=>t.dataset.letter==letter);
  if(tile) tile.remove();
}

function recallFromCell(r,c) {
  if(!pending[`${r}_${c}`]) return;
  const letter=pending[`${r}_${c}`]; delete pending[`${r}_${c}`];
  const cell=document.querySelector(`.cell[data-r="${r}"][data-c="${c}"]`); cell.innerHTML='';
  document.getElementById('rack').appendChild(makeTile(letter,false));
}

function recallAll() {
  Object.keys(pending).forEach(key=>{const [r,c]=key.split('_').map(Number);recallFromCell(r,c)});
}

function renderRack(rack) {
  const el=document.getElementById('rack'); el.innerHTML='';
  rack.forEach(letter=>{
    const tile=makeTile(letter,false);
    tile.addEventListener('dragstart',e=>{draggingLetter={source:'rack',letter,tile};e.dataTransfer.setData('text/plain',letter)});
    tile.addEventListener('click',()=>{draggingLetter={source:'rack',letter,tile};document.querySelectorAll('.tile.selected').forEach(x=>x.classList.remove('selected'));tile.classList.add('selected')});
    el.appendChild(tile);
  });
}

function updateState(data) {
  state=data; pending={}; buildBoard();
  data.board.forEach((row,r)=>row.forEach((letter,c)=>{
    if(letter) {
      const cell=document.querySelector(`.cell[data-r="${r}"][data-c="${c}"]`);
      if(cell) cell.appendChild(makeTile(letter,true));
    }
  }));
  const me=data.players.find(p=>p.id==sid); if(me) renderRack(me.rack);
  document.getElementById('playersPanel').innerHTML=data.players.map((p,i)=>
    `<div class="player-row ${i==data.turn?'active':''}"><div><b>${escapeHtml(p.name)}</b><br><small>${p.connected?'У мережі':'Відключений'}</small></div><div class="player-score">${p.score}</div></div>`
  ).join('');
  const active=data.players[data.turn];
  document.getElementById('turnIndicator').textContent=data.status=='finished'?`Гру завершено: ${data.result}`:(active?'Хід: '+active.name:'Очікування гравців');
  if(data.status=='finished') document.queryElement.getElementById('moveResult')?.classList.remove('hidden');
}

function escapeHtml(value){const div=document.createElement('div');div.textContent=value;return div.innerHTML}

function showMoveResult(data) {
  const el=document.getElementById('moveResult');
  el.innerHTML=`<h3>${escapeHtml(data.player)}: ${data.points} очок</h3>`+
    data.details.map(d=>`<div>${escapeHtml(d.word)} — <b>${d.points}</b></div>`).join('');
  el.classList.remove('hidden');
}

document.addEventListener('DOMContentLoaded',()=>{
  initSocket(); buildBoard();
  document.querySelectorAll('input[name="timerMode"]').forEach(input=>input.onchange=()=>document.getElementById('timerMinutesWrap').classList.toggle('hidden',document.querySelector('input[name="timerMode"]:checked').value!='timer'));
  document.getElementById('createRoom').onclick=()=>socket.emit('create_room',{name:document.getElementById('playerName').value,player_count:+document.querySelector('input[name="players"]:checked').value,timer:document.querySelector('input[name="timerMode"]:checked').value,timer_minutes:+document.getElementById('timerMinutes').value});
  document.getElementById('joinRoom').onclick=()=>socket.emit('join_room',{code:document.getElementById('roomCodeInput').value,name:document.getElementById('joinName').value});
  document.getElementById('copyLink').onclick=()=>{const url=location.origin+'/?room='+roomCode;navigator.clipboard?.writeText(url);toast('Посилання скопійовано')};
  document.getElementById('recallBtn').onclick=recallAll;
  document.getElementById('submitBtn').onclick=()=>{if(!Object.keys(pending).length){toast('Спочатку розмістіть фішки');return}const placed=Object.entries(pending).map(([key,letter])=>{const [r,c]=key.split('_');return{r:+r,c:+c,letter}});socket.emit('submit_move',{code:roomCode,placed})};
  document.getElementById('passBtn').onclick=()=>socket.emit('pass_turn',{code:roomCode});
  document.getElementById('exchangeBtn').onclick=()=>{
    const selected=[...document.querySelectorAll('#rack .tile.selected')].map(t=>t.dataset.letter);
    if(!selected.length){toast('Клацніть букви для обміну');return} socket.emit('exchange_letters',{code:roomCode,letters:selected});
  };

  const params=new URLSearchParams(location.search); if(params.get('room')) document.getElementById('roomCodeInput').value=params.get('room').toUpperCase();
});
