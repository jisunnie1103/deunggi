// Integration check for the real six-month public exports.
// 행 수는 해제·정정 때문에 수집할 때마다 달라진다. 고정 숫자 대신 무결성(합계 일치, 0 초과, 전 지역 완료, 급감 없음)만 확인한다.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
// 기간(파일명)은 발행된 summary.json 에서 읽는다. 월이 바뀌어도 테스트를 고칠 필요가 없다.
const summary=JSON.parse(fs.readFileSync(path.join(root,'data','summary.json')));
const months=summary.deal_ymds;
const stem=`molit_apt_trade_nationwide_${months[0]}_${months[months.length-1]}`;
const data=JSON.parse(fs.readFileSync(path.join(root,'data',stem+'.json')));
const context={window:{}};
vm.runInNewContext(fs.readFileSync(path.join(root,'data',stem+'.js'),'utf8'),context);
assert.deepEqual(JSON.parse(JSON.stringify(context.window.DEUNGGI_LOCAL_DATA)),data);
assert.equal(data.collection_status,'complete');
assert(data.district_count>0,'district count must be positive');
assert.equal(data.collected_district_count,data.district_count,'every expected district collected');
assert.equal(new Set(data.districts.map(d=>d.lawd_cd)).size,data.district_count);
assert(data.districts.every(d=>d.collection_status==='complete'),'every district must be complete');
assert(Number.isInteger(data.count)&&data.count>0,'row count must be a positive integer');
assert(Number.isInteger(data.duplicate_rows_removed)&&data.duplicate_rows_removed>=0);
const rows=data.districts.flatMap(d=>d.trades);
assert.equal(rows.length,data.count);
// summary.json(방금 만든 정적 파일)과 원본이 서로 맞아야 한다.
assert.equal(summary.count,data.count,'summary.json total equals raw export total');
assert.equal(summary.district_count,data.district_count);
assert.equal(summary.national.reduce((n,m)=>n+m.all_count,0),data.count,'national monthly totals sum to raw total');
// 직전 커밋 발행본(HEAD)과 같은 기간이면 20% 이상 급감을 수집 누락으로 보고 실패시킨다. git 이력이 없으면 건너뛴다.
try{
  const prev=JSON.parse(require('node:child_process').execFileSync('git',['show','HEAD:data/summary.json'],{cwd:root,maxBuffer:64*1024*1024,stdio:['ignore','pipe','ignore']}));
  if(JSON.stringify(prev.deal_ymds)===JSON.stringify(summary.deal_ymds)&&prev.count>0){
    assert(data.count>=prev.count*0.8,`row count dropped from ${prev.count} to ${data.count} (>=20% drop)`);
    assert(data.district_count>=prev.district_count,'district count must not shrink');
  }
}catch(e){if(e.code==='ERR_ASSERTION')throw e;}
assert(rows.every(r=>'cancellation_date' in r && 'cancellation_type' in r));
// registry dates must survive parsing (MOLIT sends 'YY.MM.DD'); an all-empty column means the parser regressed
assert(rows.filter(r=>r.registry_date).length>rows.length*0.5);
assert(rows.filter(r=>r.cancellation_type&&r.cancellation_type!=='N').every(r=>r.cancellation_date));
console.log(`PASS: six-month JSON/JS exports agree; ${data.district_count} districts, ${data.count} deduplicated rows, cancellation fields preserved.`);
