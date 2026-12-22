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
var input=el('query'),results=[],searchReady=false;
// Keep repeat navigation fast, but refresh lists when a running TV revisits a section.
var catalogStamp=Date.now();
var roots=['data/films.json','data/series.json','menu.json'];
var genres={'95027':'Комедия','91271':'Драма','88781':'Спорт','88784':'Биография'};
var counts={'94190':'1 сезон · 8 серий','94407':'1 сезон · 7 серий','90933':'2 сезона · 54 серии'};
var watched=[],historyTab=4;
var filters=el('filters'),info=el('info'),onFilter=false,playOnly=false;
try{playOnly=localStorage.getItem('cinema.playOnly')==='1';}catch(e){}
function setFilter(only){
  if(only===playOnly)return;
  playOnly=only;
  try{localStorage.setItem('cinema.playOnly',only?'1':'0');}catch(e){}
  saved[0]=saved[1]=0;view().index=0;load();
}
el('all').onclick=function(){setFilter(false);};
el('playable').onclick=function(){setFilter(true);};
function dismiss(){
  info.hidden=true;el('info-cover').removeAttribute('src');highlight();
}
el('dismiss').onclick=dismiss;
function details(item){
  info.hidden=false;
  el('info-title').textContent=item.title;
  el('info-kind').textContent=(item.series?'СЕРИАЛ':'ФИЛЬМ')+'  ·  KINOZED';
  el('info-cover').referrerPolicy='no-referrer';
  el('info-cover').onerror=function(){this.onerror=null;this.src='img/aurora.jpg';};
  el('info-cover').src=item.image||'img/aurora.jpg';
  el('info-meta').textContent=item.titleFooter;
  el('info-text').textContent='Загрузка…';
  el('dismiss').focus();
  get('data/kinozed/info-'+(item.zed%100)+'.json',function(rows){
    var d=rows&&rows[item.zed];
    if(d)el('info-meta').textContent=[item.titleFooter,d[0],d[1]].filter(Boolean).join(' · ');
    el('info-text').textContent=d&&d[2]||'Описание недоступно';
  });
}
var tab=0,atMenu=false,saved=[0,0,0],stack=[],items=[],page=-1,wide=false,requestId=0;
function view(){return stack[stack.length-1];}
function local(url,dir){
  var result=new RegExp('/('+dir+'/[a-zA-Z0-9_./-]+)$').exec(url||'');
  return result && result[1].indexOf('..')<0 ? result[1] : '';
}
function remember(){
  try{sessionStorage.setItem('cinema4',JSON.stringify({tab:tab,stack:stack,saved:saved,stamp:catalogStamp}));}catch(e){}
}
function get(path,done){
  var id=++requestId;
  if(Date.now()-catalogStamp>=600000){
    cache={};catalogStamp=Date.now();
  }
  if(cache[path])return done(cache[path]);
  var req=new XMLHttpRequest();
  req.open('GET',path+'?catalog='+catalogStamp);req.timeout=12000;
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
  el('all').setAttribute('aria-pressed',String(!playOnly));
  el('playable').setAttribute('aria-pressed',String(playOnly));
  filters.className=onFilter?'focused':'';
  for(var i=0;i<tabs.length;i++){
    tabs[i].className=i!==tab?'':(atMenu?'active selected':'active');
    tabs[i].setAttribute('aria-pressed',String(i===tab));
  }
  var index=view().index%size();
  for(i=0;i<cards.children.length;i++){
    var sel=i===index&&!atMenu&&!onFilter;
    cards.children[i].className=sel?'card selected':'card';
    cards.children[i].tabIndex=sel?0:-1;

  }
  el('prev').disabled=view().index<size();
  el('next').disabled=page+size()>=items.length;
  el('position').innerHTML=items.length?'<strong>'+pad(view().index+1)+'</strong> / '+pad(items.length):'';
  var selected=items[view().index],verb='Открыть';
  if(onFilter)verb='К карточкам';
  else if(atMenu)verb='Выбрать';
  else if(selected&&selected.zed)verb='Описание';
  else if(!items.length&&tab===historyTab)verb='К фильмам';
  else if(!items.length&&!input.hidden)verb='Поиск';
  else if(!items.length&&el('status').textContent!=='Загрузка…')verb='Повторить';
  el('verb').textContent=verb;
}
function size(){return wide?6:4;}
function caption(item){
  if(item.record){
    var r=item.record, label=r.done?'Просмотрено':WatchLog.clock(r.pos);
    return [r.title,(r.season!=null?'С'+r.season+' · Э'+r.episode+' · ':'')+label];
  }
  var title=item.title||'',meta=item.titleFooter||'';
  if(item.playerLabel && item.titleHeader)return [item.titleHeader,meta];
  if(wide||item.zed)return [title,meta];
  var id=(/#(\d+)$/.exec(item.action)||[])[1];
  var match=/\s*\(([^()]+)\)$/.exec(title);
  return [match?title.slice(0,match.index):title,
    counts[id]||[match&&match[1].replace(/^(\d+)-(\d+) сезон$/,'Сезоны $1–$2'),genres[id]].filter(Boolean).join(' · ')];
}
function part(parent,cls,text){
  var node=document.createElement('span');node.className=cls;node.textContent=text;
  parent.appendChild(node);return node;
}
function poster(item){
  var url=item.image||view().cover;
  return local(url,'img')||url;
}
var warmTimer,previews=[];
function warmRow(){
  previews=[];
  for(var i=page+size();i<Math.min(page+2*size(),items.length);i++){
    var url=poster(items[i]);
    if(url){
      var img=new Image();
      if(items[i].zed)img.referrerPolicy='no-referrer';
      img.src=url;previews.push(img);
    }
  }
}
function card(item,index){
  var b=document.createElement('button'),art=part(b,'art',''),img=new Image(),label=caption(item);
  var url=poster(item);
  var id=(/#(\d+)$/.exec(item.action)||[])[1];
  var record=item.record || WatchLog.find(id||view().path+'/'+index,watched);
  if(record && record.wide)art.className+=' landscape';
  if(item.zed){
    art.className+=' catalog-only';
    part(art,'fallback',item.title).setAttribute('aria-hidden','true');
    part(art,'info-label','Без видео');
  }
  if(url){
    img.alt='';img.onerror=function(){art.removeChild(img);};
    if(item.zed)img.referrerPolicy='no-referrer';
    img.src=url;art.appendChild(img);
  }
  if(record&&record.duration>0){
    var rail=part(art,'watched','');
    part(rail,'','').style.width=Math.min(100,100*record.pos/record.duration)+'%';
  }
  part(b,label[0].length>19?'name long':'name',label[0]);part(b,'meta',label[1]);
  b.onmousemove=function(){if(info.hidden&&(atMenu||onFilter||index!==view().index)){onFilter=atMenu=false;move(index);}};
  b.onclick=function(){onFilter=atMenu=false;move(index);open();};
  cards.appendChild(b);
}
function move(index){
  view().index=Math.max(0,Math.min(index,items.length-1));
  if(stack.length===1 && tab<3)saved[tab]=view().index;
  var start=Math.floor(view().index/size())*size();
  if(page!==start||cards.children.length!==Math.min(size(),items.length-start)){
    page=start;cards.textContent='';
    clearTimeout(warmTimer);
    warmTimer=setTimeout(warmRow,120);
    for(var i=start;i<Math.min(start+size(),items.length);i++)card(items[i],i);
  }
  highlight();
}
// The compact index is separate from the MSX lists of playable titles.
// Only the visible cards need images. Fetch descriptions when a card opens.
function seasonLabel(season){
  if(!season || season==='Все сезоны')return season;
  var numbers=season.split(',');
  if(numbers.length>1&&numbers.every(function(v,i){return Number(v)===Number(numbers[0])+i;})){
    season=numbers[0]+'–'+numbers[numbers.length-1];
  }
  return /^\d+$/.test(season)?season+' сезон':'Сезоны '+season.replace('-', '–');
}
function library(n,done,preview){
  var section=n===0?'films':'series';
  get(roots[n],function(base){
    var primary=(base&&base.items||[]).filter(function(row){return row.action;});
    if(playOnly)return done(primary);
    var path='data/kinozed/'+section+'.json';
    if(cache[path+'.merged'])return done(cache[path+'.merged']);
    if(preview)preview(primary);
    get(path,function(rows){
      if(!Array.isArray(rows))return done(primary);
      var known={},merged=primary.slice();
      primary.forEach(function(row){known[normalize(row.title)]=true;});
      rows.forEach(function(r){
        var year=r[2],season=r[3],title=r[1];
        if(!n && year && known[normalize(title+' ('+year+')')])return;
        var meta=[year,seasonLabel(season)].filter(Boolean).join(' · ');
        merged.push({zed:r[0],title:title,titleFooter:meta,series:n===1,
          image:r[4]?'https://hd.kinozed.org'+r[4]:'',action:'info:'+r[0]});
      });
      cache[path+'.merged']=merged;done(merged);
    });
  });
}
function load(){
  clearTimeout(warmTimer);items=[];page=-1;cards.textContent='';el('heading').textContent='';
  el('status').textContent='Загрузка…';highlight();
  input.hidden=tab!==3||stack.length>1;
  filters.hidden=stack.length>1||tab===2||tab===historyTab;
  if(filters.hidden)onFilter=false;
  watched=WatchLog.all();
  if(tab===historyTab){
    ++requestId;
    wide=false;document.body.className='history';
    items=watched.map(function(r){return {record:r,image:r.image,action:'resume:'+r.route};});
    el('status').textContent=items.length?'':WatchLog.available()?'Здесь появятся фильмы и сериалы, которые вы смотрели':'Хранилище истории недоступно';
    move(view().index);return;
  }
  if(!input.hidden){
    wide=false;document.body.className='search';
    input.value=view().query||'';
    searchReady=false;
    library(0,function(films){
      library(1,function(series){
        var combined=films.concat(series);
        results=combined.filter(function(r){return !r.zed;}).concat(combined.filter(function(r){return r.zed;}));
        searchReady=true;filter(view().index);
      });
    });
    return;
  }
  if(tab<2 && stack.length===1){
    wide=false;document.body.className='library';
    var initial=view().index;
    library(tab,function(data){
      var index=items.length?view().index:initial;
      items=data;
      el('status').textContent=items.length?'':'Каталог недоступен. Нажмите OK, чтобы повторить';
      move(index);
    },function(primary){
      if(initial>=primary.length)return;
      items=primary;el('status').textContent='';move(initial);
    });
    return;
  }
  get(view().path,function(data){
    if(data && data.menu){
      var shows=data.menu.filter(function(row){return /\/index\.json$/.test(row.data);});
      if(shows.length===1){
        view().path=local(shows[0].data,'data');return load();
      }
      data={headline:'Шоу',items:shows.map(function(s){
        return {title:s.label,image:s.cover,titleFooter:s.summary,action:'content:'+s.data};
      })};
    }
    items=data&&data.items?data.items.filter(function(row){return row.action;}):[];
    wide=tab===2 || stack.length>1;
    document.body.className=shows?'shows':wide?'wide':'';
    el('heading').textContent=wide&&data?data.headline:'';
    el('status').textContent=items.length?'':'Каталог недоступен. Нажмите OK, чтобы повторить';
    move(view().index);
  });
}
function normalize(text){return text.toLowerCase().replace(/ё/g,'е').trim();}
function filter(index){
  view().query=input.value;
  if(!searchReady)return;
  var q=normalize(input.value);
  items=q?results.filter(function(item){return (item.lookup||(item.lookup=normalize(item.title+' '+(item.titleFooter||'')))).indexOf(q)!==-1;}):results;
  el('status').textContent=items.length?'':results.length?'Ничего не найдено':'Каталог недоступен';
  page=-1;move(index);
}
input.oninput=function(){filter(0);};
input.onfocus=function(){onFilter=atMenu=false;highlight();};
function section(n,menu){
  onFilter=false;tab=(n+tabs.length)%tabs.length;atMenu=menu;
  stack=[{path:roots[tab],index:saved[tab]||0}];load();
  if(tab===3 && !atMenu)input.focus();
}
function open(){
  if(onFilter){onFilter=false;if(!items.length&&!input.hidden)input.focus();highlight();return;}
  if(tab===historyTab&&!items.length){section(0,false);return;}
  if(atMenu){atMenu=false;if(!input.hidden)input.focus();highlight();return;}
  if(!items.length && !input.hidden)return input.focus();
  if(!items.length){if(el('status').textContent!=='Загрузка…')load();return;}
  var item=items[view().index],action=item.action;
  if(item.zed)return details(item);
  if(item.record){
    view().index=0;remember();location.href='player.html?v=7&catalog=1#'+item.record.route;return;
  }
  if(action.indexOf('content:')===0){
    var path=local(action,'data');
    if(!path)return;
    stack.push({path:path,index:0,cover:item.image||view().cover});load();return;
  }
  var film=/^link:https?:\/\/[^#]+\/player\.html(?:\?v=\d+)?#(\d+)$/.exec(action);
  if(!film && action.indexOf('video:')!==0)return;
  remember();
  location.href='player.html?v=7&catalog=1#'+(film?film[1]:view().path+'/'+view().index);
}
function menu(){
  onFilter=false;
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
  if(onFilter){
    if(code===37||code===39)setFilter(code===39);
    if(code===38){if(!input.hidden)input.focus();else menu();}
    if(code===40){onFilter=false;highlight();}
    return;
  }
  var i=view().index,cols=window.innerWidth<=window.innerHeight?2:wide?3:4;
  if(code===38){
    if(!filters.hidden && i<cols){onFilter=true;highlight();return;}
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
  if(!info.hidden){
    e.preventDefault();e.stopPropagation();
    if(!e.repeat&&[8,27,461,10009,13,37].indexOf(code)>=0)dismiss();
    return;
  }
  if(e.target===input){
    if([13,38,40,27,461,10009].indexOf(code)<0)return;
    e.preventDefault();e.stopPropagation();input.blur();
    if(code!==13 && code!==40)menu();
    else if(!items.length){onFilter=true;highlight();}
    return;
  }
  if([33,34,427,428].indexOf(code)>=0){
    e.preventDefault();turn(code===33||code===427?-1:1);return;
  }
  if([8,27,461,10009,13,37,38,39,40,415].indexOf(code)<0)return;
  e.preventDefault();e.stopPropagation();
  if(!e.repeat||code===37||code===39||code===38||code===40)key(code);
},true);
Array.prototype.forEach.call(tabs,function(button,i){button.onclick=function(){section(i,false);};});
function turn(delta){
  if(!info.hidden||page<0||page+delta*size()<0||page+delta*size()>=items.length)return;
  input.blur();onFilter=atMenu=false;move(page+delta*size());
}
el('prev').onclick=function(){turn(-1);};
el('next').onclick=function(){turn(1);};
var wheelTime=0;
document.addEventListener('wheel',function(e){
  if(!e.deltaY||Date.now()-wheelTime<120)return;
  wheelTime=Date.now();turn(e.deltaY>0?1:-1);
});
el('back').onclick=back;el('menu').onclick=menu;el('confirm').onclick=open;
function restore(){
  var state;
  try{state=JSON.parse(sessionStorage.getItem('cinema4'));sessionStorage.removeItem('cinema4');}catch(e){}
  if(state && state.stack.length){
    if(state.stamp && Date.now()-state.stamp<600000)catalogStamp=state.stamp;
    saved=state.saved;tab=state.tab;stack=state.stack;atMenu=false;load();
  }else if(!stack.length)section(0,false);
  else load();
}
window.addEventListener('pageshow',function(e){if(e.persisted)restore();});
restore();
})();
