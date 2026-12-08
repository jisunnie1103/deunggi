"""Print offline complex-coordinate cache coverage without calling APIs."""
import json
from collections import Counter, defaultdict
from pathlib import Path
from collector.build_complex_coordinates import SOURCE, CACHE, make_complexes
source=json.loads(SOURCE.read_text(encoding='utf-8'))
cache=json.loads(CACHE.read_text(encoding='utf-8'))
complexes=make_complexes(source)
by=defaultdict(Counter)
for key, item in complexes.items():
    by[item['province']][cache.get(key,{}).get('status','pending')]+=1
status=Counter(cache.get(key,{}).get('status','pending') for key in complexes)
print(json.dumps({'complex_count':len(complexes),'status':dict(status),'by_province':{name:dict(counts) for name,counts in sorted(by.items())}},ensure_ascii=False,indent=2))
