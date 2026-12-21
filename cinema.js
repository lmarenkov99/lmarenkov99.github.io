(function(){
'use strict';
function el(id){return document.getElementById(id);}
function pad(n){return (n<10?'0':'')+n;}
function clock(){
  var now=new Date();
  el('clock').textContent=pad(now.getHours())+':'+pad(now.getMinutes());
}
clock();setInterval(clock,10000);

var tabs=document.querySelectorAll('nav button'),cards=el('cards'),cache={};
var roots=['data/films.json','data/series.json','menu.json'];
var genres={'95027':'Комедия','91271':'Драма','88781':'Спорт','88784':'Биография'};
var counts={'94190':'1 сезон · 8 серий','94407':'1 сезон · 7 серий','90933':'2 сезона · 54 серии'};
var tab=0,atMenu=false,saved=[0,0,0],stack=[],items=[],page=-1,wide=false,requestId=0;
function view(){return stack[stack.length-1];}
function local(url,dir){
  var result=new RegExp('/('+dir+'/[a-zA-Z0-9_./-]+)$').exec(url||'');
  return result && result[1].indexOf('..')<0 ? result[1] : '';
}
function remember(){
  try{sessionStorage.setItem('cinema4',JSON.stringify({tab:tab,stack:stack,saved:saved}));}catch(e){}
}
function get(path,done){
  var id=++requestId;
  if(cache[path])return done(cache[path]);
  var req=new XMLHttpRequest();
  req.open('GET',path);req.timeout=12000;
  req.onload=function(){
    if(id!==requestId)return;
    if(req.status===200){
      try{cache[path]=JSON.parse(req.responseText);}catch(e){}
    }
    done(cache[path]);
  };
  req.onerror=req.ontimeout=function(){if(id===requestId)done(null);};
  req.send();
}
function highlight(){
  for(var i=0;i<tabs.length;i++){
    tabs[i].className=i!==tab?'':(atMenu?'active selected':'active');
    tabs[i].setAttribute('aria-pressed',String(i===tab));
  }
  var index=view().index%size();
  for(i=0;i<cards.children.length;i++){
    var sel=i===index&&!atMenu;
    cards.children[i].className=sel?'card selected':'card';
    cards.children[i].tabIndex=sel?0:-1;
  }
  el('position').innerHTML=items.length?'<strong>'+pad(view().index+1)+'</strong> / '+pad(items.length):'';
  el('verb').textContent=atMenu?'Выбрать':items.length||el('status').textContent==='Загрузка…'?'Открыть':'Повторить';
}
function size(){return wide?6:4;}
function caption(item){
  var title=item.title||'',meta=item.titleFooter||'';
  if(item.playerLabel && item.titleHeader)return [item.titleHeader,meta];
  if(wide)return [title,meta];
  var id=(/#(\d+)$/.exec(item.action)||[])[1];
  var match=/\s*\(([^()]+)\)$/.exec(title);
  return [match?title.slice(0,match.index):title,
    counts[id]||[match&&match[1],genres[id]].filter(Boolean).join(' · ')];
}
function part(parent,cls,text){
  var node=document.createElement('span');node.className=cls;node.textContent=text;
  parent.appendChild(node);return node;
}
function card(item,index){
  var b=document.createElement('button'),art=part(b,'art',''),img=new Image(),label=caption(item);
  if(item.image || view().cover){
    var url=item.image||view().cover;
    img.alt='';img.onerror=function(){art.removeChild(img);};
    img.src=local(url,'img')||url;art.appendChild(img);
  }
  part(b,'name',label[0]);part(b,'meta',label[1]);
  b.onmousemove=function(){if(atMenu||index!==view().index){atMenu=false;move(index);}};
  b.onclick=function(){atMenu=false;move(index);open();};
  cards.appendChild(b);
}
function move(index){
  view().index=Math.max(0,Math.min(index,items.length-1));
  if(stack.length===1)saved[tab]=view().index;
  var start=Math.floor(view().index/size())*size();
  if(page!==start){
    page=start;cards.textContent='';
    for(var i=start;i<Math.min(start+size(),items.length);i++)card(items[i],i);
  }
  highlight();
}
function load(){
  items=[];page=-1;cards.textContent='';el('heading').textContent='';
  el('status').textContent='Загрузка…';highlight();
  get(view().path,function(data){
    if(data && data.menu){
      var shows=data.menu.filter(function(row){return /\/index\.json$/.test(row.data);});
      if(shows.length===1){
        view().path=local(shows[0].data,'data');return load();
      }
      data={headline:'Шоу',items:shows.map(function(s){return {title:s.label,action:'content:'+s.data};})};
    }
    items=data&&data.items?data.items.filter(function(row){return row.action;}):[];
    wide=tab===2 || stack.length>1;
    document.body.className=wide?'wide':'';
    el('heading').textContent=wide&&data?data.headline:'';
    el('status').textContent=items.length?'':'Каталог недоступен. Нажмите OK, чтобы повторить';
    move(view().index);
  });
}
function section(n,menu){
  tab=(n+tabs.length)%tabs.length;atMenu=menu;
  stack=[{path:roots[tab],index:saved[tab]}];load();
}
function open(){
  if(atMenu){atMenu=false;highlight();return;}
  if(!items.length){if(el('status').textContent!=='Загрузка…')load();return;}
  var item=items[view().index],action=item.action;
  if(action.indexOf('content:')===0){
    var path=local(action,'data');
    if(!path)return;
    stack.push({path:path,index:0,cover:item.image||view().cover});load();return;
  }
  var film=/^link:https?:\/\/[^#]+\/player\.html(?:\?v=\d+)?#(\d+)$/.exec(action);
  if(!film && action.indexOf('video:')!==0)return;
  remember();
  location.href='player.html?v=4&catalog=1#'+(film?film[1]:view().path+'/'+view().index);
}
function menu(){
  if(stack.length>1)section(tab,true);
  else{atMenu=true;highlight();}
}
function back(){
  if(stack.length>1){stack.pop();atMenu=false;load();return;}
  if(!atMenu)return menu();
  if(/[?&]msx=1\b/.test(location.search))location.replace('https://msx.benzac.de/exit.html');
  else if(history.length>1)history.back();
  else section(0,false);
}
function key(code){
  if([8,27,461,10009].indexOf(code)>=0)return back();
  if(code===13||code===415)return open();
  if(atMenu){
    if(code===40){atMenu=false;highlight();}
    if(code===37||code===39)section(tab+(code===37?-1:1),true);
    return;
  }
  var i=view().index,cols=window.innerWidth<=window.innerHeight?2:wide?3:4;
  if(code===38){
    if(i<cols)return stack.length>1?back():menu();
    move(i-cols);
  }
  if(code===40 && Math.floor(i/cols)<Math.floor((items.length-1)/cols))move(i+cols);
  if(code===37 && !i)return menu();
  if(code===37)move(i-1);
  if(code===39)move(i+1);
}
var keys={Enter:13,ArrowLeft:37,ArrowRight:39,ArrowUp:38,ArrowDown:40,Escape:27,Backspace:8,GoBack:10009};
document.addEventListener('keydown',function(e){
  var code=e.keyCode||keys[e.key];
  if([8,27,461,10009,13,37,38,39,40,415].indexOf(code)<0)return;
  e.preventDefault();e.stopPropagation();
  if(!e.repeat||code===37||code===39||code===38||code===40)key(code);
},true);
Array.prototype.forEach.call(tabs,function(button,i){button.onclick=function(){section(i,false);};});
el('back').onclick=back;el('menu').onclick=menu;el('confirm').onclick=open;
function restore(){
  var state;
  try{state=JSON.parse(sessionStorage.getItem('cinema4'));sessionStorage.removeItem('cinema4');}catch(e){}
  if(state && state.stack.length){
    saved=state.saved;tab=state.tab;stack=state.stack;atMenu=false;load();
  }else if(!stack.length)section(0,false);
}
window.addEventListener('pageshow',function(e){if(e.persisted)restore();});
restore();
})();
