#!/usr/bin/env python3
"""
TriangulateScan - Self-Extracting Setup (No Root)
Run this once: python setup_tri_scan.py
"""

import os
import zipfile
import io

# All files encoded as strings
FILES = {
    "tri_scan.py": '''#!/usr/bin/env python3
"""
TriangulateScan v2.0 - No Root Version
WiFi/BLE/Cell Scanner with Triangulation for Termux
"""

import os
import sys
import time
import json
import math
import sqlite3
import signal
import subprocess
from datetime import datetime
from collections import defaultdict

# Database handler
class TriangulationDB:
    def __init__(self, db_path="triangulation.db"):
        self.conn = sqlite3.connect(db_path)
        self.cursor = self.conn.cursor()
        self._init_tables()
        
    def _init_tables(self):
        self.cursor.execute(\\'\\'\\'
            CREATE TABLE IF NOT EXISTS observations (
                id INTEGER PRIMARY KEY,
                device_id TEXT,
                device_type TEXT,
                rssi INTEGER,
                latitude REAL,
                longitude REAL,
                accuracy REAL,
                timestamp TEXT,
                metadata TEXT
            )
        \\'\\'\\')
        self.cursor.execute(\\'\\'\\'
            CREATE TABLE IF NOT EXISTS triangulations (
                id INTEGER PRIMARY KEY,
                device_id TEXT,
                latitude REAL,
                longitude REAL,
                accuracy REAL,
                observation_count INTEGER,
                calculated_at TEXT
            )
        \\'\\'\\')
        self.conn.commit()
        
    def add_observation(self, obs):
        self.cursor.execute(\\'\\'\\'
            INSERT INTO observations 
            (device_id, device_type, rssi, latitude, longitude, accuracy, timestamp, metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        \\'\\'\\', (
            obs[\\'device_id\\'], obs.get(\\'device_type\\'), obs.get(\\'rssi\\'),
            obs[\\'location\\'][\\'lat\\'], obs[\\'location\\'][\\'lon\\'],
            obs[\\'location\\'].get(\\'acc\\', 50), obs[\\'timestamp\\'],
            json.dumps(obs.get(\\'metadata\\', {}))
        ))
        self.conn.commit()
        
    def add_triangulation(self, result):
        self.cursor.execute(\\'\\'\\'
            INSERT INTO triangulations 
            (device_id, latitude, longitude, accuracy, observation_count, calculated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        \\'\\'\\', (
            result[\\'device_id\\'], result[\\'latitude\\'], result[\\'longitude\\'],
            result[\\'accuracy\\'], result[\\'observation_count\\'], result[\\'calculated_at\\']
        ))
        self.conn.commit()
        
    def close(self):
        self.conn.close()

class Triangulator:
    def rssi_to_distance(self, rssi, tx_power=-59):
        if rssi >= 0:
            return 1.0
        n = 2.0
        distance = 10 ** ((tx_power - rssi) / (10 * n))
        return max(0.5, min(distance, 500))
        
    def haversine(self, lat1, lon1, lat2, lon2):
        R = 6371000
        lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
        return R * 2 * math.asin(math.sqrt(a))
        
    def triangulate(self, locations, signals):
        if len(locations) < 3:
            return None
        distances = [self.rssi_to_distance(rssi) for rssi in signals]
        weights = [1.0 / max(0.1, d) for d in distances]
        total = sum(weights)
        weights = [w / total for w in weights]
        lat = sum(l[0] * w for l, w in zip(locations, weights))
        lon = sum(l[1] * w for l, w in zip(locations, weights))
        accuracy = sum(distances) / len(distances) * 0.5
        return (lat, lon, accuracy)

class GPSFilter:
    def __init__(self, min_distance=8.0):
        self.min_distance = min_distance
        self.last = None
        
    def should_update(self, loc):
        if self.last is None:
            self.last = loc
            return True
        R = 6371000
        lat1, lon1 = map(math.radians, [self.last[\\'lat\\'], self.last[\\'lon\\']])
        lat2, lon2 = map(math.radians, [loc[\\'lat\\'], loc[\\'lon\\']])
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
        dist = R * 2 * math.asin(math.sqrt(a))
        if dist >= self.min_distance:
            self.last = loc
            return True
        return False

class TriangulateScanner:
    def __init__(self):
        self.db = TriangulationDB()
        self.triangulator = Triangulator()
        self.gps_filter = GPSFilter()
        self.devices = defaultdict(list)
        self.running = False
        self.current_loc = None
        self.last_displayed = None
        self.scan_count = 0
        self.devices_found = set()
        self.stationary_count = 0
        signal.signal(signal.SIGINT, self._signal_handler)
        
        # Setup log
        self.log_file = "tri_scan.log"
        with open(self.log_file, "a") as f:
            f.write(f"\\\\n=== Session started {datetime.now()} ===\\\\n")
            
    def _signal_handler(self, s, f):
        print("\\\\n[!] Stopping...")
        self.running = False
        
    def clear(self):
        os.system(\\'clear\\')
        
    def log(self, msg):
        with open(self.log_file, "a") as f:
            f.write(f"{datetime.now()} - {msg}\\\\n")
            
    def get_location(self):
        """Get GPS via Termux API - NO ROOT needed"""
        try:
            result = subprocess.run(
                [\\'termux-location\\', \\'-p\\', \\'gps\\'],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0:
                data = json.loads(result.stdout)
                return {
                    \\'lat\\': data.get(\\'latitude\\'),
                    \\'lon\\': data.get(\\'longitude\\'),
                    \\'alt\\': data.get(\\'altitude\\', 0),
                    \\'acc\\': data.get(\\'accuracy\\', 50),
                    \\'ts\\': datetime.now().isoformat()
                }
        except:
            pass
            
        # Fallback: manual input file
        if os.path.exists(\\'.location\\'):
            with open(\\'.location\\', \\'r\\') as f:
                line = f.read().strip()
                if line:
                    parts = line.split(\\',\\')
                    return {
                        \\'lat\\': float(parts[0]),
                        \\'lon\\': float(parts[1]) if len(parts) > 1 else 0,
                        \\'acc\\': float(parts[2]) if len(parts) > 2 else 10,
                        \\'ts\\': datetime.now().isoformat()
                    }
        return None
        
    def scan_wifi(self):
        """WiFi scan via Termux API - NO ROOT needed"""
        devices = []
        try:
            result = subprocess.run(
                [\\'termux-wifi-scaninfo\\'],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0:
                for ap in json.loads(result.stdout):
                    devices.append({
                        \\'type\\': \\'wifi\\',
                        \\'id\\': ap.get(\\'bssid\\', \\'unknown\\'),
                        \\'name\\': ap.get(\\'ssid\\', \\'hidden\\'),
                        \\'rssi\\': ap.get(\\'level\\', -100)
                    })
        except Exception as e:
            pass
        return devices
        
    def scan_cell(self):
        """Cell tower scan - NO ROOT needed"""
        devices = []
        try:
            result = subprocess.run(
                [\\'termux-telephony-cellinfo\\'],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                for cell in json.loads(result.stdout):
                    devices.append({
                        \\'type\\': \\'cell\\',
                        \\'id\\': f"{cell.get(\\'mcc\\',0)}-{cell.get(\\'mnc\\',0)}-{cell.get(\\'ci\\',cell.get(\\'cid\\',0))}",
                        \\'rssi\\': cell.get(\\'dbm\\', -100),
                        \\'tech\\': cell.get(\\'type\\', \\'unknown\\')
                    })
        except:
            pass
        return devices
        
    def scan_ble(self):
        """BLE via termux-api if available"""
        devices = []
        # Note: BLE scanning without root is limited on Android
        # This attempts to use available methods
        return devices
        
    def calculate_triangulations(self):
        results = []
        for dev_id, observations in self.devices.items():
            if len(observations) < 3:
                continue
            locs = []
            sigs = []
            seen = set()
            for obs in observations:
                key = (obs[\\'location\\'][\\'lat\\'], obs[\\'location\\'][\\'lon\\'])
                if key not in seen:
                    seen.add(key)
                    locs.append((obs[\\'location\\'][\\'lat\\'], obs[\\'location\\'][\\'lon\\']))
                    sigs.append(obs[\\'rssi\\'])
            if len(locs) >= 3:
                est = self.triangulator.triangulate(locs, sigs)
                if est:
                    result = {
                        \\'device_id\\': dev_id,
                        \\'latitude\\': est[0],
                        \\'longitude\\': est[1],
                        \\'accuracy\\': est[2],
                        \\'observation_count\\': len(observations),
                        \\'calculated_at\\': datetime.now().isoformat()
                    }
                    self.db.add_triangulation(result)
                    results.append(result)
        return results
        
    def display(self, triangulations):
        self.clear()
        print("=" * 60)
        print("  📡 TRIANGULATE SCANNER v2.0 (No Root)")
        print("=" * 60)
        
        if self.current_loc:
            print(f"\\\\n  📍 Position: {self.current_loc[\\'lat\\']:.6f}, {self.current_loc[\\'lon\\']:.6f}")
            print(f"     Accuracy: ±{self.current_loc.get(\\'acc\\', \\'?\\')}m")
        else:
            print("\\\\n  ⚠️  No GPS fix - waiting...")
            
        print(f"\\\\n  📊 Scans: {self.scan_count} | Devices: {len(self.devices_found)} | Triangulated: {len(triangulations)}")
        
        if triangulations:
            print("\\\\n  🎯 TRIANGULATED DEVICES:")
            print("  " + "-" * 56)
            for t in triangulations[:5]:
                print(f"  • {t[\\'device_id\\'][:20]:<20}")
                print(f"    📍 {t[\\'latitude\\']:.6f}, {t[\\'longitude\\']:.6f} (±{t[\\'accuracy\\']:.0f}m)")
                print(f"    Based on {t[\\'observation_count\\']} observations")
                
        print("\\\\n" + "=" * 60)
        print("  Ctrl+C to stop | Move 8m+ to triangulate")
        print("=" * 60)
        
    def run(self, interval=5):
        print("[*] Triangulate Scanner Starting...")
        print("[*] NO ROOT required - using Termux API")
        print("[*] Make sure you have:")
        print("    • Termux:API app installed")
        print("    • Location services enabled")
        print("[*] Walk around to collect triangulation data\\\\n")
        
        time.sleep(2)
        self.running = True
        
        while self.running:
            try:
                loc = self.get_location()
                if not loc:
                    print("⚠️  Cannot get location. Waiting...")
                    time.sleep(5)
                    continue
                    
                if not self.gps_filter.should_update(loc):
                    self.stationary_count += 1
                    if self.stationary_count >= 3:
                        print("\\\\n[!] Hey! You need to be in different locations to triangulate!")
                        print("[!] Move at least 8 meters and scanning will resume...\\\\n")
                        self.stationary_count = 0
                        time.sleep(interval)
                        continue
                else:
                    self.stationary_count = 0
                    
                self.current_loc = loc
                self.scan_count += 1
                
                # Scan
                all_devs = self.scan_wifi() + self.scan_cell() + self.scan_ble()
                
                for dev in all_devs:
                    dev_id = dev[\\'id\\']
                    obs = {
                        \\'device_id\\': dev_id,
                        \\'device_type\\': dev[\\'type\\'],
                        \\'rssi\\': dev[\\'rssi\\'],
                        \\'location\\': loc,
                        \\'timestamp\\': datetime.now().isoformat(),
                        \\'metadata\\': dev
                    }
                    self.db.add_observation(obs)
                    self.devices[dev_id].append(obs)
                    self.devices_found.add(dev_id)
                    
                # Calculate and display
                triangs = self.calculate_triangulations()
                
                if loc != self.last_displayed or triangs:
                    self.display(triangs)
                    self.last_displayed = loc
                    if triangs:
                        self.log(f"Updated {len(triangs)} triangulations")
                        
                time.sleep(interval)
                
            except Exception as e:
                print(f"Error: {e}")
                time.sleep(interval)
                
        print("\\\\n[*] Saving data...")
        self.db.close()
        print(f"[*] Database: triangulation.db")
        print(f"[*] Log file: {self.log_file}")

if __name__ == \\'__main__\\':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument(\\'-i\\', type=int, default=5, help=\\'Scan interval\\')
    parser.add_argument(\\'--mock\\', action=\\'store_true\\', help=\\'Mock GPS mode\\')
    args = parser.parse_args()
    
    if args.mock:
        with open(\\'.location\\', \\'w\\') as f:
            f.write(\\'37.7749,-122.4194,10\\')
        print(\\'[*] Mock GPS enabled\\')
        
    scanner = TriangulateScanner()
    scanner.run(args.i)
''',

    "export_data.py": '''#!/usr/bin/env python3
"""Export triangulation data to various formats"""

import sqlite3
import json
import csv
from datetime import datetime

def export_json(db_path="triangulation.db", out_path="export.json"):
    conn = sqlite3.connect(db_path)
    data = {"observations": [], "triangulations": [], "export_time": datetime.now().isoformat()}
    
    c = conn.cursor()
    c.execute("SELECT * FROM observations")
    cols = [d[0] for d in c.description]
    for row in c.fetchall():
        data["observations"].append(dict(zip(cols, row)))
        
    c.execute("SELECT * FROM triangulations")
    cols = [d[0] for d in c.description]
    for row in c.fetchall():
        data["triangulations"].append(dict(zip(cols, row)))
        
    with open(out_path, 'w') as f:
        json.dump(data, f, indent=2)
    print(f"Exported to {out_path}")

def export_csv(db_path="triangulation.db", out_path="triangulations.csv"):
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.execute("SELECT * FROM triangulations")
    rows = c.fetchall()
    cols = [d[0] for d in c.description]
    
    with open(out_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(cols)
        writer.writerows(rows)
    print(f"Exported to {out_path}")

def export_kml(db_path="triangulation.db", out_path="devices.kml"):
    """Export to Google Earth KML"""
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.execute("SELECT * FROM triangulations")
    
    kml = '''<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
<Document>
    <name>Triangulated Devices</name>
    <Style id="device">
        <IconStyle>
            <Icon><href>http://maps.google.com/mapfiles/kml/pushpin/red-pushpin.png\</href\>\</Icon\>
        </IconStyle>
    </Style>'''
    
    for row in c.fetchall():
        kml += f'''
    <Placemark>
        <name>{row[1]}</name>
        <description>Accuracy: ±{row[4]:.0f}m\\\\nObservations: {row[5]}</description>
        <styleUrl>#device</styleUrl>
        <Point><coordinates>{row[3]},{row[2]},0</coordinates></Point>
    </Placemark>'''
        
    kml += '</Document></kml>'
    
    with open(out_path, 'w') as f:
        f.write(kml)
    print(f"Exported to {out_path} - Open in Google Earth!")

if __name__ == '__main__':
    import sys
    if len(sys.argv) < 2:
        print("Usage: python export_data.py [json|csv|kml]")
        sys.exit(1)
        
    fmt = sys.argv[1].lower()
    if fmt == 'json':
        export_json()
    elif fmt == 'csv':
        export_csv()
    elif fmt == 'kml':
        export_kml()
    else:
        print("Format must be: json, csv, or kml")
''',

    "view_map.py": '''#!/usr/bin/env python3
"""Simple HTML map generator"""

import sqlite3

def generate_map(db_path="triangulation.db", out_path="map.html"):
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.execute("SELECT device_id, latitude, longitude, accuracy, observation_count FROM triangulations")
    
    points = []
    for row in c.fetchall():
        points.append({
            'id': row[0],
            'lat': row[1],
            'lon': row[2],
            'acc': row[3],
            'count': row[4]
        })
        
    html = f"""<!DOCTYPE html>
<html>
<head>
    <title>Triangulated Devices</title>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <style>#map {{ height: 100vh; }}</style>
</head>
<body>
<div id="map"></div>
<script>
    var map = L.map('map').setView([{points[0]['lat'] if points else 0}, {points[0]['lon'] if points else 0}], 15);
    L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png').addTo(map);
    
    {chr(10).join([f"L.circle([{p['lat']}, {p['lon']}], {{radius: {p['acc']}, color: 'red', fillOpacity: 0.2}}).addTo(map).bindPopup('{p['id']}<br>Accuracy: ±{p['acc']:.0f}m<br>Observations: {p['count']}');" for p in points])}
</script>
</body>
</html>"""
    
    with open(out_path, 'w') as f:
        f.write(html)
    print(f"Map saved to {out_path}")
    print("Open this file in your browser to see device locations")

if __name__ == '__main__':
    generate_map()
''',

    "README.txt": """TRIANGULATE SCANNER v2.0 (NO ROOT)
====================================

QUICK START:
1. Install Termux:API app from Play Store
2. In Termux: termux-setup-storage
3. Run: python tri_scan.py

COMMANDS:
  python tri_scan.py           # Start scanning (5 sec interval)
  python tri_scan.py -i 10     # Scan every 10 seconds
  python tri_scan.py --mock    # Test with fake GPS

EXPORT DATA:
  python export_data.py json   # Export to JSON
  python export_data.py csv    # Export to CSV
  python export_data.py kml    # Export to Google Earth
  python view_map.py           # Generate HTML map

REQUIREMENTS:
  - Termux app
  - Termux:API app (MUST INSTALL)
  - Location/GPS enabled
  - WiFi enabled

HOW IT WORKS:
  1. Scans WiFi access points (no root needed)
  2. Records cell towers (no root needed)
  3. Gets GPS from Termux:API (no root needed)
  4. When you move 8+ meters, saves observation
  5. After 3+ observations from different spots,
     calculates estimated device position

TIPS:
  - Walk around! Triangulation needs movement
  - Get closer to targets for better accuracy
  - Wait for GPS accuracy < 10m for best results
  - Database saves everything automatically

FILES:
  triangulation.db    - SQLite database
  tri_scan.log        - Activity log
  export.json         - Exported data
  map.html            - Visual map

NO ROOT METHODS USED:
  ✓ termux-wifi-scaninfo (API level)
  ✓ termux-location (GPS via API)
  ✓ termux-telephony-cellinfo (Cell towers)
"""
}

def create_zip():
    """Create the zip file"""
    zip_path = "triangulate_scan.zip"
    
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for filename, content in FILES.items():
            zf.writestr(filename, content)
            
    print(f"✓ Created: {zip_path}")
    print(f"✓ Size: {os.path.getsize(zip_path)} bytes")
    print(f"\\nTo extract: unzip {zip_path}")
    print("Then run: python tri_scan.py")

if __name__ == "__main__":
    create_zip()
