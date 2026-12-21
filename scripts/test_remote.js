const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../remote.js'), 'utf8');
const ctx = {};
vm.runInNewContext(source.split('(function(){')[0], ctx);
const ep = {episode:'1',hls:'https://example.org/1.m3u8'};
const seasons = [{season:2,episodes:[ep]}, {season:1,episodes:[ep,{blocked:true,hls:ep.hls}]},
                 {season:3,blocked:true,episodes:[ep]}];
const result = ctx.sources('seasons: ' + JSON.stringify(seasons));
assert.equal(result.length, 2);
assert.equal(result[0].season, 1);
assert.equal(result[0].episodes.length, 1);
assert.equal(ctx.sources('hls: "javascript:alert(1)"').length,0);
const film = ctx.sources('source: {\n hls: "https://example.org/1.m3u8",\n dash: "https://example.org/1.mpd",\n audio: {"names":["A","B"]},\n}');
assert.equal(film[0].episodes[0].audio.names[1], 'B');
assert.equal(film[0].episodes[0].dash,'https://example.org/1.mpd');
console.log('Media metadata tests passed');

let stored;
ctx.localStorage = {
  getItem() { return stored; },
  setItem(key, value) { stored = value; }
};
const watchSource = fs.readFileSync(path.join(__dirname, '../watch.js'), 'utf8');
vm.runInNewContext(watchSource, ctx);
const log = ctx.WatchLog;
const row = {route:'42', title:'Сериал', season:'2', episode:'1', pos:3723, duration:4100, voice:'A'};
assert.equal(log.save(row), true);
assert.equal(log.save({route:'data/mama-v-16/s1.json/0',title:'Шоу',pos:35}), true);
assert.equal(log.save({...row, pos:3724}), true);
assert.equal(log.all().length, 2);
assert.equal(log.clock(log.all()[0].pos), '1:02:04');
assert.equal(log.find('42').voice, 'A');
assert.deepEqual(Array.from(log.locate(result,log.find('42'))), [1,0]);
assert.deepEqual(Array.from(log.locate(result,{season:9,episode:1})), [0,0]);
assert.equal(log.save({...row,route:'https://example.org/1.m3u8'}), false);
for(let i=100;i<201;i++) log.save({...row,route:String(i)});
assert.equal(log.all().length,100);
assert.equal(log.find('42'),null);
stored='not JSON';
assert.equal(log.all().length,0);
assert.equal(log.save(row),true);
ctx.localStorage.setItem=()=>{throw Error('Storage disabled');};
assert.equal(log.save(row),false);
assert.equal(log.available(),false);
console.log('Watch history tests passed');
