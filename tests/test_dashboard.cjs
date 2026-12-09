// Static UI contract for the Kakao Maps complex-marker integration.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const index=fs.readFileSync(path.join(root,'index.html'),'utf8');
const dashboard=fs.readFileSync(path.join(root,'assets/dashboard.js'),'utf8');
const loader=fs.readFileSync(path.join(root,'assets/kakao-loader.js'),'utf8');
assert(index.includes('config.js'),'GitHub Pages must load the static public config');
assert(index.includes('assets/kakao-loader.js'),'Kakao SDK loader must be included');
assert(!index.includes('leaflet'),'Leaflet must not remain in the page shell');
assert(loader.includes('libraries=clusterer'),'Kakao clusterer library must be requested');
assert(dashboard.includes('new kakao.maps.MarkerClusterer'),'complex markers must be clustered');
assert(dashboard.includes('ensureComplexes(code)'),'region view must lazily load its complex file');
assert(dashboard.includes('latest_trade_price'),'complex info window must include latest price');
assert(dashboard.includes('data-apt='),'complex info window must link to trades');
assert(!dashboard.includes('L.map('),'Leaflet map construction must be removed');
assert(!/data-page="compare"[^>]*hidden/.test(index),'region compare menu must be visible');
assert(dashboard.includes('function compareAB()')&&dashboard.includes('data-cmp-swap'),'compare page must be A vs B with swap');
assert(dashboard.includes('const HIDDEN_PAGES=[]'),'compare page must not redirect to dashboard');
console.log('PASS: Kakao SDK public config, clusterer, lazy complex files, info-window trade link, Leaflet removal, and region A-vs-B compare verified.');
