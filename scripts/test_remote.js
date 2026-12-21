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
