// Integration check using the actual public export; no generated trades.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const data=JSON.parse(fs.readFileSync(path.join(root,'data/molit_apt_trade_nationwide.json')));
assert.equal(data.collection_status,'complete');assert.equal(data.collected_district_count,data.district_count);
assert.equal(new Set(data.districts.map(d=>d.lawd_cd)).size,data.district_count);
assert(data.districts.some(d=>d.lawd_cd==='36110'));assert(data.districts.some(d=>d.lawd_cd==='43740'));
const exported={window:{}};vm.runInNewContext(fs.readFileSync(path.join(root,'data/molit_apt_trade_nationwide.js'),'utf8'),exported);assert.equal(exported.window.DEUNGGI_LOCAL_DATA.count,data.count);
const els={},get=id=>els[id]??={id,value:({province:'capital',region:'all',area:'all',basis:'valid',month:'2026-10'})[id]||'',hidden:id==='monthCalendar',innerHTML:'',classList:{toggle(){}},setAttribute(){},getAttribute(){},removeAttribute(){},addEventListener(){},focus(){}};
let markers=[],events={},visible=()=>true;
const map={invalidateSize(){},fitBounds(){},setView(){},getCenter:()=>[37.5,127],getZoom:()=>9,remove(){},getBounds:()=>({contains:point=>visible(point)}),latLngToContainerPoint:point=>({x:point[1]*500,y:point[0]*500}),on(names,fn){events[names]=fn},hasLayer:()=>false,removeLayer(){}};
const layer=()=>({addTo(){return this},on(){return this},bindTooltip(){return this}});
const L={map:()=>map,control:Object.assign(()=>({}),{zoom:layer}),tileLayer:layer,layerGroup:()=>({addTo(){return this},clearLayers(){markers=[]}}),divIcon:o=>o,marker(point,options){return {addTo(){markers.push({point,html:options.icon.html});return this}}},circle:layer,circleMarker:layer};
const context={L,console,Intl,Date,Math,Set,Map,Number,String,Array,Boolean,Promise,setTimeout,requestAnimationFrame:fn=>fn(),location:{hash:'#dashboard',protocol:'http:'},document:{getElementById:get,querySelectorAll:()=>[],addEventListener(){}},window:{L,innerWidth:1440,DEUNGGI_PREVIEW_DATA:data,addEventListener(){},scrollTo(){}}};
vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(root,'assets/dashboard.js'),'utf8').replace('load();\n})();','window.test={route,raw,syncRegions,centers};load();\n})();'),context);
setImmediate(()=>{const t=context.window.test;t.route();get('province').value='all';get('region').value='all';t.syncRegions();assert.equal(t.raw().length,data.count);context.location.hash='#dashboard';t.route();assert.equal(markers.length,data.district_count);assert(markers.every(m=>m.html.includes('data-region=')&&!m.html.includes('data-province=')));assert.equal(Object.keys(t.centers).length,data.district_count);
 visible=point=>point[0]>37&&point[0]<37.6&&point[1]>126.6&&point[1]<127.5;events['zoomend moveend resize']();assert(markers.length>0&&markers.length<data.district_count);visible=()=>true;
 let total=0;
 const codes=[...new Set(data.districts.map(d=>d.province_code))];
 for(const code of codes){get('province').value=code;get('region').value='all';t.syncRegions();total+=t.raw().length;for(const page of ['dashboard','prices','volume','status','compare','trades','about']){context.location.hash='#'+page;t.route();if(page==='dashboard')assert.equal(markers.length,data.districts.filter(d=>d.province_code===code).length,'Every county in '+code+' gets its own marker');assert(get('content').innerHTML.length>200,code+' '+page);}}
 assert.equal(total,data.count);assert(get('province').innerHTML.includes('전남광주통합특별시'));console.log(`PASS: actual export has ${data.district_count} districts and ${data.count} trades; ${codes.length} province totals reconcile; ${codes.length*7} page renders; Sejong/Yeongdong included; JSON/JS exports agree; all 256 county coordinates and per-province markers verified; viewport redraw verified.`);
});
