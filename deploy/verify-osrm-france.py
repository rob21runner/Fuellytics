"""Probe real round trips across the national graph; no end-user coordinates."""
import json
import math
import time
from urllib.error import URLError
from urllib.request import urlopen

base='http://127.0.0.1:55000'
# A national mmap graph can need a moment before accepting connections.
for attempt in range(30):
    try:
        with urlopen(base+'/nearest/v1/driving/5.28,43.54?number=1',timeout=5) as response:
            assert json.load(response)['code']=='Ok'
        break
    except (URLError, TimeoutError):
        if attempt==29:
            raise
        time.sleep(2)
cases={
 'Ventabren':[(5.28,43.54),(5.2747875,43.5428076)],
 'Paris':[(2.3522,48.8566),(2.2945,48.8584)],
 'Lille':[(3.0573,50.6292),(3.0698,50.6366)],
 'Brest':[(-4.4861,48.3904),(-4.4734,48.4021)],
 'Biarritz':[(-1.5586,43.4832),(-1.5358,43.4839)],
 'Strasbourg':[(7.7521,48.5734),(7.7685,48.5803)],
 'Lyon':[(4.8357,45.764),(4.8498,45.7485)],
 'Bastia':[(9.4509,42.6973),(9.4473,42.6904)],
 'Ajaccio':[(8.7386,41.9192),(8.7507,41.9369)],
 'Paris-Marseille':[(2.3522,48.8566),(5.3698,43.2965)],
 'Brest-Strasbourg':[(-4.4861,48.3904),(7.7521,48.5734)],
}
results=[]
for city,(a,b) in cases.items():
    points=';'.join(f'{x},{y}' for x,y in [a,b,a])
    start=time.perf_counter()
    with urlopen(base+'/route/v1/driving/'+points+'?overview=false&steps=false&radiuses=300;300;300',timeout=30) as response:data=json.load(response)
    assert data['code']=='Ok',(city,data.get('code'))
    route=data['routes'][0]
    assert len(route['legs'])==2
    assert all(math.isfinite(route[key]) and route[key]>0 for key in ['distance','duration'])
    results.append({'city':city,'round_trip_km':round(route['distance']/1000,3),'minutes':round(route['duration']/60,2),'latency_ms':round((time.perf_counter()-start)*1000,2)})
print(json.dumps({'provider':'osrm','coverage':'France metropolitan + Corsica','routes':results}))
