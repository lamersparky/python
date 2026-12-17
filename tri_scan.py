#!/usr/bin/env python3
import os, sys, time, json, math, sqlite3, signal, subprocess
from datetime import datetime
from collections import defaultdict

class DB:
    def __init__(self, path="tri.db"):
        self.conn = sqlite3.connect(path)
        self.c = self.conn.cursor()
        self.c.execute("CREATE TABLE IF NOT EXISTS obs (id INTEGER PRIMARY KEY, dev TEXT, typ TEXT, rssi INT, lat REAL, lon REAL, acc REAL, ts TEXT)")
        self.c.execute("CREATE TABLE IF NOT EXISTS tri (id INTEGER PRIMARY KEY, dev TEXT, lat REAL, lon REAL, acc REAL, n INT, ts TEXT)")
        self.conn.commit()
    def add(self, o):
        self.c.execute("INSERT INTO obs VALUES (null,?,?,?,?,?,?,?)", (o['d'],o.get('t'),o['r'],o['l']['a'],o['l']['o'],o['l'].get('c',50),o['s']))
        self.conn.commit()
    def close(self): self.conn.close()

class Tri:
    def d(self,r,t=-59):
        return max(0.5,min(10**((t-r)/20),500))
    def calc(self,ls,rs):
        if len(ls)<3:return None
        ds=[self.d(r)for r in rs]
        w=[1/max(0.1,d)for d in ds]
        tw=sum(w)
        return(sum(l[0]*v for l,v in zip(ls,w))/tw,sum(l[1]*v for l,v in zip(ls,w))/tw,sum(ds)/len(ds)*0.5)

class Scan:
    def __init__(s):
        s.db,s.tri,s.devs,s.last,s.st,s.go=DB(),Tri(),defaultdict(list),None,0,False
        signal.signal(signal.SIGINT,lambda a,b:setattr(s,'go',False))
    def cl(s):os.system('clear')
    def loc(s):
        try:
            r=subprocess.run(['termux-location','-p','gps'],capture_output=True,text=True,timeout=15)
            if r.returncode==0:
                d=json.loads(r.stdout)
                return{'a':d['latitude'],'o':d['longitude'],'c':d.get('accuracy',50),'s':datetime.now().isoformat()}
        except:pass
        if os.path.exists('.loc'):
            p=open('.loc').read().strip().split(',')
            return{'a':float(p[0]),'o':float(p[1]),'c':float(p[2])if len(p)>2 else 10,'s':datetime.now().isoformat()}
        return None
    def moved(s,l):
        if not s.last:s.last=l;return True
        R=6371000
        lat1,lon1,lat2,lon2=map(math.radians,[s.last['a'],s.last['o'],l['a'],l['o']])
        dst=2*R*math.asin(math.sqrt(math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2))
        if dst>=8:s.last=l;return True
        return False
    def wifi(s):
        try:
            r=subprocess.run(['termux-wifi-scaninfo'],capture_output=True,text=True,timeout=15)
            if r.returncode==0:return[{'t':'wifi','d':a.get('bssid','?'),'n':a.get('ssid','?'),'r':a.get('level',-100)}for a in json.loads(r.stdout)]
        except:return[]
    def cell(s):
        try:
            r=subprocess.run(['termux-telephony-cellinfo'],capture_output=True,text=True,timeout=10)
            if r.returncode==0:return[{'t':'cell','d':f"{c.get('mcc',0)}-{c.get('mnc',0)}-{c.get('ci',c.get('cid',0))}",'r':c.get('dbm',-100)}for c in json.loads(r.stdout)]
        except:return[]
    def triangulate(s):
        res=[]
        for d,obs in s.devs.items():
            if len(obs)<3:continue
            ls,rs,seen=[],[],set()
            for o in obs:
                k=(o['l']['a'],o['l']['o'])
                if k not in seen:seen.add(k);ls.append(k);rs.append(o['r'])
            if len(ls)>=3:
                e=s.tri.calc(ls,rs)
                if e:res.append({'d':d,'a':e[0],'o':e[1],'c':e[2],'n':len(obs),'s':datetime.now().isoformat()})
        return res
    def show(s,l,tr,n,nd):
        s.cl()
        print("="*60)
        print("  TRI-SCAN v2.0 (No Root)")
        print("="*60)
        print(f"\n  GPS: {l['a']:.6f}, {l['o']:.6f} (acc: {l['c']}m)")
        print(f"\n  Scans: {n} | Devices: {nd} | Triangulated: {len(tr)}")
        if tr:
            print("\n  DEVICE LOCATIONS:")
            for t in tr[:5]:
                print(f"  {t['d'][:20]:20} {t['a']:.6f}, {t['o']:.6f} (+-{t['c']:.0f}m)")
        print("\n"+"="*60)
        print("  Ctrl+C to stop | Move 8m+ to triangulate")
        print("="*60)
    def run(s,i=5):
        print("[*] Starting... (Need Termux:API app)\n")
        time.sleep(1)
        s.go=True
        n=0
        while s.go:
            l=s.loc()
            if not l:
                print("No GPS. Enable location services.")
                time.sleep(5)
                continue
            if not s.moved(l):
                s.st+=1
                if s.st>=3:
                    print("\n[!] Hey! Move to different locations to triangulate!\n")
                    s.st=0
                time.sleep(i)
                continue
            s.st=0
            n+=1
            for d in s.wifi()+s.cell():
                o={'d':d['d'],'t':d['t'],'r':d['r'],'l':l,'s':datetime.now().isoformat()}
                s.db.add(o)
                s.devs[d['d']].append({'d':d['d'],'r':d['r'],'l':l})
            tr=s.triangulate()
            s.show(l,tr,n,len(s.devs))
            time.sleep(i)
        print("\n[*] Data saved to tri.db")
        s.db.close()

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('-i',type=int,default=5)
    p.add_argument('--mock',action='store_true')
    a=p.parse_args()
    if a.mock:
        open('.loc','w').write('37.7749,-122.4194,10')
        print('[*] Mock GPS: 37.7749, -122.4194')
    Scan().run(a.i)
