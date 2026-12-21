// Parse only JSON values returned by the public embed. Never run its scripts.
function sources(text) {
  function field(re) {
    var m=re.exec(text);
    return m ? JSON.parse(m[1]) : null;
  }
  var seasons=field(/^\s*seasons:\s*(\[.*\])\s*,?\s*$/m);
  function supported(ep){return ep && !ep.blocked && /^https:\/\//.test(ep.hls);}
  if(seasons){
    return seasons.filter(function(s){
      if(s.blocked || !Array.isArray(s.episodes))return false;
      s.episodes=s.episodes.filter(supported);
      return s.episodes.length;
    }).sort(function(a,b){return Number(a.season)-Number(b.season);});
  }
  var movie={dash:field(/^\s*dash:\s*(".*")\s*,?\s*$/m),
    hls:field(/^\s*hls:\s*(".*")\s*,?\s*$/m),
    audio:field(/^\s*audio:\s*(\{.*\})\s*,?\s*$/m)};
  return supported(movie)?[{episodes:[movie]}]:[];
}
(function(){
'use strict';
function el(id){return document.getElementById(id);}
var video=el('film'),panel=el('panel'),picker=el('picker'),actions=el('actions'),options=el('options');
var filmId=(/^[#](\d{1,10})$/.exec(location.hash)||/^\?tv=(\d{1,10})$/.exec(location.search)||[])[1];
var collection=/^#(data\/[\w-]+\/(?:[a-f0-9]{20}\/)?\w+\.json)\/(\d+)$/.exec(location.hash);
var seasons=[],si=0,ei=0,voices=[],heights=[],voice=0,quality=-1,ready=false,started=false;
var hls=null,focus=0,pick=0,selectOption,hideTimer,noteTimer,error='';
var preferredVoice='',preferredQuality=0,dash=null,dashTracks=[],deadline,attempt=0;
function episode(){return seasons[si].episodes[ei];}
var time=WatchLog.clock,record=null,offset=0,playing=false,pendingSeek=null,lastWrite=0,warned=false;
function prepareRecord(ep){
  var route=filmId||collection[1]+'/'+ep.index;
  var saved=WatchLog.find(route),season=seasons[si].season,number=ep.episode;
  var same=saved && String(saved.season)===String(season) && String(saved.episode)===String(number);
  offset=same && !saved.done?saved.pos:0;
  if(same && saved.voice)preferredVoice=saved.voice;
  record={route:route,season:season,episode:number,
    title:ep.item?ep.item.title:el('title').textContent,
    image:el('cover').getAttribute('src')||'',wide:!!ep.item,
    duration:same?saved.duration:0,pos:offset,done:false};
  playing=false;pendingSeek=null;lastWrite=0;
}
function checkpoint(finished){
  if(!record || !playing || pendingSeek!==null)return;
  var duration=video.duration,position=video.currentTime;
  if(!isFinite(duration)||duration<=0||!isFinite(position))return;
  record.done=!!finished||video.ended;
  record.duration=duration;
  record.pos=record.done?duration:Math.min(duration,Math.max(0,position));
  record.voice=voices[voice]||'';
  offset=record.done?0:record.pos;
  lastWrite=Date.now();
  if(!WatchLog.save(record)&&!warned){warned=true;note('На этом устройстве история недоступна');}
}
function applySeek(){
  if(pendingSeek===null||video.readyState<1||!isFinite(video.duration)||video.duration<=0)return;
  var pos=pendingSeek<video.duration?pendingSeek:0;
  try{
    if(video.currentTime!==pos)video.currentTime=pos;
    pendingSeek=null;
  }catch(e){note('Не удалось перейти к сохранённому времени');}
}
function restart(){
  offset=0;toggle();
}
function tick(){
  el('current').textContent=time(video.currentTime);
  el('duration').textContent=time(video.duration);
  el('progress').style.width=(video.duration?100*video.currentTime/video.duration:0)+'%';
}
function note(msg){
  clearTimeout(noteTimer);el('notice').textContent=msg;
  if(msg)noteTimer=setTimeout(function(){el('notice').textContent='';},2000);
}
function show(){
  panel.hidden=false;clearTimeout(hideTimer);
  if(started && !video.paused && picker.hidden)hideTimer=setTimeout(function(){panel.hidden=true;},2500);
}
function mark(box,index){
  for(var i=0;i<box.children.length;i++)box.children[i].className=i===index?'sel':'';
  var b=box.children[index];
  if(box===options && b){
    var y=b.getBoundingClientRect(),r=box.getBoundingClientRect();
    if(y.top<r.top)box.scrollTop+=y.top-r.top-6;
    if(y.bottom>r.bottom)box.scrollTop+=y.bottom-r.bottom+6;
  }
}
function add(box,label,value,fn){
  var b=document.createElement('button'),t=document.createElement('span');
  t.textContent=label;b.appendChild(t);
  if(value){
    var v=document.createElement('strong');v.textContent=value;b.appendChild(v);
  }
  b.tabIndex=-1;b.onclick=fn;
  var pos=box.children.length;
  b.onmouseenter=function(){if(box===options)pick=pos;else focus=pos;mark(box,pos);};
  box.appendChild(b);
  return b;
}
function closePicker(){picker.hidden=true;show();}
function list(label,entries,selected,fn){
  clearTimeout(hideTimer);
  el('category').textContent=label;options.textContent='';picker.hidden=false;
  pick=selected;selectOption=function(i){closePicker();fn(i);draw();};
  entries.forEach(function(name,i){add(options,name,i===selected?'✓':'',function(){selectOption(i);});});
  options.scrollTop=0;mark(options,pick);
}
function exit(){
  checkpoint();playing=false;
  ++attempt;clearTimeout(deadline);if(hls)hls.destroy();if(dash)dash.reset();video.pause();
  if(history.length>1)history.back();
  else if(/[?&]catalog=1\b/.test(location.search))location.replace('index.html?msx=1');
  else location.replace('https://msx.benzac.de/exit.html');
}
function fail(reason){
  checkpoint();playing=false;
  clearTimeout(deadline);ready=false;error=reason;started=false;focus=0;
  video.pause();picker.hidden=true;note('');show();draw();
}
function request(url,cb){
  var xhr=new XMLHttpRequest();
  xhr.open('GET',url);xhr.timeout=18000;
  xhr.onload=function(){
    if(xhr.status!==200)return fail('Источник недоступен. Код '+xhr.status);
    cb(xhr.responseText);
  };
  xhr.ontimeout=xhr.onerror=function(){fail('Не удалось подключиться к источнику');};
  xhr.send();
}
function draw(){
  actions.textContent='';panel.className=started?'playing':'';
  el('hint').textContent=error || (started?'← →  Выбор    ·    OK  Подтвердить    ·    ↑  Перемотка    ·    ↓  Панель':'Стрелки для выбора　 OK для подтверждения　 Назад для выхода');
  if(error)add(actions,'Повторить','',init);
  else if(!started&&ready&&offset>=1){
    add(actions,'Продолжить',time(offset),toggle);
    add(actions,'С начала','',restart);
  }
  else add(actions,ready?(video.paused?(started?'Продолжить':'Смотреть'):'Пауза'):'Загрузка…','',toggle).disabled=!ready;
  if(seasons.length && seasons[si].season!=null){
    if(!collection)add(actions,'Сезон',String(seasons[si].season),function(){
      list('Сезон',seasons.map(function(s){return 'Сезон '+s.season;}),si,function(i){
        if(i!==si){checkpoint();si=i;ei=0;load();}
      });
    });
    add(actions,'Серия',String(episode().episode),function(){
      list('Серия',seasons[si].episodes.map(function(ep){return 'Серия '+ep.episode;}),ei,function(i){
        if(i!==ei){checkpoint();ei=i;load();}
      });
    });
  }
  if(ready && voices.length)add(actions,'Озвучка',voices[voice],function(){
    list('Озвучка',voices,voice,function(i){
      preferredVoice=voices[i];voice=i;
      applyVoice();
    });
  });
  if(ready && heights.length)add(actions,'Качество',quality<0?'Авто':heights[quality].height+'p',function(){
    list('Качество',heights.map(function(v){return v.height+'p';}).concat('Авто'),quality<0?heights.length:quality,function(i){
      quality=i===heights.length?-1:i;preferredQuality=quality<0?-1:heights[i].height;
      if(dash)applyDashQuality();
      else hls.currentLevel=quality<0?-1:heights[i].index;
    });
  });
  add(actions,'Назад','',function(){if(started)stop();else exit();});
  focus=Math.min(focus,actions.children.length-1);mark(actions,focus);tick();
}
function stop(){checkpoint();playing=false;started=false;video.pause();focus=0;show();draw();}
function toggle(){
  if(!ready)return;
  if(!video.paused){video.pause();return;}
  if(!started){
    pendingSeek=offset;applySeek();
  }
  started=true;focus=0;draw();show();
  var p=video.play();
  if(p && p.catch)p.catch(function(e){
    if(e.name!=='AbortError'){started=false;show();draw();note('Нажмите OK для запуска');}
  });
}
function applyVoice(){
  if(dash)dash.setCurrentTrack(dashTracks[voice]);
  else if(hls){
    if(hls.audioTracks.length>voice && hls.audioTrack!==voice)hls.audioTrack=voice;
  }else if(video.audioTracks){
    for(var j=0;j<video.audioTracks.length;j++)video.audioTracks[j].enabled=j===voice;
  }
}
function applyDashQuality(){
  dash.updateSettings({streaming:{abr:{autoSwitchBitrate:{video:quality<0}}}});
  if(quality>=0)dash.setQualityFor('video',heights[quality].index,true);
}
function pickQuality(){
  heights.sort(function(a,b){return b.height-a.height;});
  if(heights.length && preferredQuality!==-1){
    quality=0;
    heights.forEach(function(v,i){if(v.height===preferredQuality)quality=i;});
  }
}
function load(hlsOnly){
  var ep=episode(),token=++attempt;
  if(!collection && seasons[si].season!=null){
    el('kind').textContent='СЕРИАЛ · СЕЗОН '+seasons[si].season+' · СЕРИЯ '+ep.episode;
  }
  if(ep.item){
    document.title=el('title').textContent=ep.item.playerLabel||ep.item.title;
    el('kind').textContent=ep.item.titleFooter||'КИНОТЕАТР';
    el('cover').className='landscape';
    el('cover').src=ep.item.image||'img/aurora.jpg';
  }
  prepareRecord(ep);
  video.onloadedmetadata=null;video.onerror=null;
  started=false;ready=false;error='';clearTimeout(deadline);voices=[];heights=[];quality=-1;
  if(hls){hls.destroy();hls=null;}
  if(dash){dash.reset();dash=null;dashTracks=[];}
  video.pause();video.removeAttribute('src');video.load();
  show();draw();
  var names=(ep.audio && ep.audio.names)||[];
  function setVoices(tracks){
    voices=Array.prototype.map.call(tracks,function(t,i){return names[i]||t.label||t.name||'Дорожка '+(i+1);});
    voice=Math.max(0,voices.indexOf(preferredVoice));
  }
  if(!hlsOnly && window.dashjs && /^https:\/\//.test(ep.dash) &&
      window.MediaSource && MediaSource.isTypeSupported('audio/webm; codecs="opus"')){
    function fallback(){
      if(token!==attempt)return;
      load(true);
      note('Загружаю другой формат видео');
    }
    try{
      var d=dash=dashjs.MediaPlayer().create(),events=dashjs.MediaPlayer.events;
      deadline=setTimeout(fallback,13000);
      d.on(events.ERROR,function(evt){
        if(evt.error && [10,11,15,25,27,28,32,34].indexOf(evt.error.code)>=0)fallback();
      });
      d.on(events.STREAM_INITIALIZED,function(){
        if(token!==attempt||ready)return;
        var tracks=d.getTracksFor('audio'),rates=d.getBitrateInfoListFor('video');
        if(!tracks.length||!rates.length)return fallback();
        clearTimeout(deadline);
        dashTracks=tracks.slice().sort(function(a,b){return a.index-b.index;});
        setVoices(dashTracks);
        rates.forEach(function(v){if(v.height)heights.push({height:v.height,index:v.qualityIndex});});
        pickQuality();
        if(d.getCurrentTrackFor('audio')!==dashTracks[voice])d.setCurrentTrack(dashTracks[voice]);
        applyDashQuality();ready=true;draw();
      });
      d.initialize();
      d.updateSettings({streaming:{abr:{autoSwitchBitrate:{video:false}},
        buffer:{fastSwitchEnabled:true},
        trackSwitchMode:{audio:'alwaysReplace',video:'alwaysReplace'}}});
      d.attachView(video);d.setAutoPlay(false);d.attachSource(ep.dash);
    }catch(e){fallback();}
    return;
  }
  deadline=setTimeout(function(){if(!ready && token===attempt)fail('Время ожидания истекло');},22000);
  if(window.Hls && Hls.isSupported() && !ep.file){
    var h=hls=new Hls({autoStartLoad:false,maxBufferLength:25,enableWorker:false});
    h.on(Hls.Events.MANIFEST_PARSED,function(_,data){
      if(token!==attempt)return;
      var seen={};
      h.levels.forEach(function(level,i){
        if(!level.height||seen[level.height])return;
        seen[level.height]=true;heights.push({height:level.height,index:i});
      });
      clearTimeout(deadline);
      pickQuality();
      if(quality>=0)h.startLevel=h.loadLevel=heights[quality].index;
      var tracks=h.audioTracks.length?h.audioTracks:data.audioTracks||[];
      setVoices(names.length?Array.prototype.slice.call(tracks,0,names.length):tracks);
      ready=true;h.startLoad();applyVoice();draw();
    });
    h.on(Hls.Events.AUDIO_TRACKS_UPDATED,function(){if(ready)applyVoice();});
    h.on(Hls.Events.ERROR,function(_,e){
      if(token!==attempt||!e.fatal)return;
      fail('Ошибка воспроизведения · '+e.details);
    });
    h.attachMedia(video);h.loadSource(ep.hls);
  }else if(ep.file||video.canPlayType('application/vnd.apple.mpegurl')){
    video.onloadedmetadata=function(){
      if(token!==attempt)return;
      clearTimeout(deadline);
      setVoices(video.audioTracks||[]);if(voices.length)applyVoice();
      ready=true;draw();
    };
    video.onerror=function(){if(token===attempt && video.getAttribute('src'))fail('Телевизор не смог воспроизвести поток');};
    video.src=ep.hls;
  }else fail('Эта версия телевизора не поддерживает HLS');
}
window.addEventListener('hashchange',function(){location.reload();});
function init(){
  error='';seasons=[];si=ei=focus=0;ready=false;draw();
  if(collection)return request(collection[1],function(text){
    var page;
    try{page=JSON.parse(text);}catch(e){return fail('Не удалось прочитать список видео');}
    var episodes=[],selected=-1;
    var season=/\/s(\d+)\.json$/.exec(collection[1]);
    page.items.forEach(function(item,index){
      if(!season && index!==Number(collection[2]))return;
      var source=/^video:(https:\/\/[^\s]+\.(m3u8|webm|mp4))$/i.exec(item.action);
      if(!source)return;
      if(index===Number(collection[2]))selected=episodes.length;
      episodes.push({index:index,episode:parseInt(item.titleHeader,10)||index+1,hls:source[1],
        file:source[2]!=='m3u8',item:item});
    });
    if(selected<0)return fail('Этот формат доступен в стандартном меню MSX');
    seasons=[{season:season?season[1]:null,episodes:episodes}];ei=selected;load();
  });
  if(!filmId)return fail('Не указан фильм');
  request('data/players/'+filmId.slice(-2)+'.json?v='+Math.floor(Date.now()/600000),function(text){
    var row;
    try{row=JSON.parse(text)[filmId];}catch(e){return fail('Не удалось загрузить каталог');}
    if(row){
      var year=/\((\d{4})\)$/.exec(row[0]);
      el('title').textContent=row[0].replace(/\s*\([^()]+\)$/,'');document.title=row[0];
      var localPoster=/\/(img\/posters\/\d+\.webp)$/.exec(row[2]);
      el('cover').onerror=function(){this.onerror=null;this.src='img/aurora.jpg';};
      el('cover').src=localPoster?localPoster[1]:row[2]||'img/aurora.jpg';
      el('kind').textContent=row[1]==='series'?'СЕРИАЛ':'ФИЛЬМ'+(year?' · '+year[1]:'');
    }else el('title').textContent='Кинотеатр';
    request('https://api.datavex.ws/embed/movie/'+filmId,function(html){
      try{seasons=sources(html);}catch(e){return fail('Не удалось прочитать данные фильма');}
      if(!seasons.length)return fail('Нет доступных видео');
      var choice=WatchLog.locate(seasons,WatchLog.find(filmId));
      si=choice[0];ei=choice[1];
      load();
    });
  });
}
function seek(delta){
  if(!ready||!isFinite(video.duration))return;
  video.currentTime=Math.max(0,Math.min(video.duration,video.currentTime+delta));tick();
  note(time(video.currentTime)+' / '+time(video.duration));
}
function back(){
  if(!picker.hidden)return closePicker();
  if(started){
    if(!panel.hidden && !video.paused){panel.hidden=true;return;}
    return stop();
  }
  exit();
}
var keys={Enter:13,ArrowLeft:37,ArrowRight:39,ArrowUp:38,ArrowDown:40,Escape:27,Backspace:8,
  MediaPlayPause:10252,MediaPlay:415,MediaPause:19,MediaStop:413,GoBack:10009,' ':32};
document.addEventListener('keydown',function(e){
  var code=e.keyCode||keys[e.key];
  if([8,27,461,10009,13,32,37,38,39,40,415,19,413,10252,412,417].indexOf(code)<0)return;
  e.preventDefault();e.stopPropagation();
  if(e.repeat && [37,38,39,40,412,417].indexOf(code)<0)return;
  if([8,27,461,10009].indexOf(code)>=0)return back();
  if(!picker.hidden){
    if(code===13)return selectOption(pick);
    if(code===37)return closePicker();
    var n=options.children.length;
    pick=(pick+(code===38?-1:code===40?1:0)+n)%n;mark(options,pick);return;
  }
  if(code===413)return stop();
  if(code===415||code===19||code===10252||code===32){
    if((code===415&&!video.paused)||(code===19&&video.paused))return;
    return toggle();
  }
  if(code===412||code===417)return seek(code===412?-10:10);
  if(panel.hidden){
    if(code===37||code===39)return seek(code===37?-10:10);
    focus=0;show();draw();
    if(code===13)toggle();
    return;
  }
  show();
  if(code===13){actions.children[focus].click();return;}
  if(started && code===38){panel.hidden=true;note('←  10 с　　　 10 с  →');return;}
  if(started && code===40){focus=0;mark(actions,focus);return;}
  var count=actions.children.length;
  focus=(focus+((code===37||code===38)?-1:1)+count)%count;
  mark(actions,focus);
},true);
video.addEventListener('play',function(){draw();show();});
video.addEventListener('loadedmetadata',applySeek);
video.addEventListener('durationchange',applySeek);
video.addEventListener('playing',function(){
  if(!started)return;
  applySeek();playing=true;checkpoint();
});
video.addEventListener('seeked',function(){checkpoint();});
video.addEventListener('pause',function(){if(started){checkpoint();draw();show();}});
video.addEventListener('timeupdate',function(){
  tick();
  if(playing && !video.paused && Date.now()-lastWrite>=5000)checkpoint();
});
video.addEventListener('ended',function(){
  checkpoint(true);playing=false;stop();
  if(ei+1<seasons[si].episodes.length){ei++;load();}
});
video.onclick=function(){if(panel.hidden){show();draw();}else toggle();};
document.addEventListener('visibilitychange',function(){if(document.hidden){checkpoint();video.pause();}});
window.addEventListener('pagehide',function(){checkpoint();video.pause();});
if(window.tizen && tizen.tvinputdevice){
  ['MediaPlay','MediaPause','MediaPlayPause','MediaStop','MediaRewind','MediaFastForward'].forEach(function(k){
    try{tizen.tvinputdevice.registerKey(k);}catch(e){}
  });
}
init();
})();
