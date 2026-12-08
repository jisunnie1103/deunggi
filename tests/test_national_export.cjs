// Integration check using the actual public export; no generated trades.
// 2026-12-08: 시·군·구 대표점 Leaflet 마커 UI 검사는 단지 단위 Kakao 지도(complex map)로 바뀌어 제거함. 지도 UI는 test_dashboard.cjs가 검사함.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const data=JSON.parse(fs.readFileSync(path.join(root,'data/molit_apt_trade_nationwide.json')));
assert.equal(data.collection_status,'complete');assert.equal(data.collected_district_count,data.district_count);
assert.equal(new Set(data.districts.map(d=>d.lawd_cd)).size,data.district_count);
assert(data.districts.some(d=>d.lawd_cd==='36110'));assert(data.districts.some(d=>d.lawd_cd==='43740'));
const exported={window:{}};vm.runInNewContext(fs.readFileSync(path.join(root,'data/molit_apt_trade_nationwide.js'),'utf8'),exported);assert.equal(exported.window.DEUNGGI_LOCAL_DATA.count,data.count);
console.log(`PASS: nationwide export complete; ${data.district_count} districts, ${data.count} rows, JSON/JS counts agree.`);
