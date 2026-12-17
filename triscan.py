#!/usr/bin/env python3
"""
TriScan - Device Triangulation Scanner for Termux
No root required. Generates HTML map with device positions.
"""

import os, sys, time, json, math, sqlite3, subprocess, signal
from datetime import datetime
from collections import defaultdict

# Database
class DB:
    def __init__(s):
        s.c = sqlite3.connect("triscan.db")
        s.c.execute("CREATE TABLE IF NOT EXISTS obs(device TEXT, type TEXT, rssi INT, lat REAL, lon REAL, ts TEXT)")
        s.c.execute("CREATE TABLE IF NOT EXISTS tri(device TEXT, lat REAL, lon REAL, acc REAL, n INT, ts TEXT)")
        s.c.commit()
    def add(s, d, t, r, loc):
        s.c.execute("INSERT INTO obs VALUES(?,?,?,?,?,?)", (d,t,r,loc['lat'],loc['lon'],datetime.now().isoformat()))
        s.c.commit()
    def close(s): s.c.close()

# Math
def dist(rssi, tx=-59):
    return max(1, min(500, 10**((tx-rssi)/20)))

def hav(lat1,lon1,lat2,lon2):
    R=6371000
    lat1,lon1,lat2,lon2=map(math.radians,[lat1,lon1,lat2,lon2])
    dlat,dlon=lat2-lat1,lon2-lon1
    a=math.sin(dlat/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return R*2*math.asin(math.sqrt(a))

# Scanner
class Scan:
    def __init__(s):
        s.db,s.devs,s.last,s.st,s.go=DB(),defaultdict(list),None,0,True
        signal.signal(signal.SIGINT,lambda a,b:setattr(s,'go',False))
        
    def loc(s):
        try:
            r=subprocess.run(['termux-location','-p','gps'],capture_output=True,text=True,timeout=15)
            if r.returncode==0:
                d=json.loads(r.stdout)
                return{'lat':d['latitude'],'lon':d['longitude'],'acc':d.get('accuracy',50)}
        except:pass
        return None
        
    def moved(s,l):
        if not s.last:s.last=l;return True
        if hav(s.last['lat'],s.last['lon'],l['lat'],l['lon'])>=10:s.last=l;return True
        return False
        
    def wifi(s):
        try:
            r=subprocess.run(['termux-wifi-scaninfo'],capture_output=True,text=True,timeout=15)
            if r.returncode==0:return[{'t':'WIFI','d':a.get('bssid','?'),'r':a.get('level',-100)}for a in json.loads(r.stdout)]
        except:return[]
        
    def cell(s):
        try:
            r=subprocess.run(['termux-telephony-cellinfo'],capture_output=True,text=True,timeout=10)
            if r.returncode==0:return[{'t':'CELL','d':f"{c.get('mcc',0)}-{c.get('mnc',0)}-{c.get('ci',c.get('cid',0))}",'r':c.get('dbm',-100)}for c in json.loads(r.stdout)]
        except:return[]
        
    def calc(s):
        res=[]
        for d,obs in s.devs.items():
            if len(obs)<3:continue
            pts,rs,seen=[],[],set()
            for o in obs:
                k=(o[0],o[1])
                if k not in seen:seen.add(k);pts.append(k);rs.append(o[2])
            if len(pts)<3:continue
            ds=[dist(r)for r in rs]
            w=[1/max(1,d)for d in ds]
            tw=sum(w)
            lat=sum(p[0]*v for p,v in zip(pts,w))/tw
            lon=sum(p[1]*v for p,v in zip(pts,w))/tw
            acc=sum(ds)/len(ds)
            res.append({'d':d,'lat':lat,'lon':lon,'acc':acc,'n':len(obs)})
            s.db.c.execute("INSERT INTO tri VALUES(?,?,?,?,?,?)",(d,lat,lon,acc,len(obs),datetime.now().isoformat()))
            s.db.c.commit()
        return res
        
    def ascii_map(s,res):
        if not res:return
        print("\n  ASCII MAP:")
        print("  "+"-"*40)
        lats=[r['lat']for r in res]
        lons=[r['lon']for r in res]
        min_lat,max_lat=min(lats)-0.0001,max(lats)+0.0001
        min_lon,max_lon=min(lons)-0.0001,max(lons)+0.0001
        
        grid=[[' 'for _ in range(40)]for _ in range(10)]
        for i,r in enumerate(res):
            y=int((r['lat']-min_lat)/(max_lat-min_lat)*9)
            x=int((r['lon']-min_lon)/(max_lon-min_lon)*39)
            grid[y][x]=str((i%9)+1)
            
        for row in grid:print("  |"+"".join(row)+"|")
        print("  "+"-"*40)
        for i,r in enumerate(res[:5]):print(f"  [{i+1}] {r['d'][:20]:20} ±{r['acc']:.0f}m")
        
    def html_map(s,res):
        if not res:return
        c_lat=sum(r['lat']for r in res)/len(res)
        c_lon=sum(r['lon']for r in res)/len(res)
        
        pts=",".join([f"[{r['lat']},{r['lon']},{r['acc']},'{r['d'][:20]}']"for r in res])
        
        html=f'''<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>TriScan Map</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>#map{{height:100vh;width:100%}}body{{margin:0}}</style>
</head><body>
<div id="map"></div>
<script>
var map=L.map('map').setView([{c_lat},{c_lon}],17);
L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png').addTo(map);
var pts=[{pts}];
pts.forEach(function(p){{
L.circle([p[0],p[1]],{{radius:p[2],color:'red',fillColor:'#f03',fillOpacity:0.3}})
.addTo(map).bindPopup(p[3]+'<br>Accuracy: ±'+Math.round(p[2])+'m');
}});
</script></body></html>'''
        
        with open('triscan_map.html','w')as f:f.write(html)
        print(f"\n  [+] Map: {os.path.abspath('triscan_map.html')}")
        
    def show(s,loc,res,n):
        os.system('clear')
        print("="*60)
        print("  📡 TRISCAN - Device Triangulator")
        print("="*60)
        print(f"\n  GPS: {loc['lat']:.6f}, {loc['lon']:.6f} (±{loc['acc']}m)")
        print(f"  Scans: {n} | Devices: {len(s.devs)} | Triangulated: {len(res)}")
        if res:
            print("\n  POSITIONS:")
            for r in res[:5]:print(f"  • {r['d'][:18]:18} {r['lat']:.5f},{r['lon']:.5f} ±{r['acc']:.0f}m")
        s.asc_map(res)
        
    def run(s,i=5):
        print("[*] Starting... Walk around!\n");time.sleep(2)
        n=0
        while s.go:
            l=s.loc()
            if not l:print("No GPS");time.sleep(5);continue
            if not s.moved(l):
                s.st+=1
                if s.st>=3:print("\n[!] Move 10m to triangulate!\n");s.st=0
                time.sleep(i);continue
            s.st=0;n+=1
            for d in s.wifi()+s.cell():s.db.add(d['d'],d['t'],d['r'],l);s.devs[d['d']].append((l['lat'],l['lon'],d['r']))
            r=s.calc();s.show(l,r,n)
            if n%5==0 and r:s.html_map(r)
            time.sleep(i)
        print("\n[*] Saving...");s.db.close()
        if s.devs:
            r=s.calc();s.html_map(r)
            print(f"[*] Database: triscan.db")
            print(f"[*] Open: termux-open triscan_map.html")

if __name__=='__main__':
    Scan().run(5)
