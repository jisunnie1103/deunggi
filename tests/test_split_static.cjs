// Static split contract: summary stays small and every region lazy file reconciles.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),dataDir=path.join(root,'data');
const summary=JSON.parse(fs.readFileSync(path.join(dataDir,'summary.json')));
assert.equal(summary.schema_version,2);
assert.deepEqual(summary.deal_ymds,['202605','202606','202607','202608','202609','202610']);
assert.equal(summary.districts.length,256);
assert(fs.statSync(path.join(dataDir,'summary.json')).size<500*1024,'initial summary must stay below 500 KiB');
let detailRows=0,files=0,largest=0;
for(const district of summary.districts){
  assert(district.detail_files.length>=1,`${district.lawd_cd} needs a lazy detail file`);
  const monthlyCount=district.months.reduce((sum,m)=>sum+m.all_count,0);
  let fileRows=0;
  for(const file of district.detail_files){
    const target=path.join(dataDir,'districts',file),size=fs.statSync(target).size;
    assert(size<=3*1024*1024,`${file} exceeded 3 MiB`);
    const payload=JSON.parse(fs.readFileSync(target));
    assert.equal(payload.lawd_cd,district.lawd_cd);
    fileRows+=payload.trades.length;files++;largest=Math.max(largest,size);
  }
  assert.equal(fileRows,monthlyCount,`${district.lawd_cd} detail rows must reconcile`);
  detailRows+=fileRows;
}
assert.equal(detailRows,summary.count);
const dashboard=fs.readFileSync(path.join(root,'assets/dashboard.js'),'utf8');
assert(dashboard.includes("fetch('data/summary.json'"));
assert(dashboard.includes('ensureDistrict(code)'));
assert(dashboard.includes('data/districts/${file}'));
console.log(`PASS: ${files} lazy district files reconcile ${detailRows} rows; largest ${largest} bytes; summary ${fs.statSync(path.join(dataDir,'summary.json')).size} bytes.`);
