// Device-local history. Never store playback URLs or temporary source credentials.
var WatchLog=(function(){
  'use strict';
  var key='cinema.watch.v1',limit=100,available=true;
  function valid(route){
    return /^(?:\d{1,10}|data\/[\w-]+\/(?:[a-f0-9]{20}\/)?\w+\.json\/\d+)$/.test(route);
  }
  function all(){
    try{
      var rows=JSON.parse(localStorage.getItem(key)||'[]');
      return Array.isArray(rows)?rows.filter(function(r){
        return r && valid(r.route) && typeof r.title==='string' && isFinite(r.pos) && r.pos>=0;
      }):[];
    }catch(e){available=false;return [];}
  }
  function find(route,rows){
    rows=rows||all();
    for(var i=0;i<rows.length;i++)if(rows[i].route===route)return rows[i];
    return null;
  }
  function save(row){
    if(!valid(row.route))return false;
    var rows=all().filter(function(old){return old.route!==row.route;});
    rows.unshift(row);
    try{localStorage.setItem(key,JSON.stringify(rows.slice(0,limit)));available=true;}
    catch(e){available=false;}
    return available;
  }
  function clock(t){
    t=Math.floor(isFinite(t)?t:0);
    function pad(n){return (n<10?'0':'')+n;}
    return (t>=3600?Math.floor(t/3600)+':':'')+pad(Math.floor(t/60)%60)+':'+pad(t%60);
  }
  function locate(seasons,row){
    if(!row)return [0,0];
    for(var i=0;i<seasons.length;i++){
      if(String(seasons[i].season)!==String(row.season))continue;
      for(var j=0;j<seasons[i].episodes.length;j++){
        if(String(seasons[i].episodes[j].episode)===String(row.episode))return [i,j];
      }
    }
    return [0,0];
  }
  return {all:all,find:find,save:save,clock:clock,locate:locate,available:function(){return available;}};
})();
