// Integration check for the real six-month public exports.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const stem='molit_apt_trade_nationwide_202605_202610';
const data=JSON.parse(fs.readFileSync(path.join(root,'data',stem+'.json')));
const context={window:{}};
vm.runInNewContext(fs.readFileSync(path.join(root,'data',stem+'.js'),'utf8'),context);
assert.deepEqual(JSON.parse(JSON.stringify(context.window.DEUNGGI_LOCAL_DATA)),data);
assert.equal(data.collection_status,'complete');
assert.equal(data.district_count,256);
assert.equal(data.collected_district_count,256);
assert.equal(data.count,252157);
assert.equal(data.duplicate_rows_removed,2229);
assert.equal(new Set(data.districts.map(d=>d.lawd_cd)).size,256);
const rows=data.districts.flatMap(d=>d.trades);
assert.equal(rows.length,data.count);
assert(rows.every(r=>'cancellation_date' in r && 'cancellation_type' in r));
// registry dates must survive parsing (MOLIT sends 'YY.MM.DD'); an all-empty column means the parser regressed
assert(rows.filter(r=>r.registry_date).length>rows.length*0.5);
assert(rows.filter(r=>r.cancellation_type&&r.cancellation_type!=='N').every(r=>r.cancellation_date));
console.log(`PASS: six-month JSON/JS exports agree; ${data.district_count} districts, ${data.count} deduplicated rows, cancellation fields preserved.`);
