// 거래 유형 전환(새 문서 열기) 때 지도 위치·지표·패널·스크롤이 이어지는지 확인한다.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync(path.resolve(__dirname,'..','assets/dashboard.js'),'utf8');
const fn=name=>{const line=src.split('\n').find(l=>l.startsWith(`function ${name}(`));assert(line,name+' 없음');return line;};
const values={province:'all',region:'all',month:'2026-11',period:'1',area:'all'};
const moved=[];let level=9,center={lat:36,lng:127};
const ctx={RENT:false,metric:'price',insightsOpen:true,sheetState:2,tradeView:'map',tradeClosed:true,carriedView:null,window:{scrollY:420},
 $:id=>id==='mapLayer'?{classList:{contains:()=>false}}:{value:values[id]},
 map:{getCenter:()=>({getLat:()=>center.lat,getLng:()=>center.lng}),getLevel:()=>level,setLevel:v=>{level=v;moved.push('level')},setCenter:p=>{center=p;moved.push('center')}},
 kakao:{maps:{LatLng:function(lat,lng){this.lat=lat;this.lng=lng}}}};
vm.createContext(ctx);vm.runInContext(['captureView','restoreUi','applyCarriedView'].map(fn).join('\n'),ctx);
const run=code=>vm.runInContext(code,ctx);
const carry=JSON.parse(JSON.stringify(run('captureView()')));
assert.deepEqual(carry.view,{lat:36,lng:127,level:9,province:'all',region:'all'});
assert.equal(carry.scrollY,420);
// 새 문서: 기본값에서 복원
Object.assign(ctx,{RENT:true,metric:'volume',tradeView:null,tradeClosed:false,sheetState:0});level=13;center=null;ctx.carry=carry;
run('restoreUi(carry)');
assert.deepEqual([ctx.metric,ctx.tradeView,ctx.tradeClosed,ctx.sheetState],['price','map',true,2]);
values.region='11110';run('applyCarriedView()');assert.equal(moved.length,0,'다른 지역 화면에는 적용하지 않는다');
values.region='all';run('applyCarriedView()');assert.equal(level,9);assert.deepEqual([center.lat,center.lng],[36,127]);
run('applyCarriedView()');assert.equal(moved.length,2,'한 번만 적용한다');
ctx.carry={metric:'cancel'};run('restoreUi(carry)');assert.equal(ctx.metric,'volume','전월세에는 해제 지표가 없다');
assert(src.includes('JSON.stringify(captureView())'),'전환 클릭 때 화면 상태를 저장해야 한다');
assert(src.includes('const carry=takeCarry();restoreUi(carry);route();applyCarry(carry)'),'첫 렌더 전에 복원해야 한다');
console.log('PASS: deal switch carries map view, metric, panels and scroll.');
assert(!src.includes('return rentAbout()')||/^function rentAbout\(/m.test(src),'전월세 데이터 안내 함수가 있어야 한다');
console.log('PASS: rent about page renderer defined.');
