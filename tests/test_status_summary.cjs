// data/status.json(등기·해제 화면 사전 집계)이 summary.json 과 맞는지 확인한다.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const data=path.resolve(__dirname,'..','data');
const summary=JSON.parse(fs.readFileSync(path.join(data,'summary.json'))),status=JSON.parse(fs.readFileSync(path.join(data,'status.json')));
assert.equal(status.collected_at,summary.collected_at,'status.json must be rebuilt together with summary.json');
assert.deepEqual(status.deal_ymds,summary.deal_ymds);
for(const m of summary.national){
  const n=status.cancels.filter(r=>r[3].slice(0,7).replace('-','')===m.month).length;
  assert.equal(n,m.cancel_count,`${m.month} cancel count reconciles`);
}
for(const r of status.cancels)assert(status.complex_totals[`${r[0]}|${r[1]}|${r[2]}`]?.[r[3].slice(0,7).replace('-','')]?.some(n=>n>0),'sample size present');
console.log(`PASS: status.json reconciles ${status.cancels.length} cancellations with summary.json.`);
