#!/usr/bin/env python3
"""
GPS Triangulation for Termux (No Root Required)

Uses termux-api to access Android WiFi scan results and GPS location.
No root privileges needed - works on stock Android.

INSTALLATION:
1. Install Termux from F-Droid (not Play Store)
2. Install Termux:API app from F-Droid
3. In Termux run:
   pkg update
   pkg install python termux-api
   pip install numpy
"""

import json
import subprocess
import time
import math
import sqlite3
from datetime import datetime
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional, Tuple
from collections import defaultdict
import threading
import signal
import sys
import os


@dataclass
class ScanPoint:
    """GPS location with signal strength reading"""
    lat: float
    lon: float
    altitude: float
    timestamp: datetime
    signal_strength: int  # dBm
    router_mac: str
    router_ssid: str
    estimated_distance: float = 0.0


@dataclass
class RouterLocation:
    """Estimated router location"""
    mac_address: str
    ssid: str
    estimated_lat: float
    estimated_lon: float
    estimated_altitude: float
    confidence: float
    last_updated: datetime
    scan_point_count: int


class TermuxTriangulator:
    """GPS triangulation using Termux API (no root required)"""
    
    REFERENCE_RSSI = -30  # dBm at 1 meter
    
    def __init__(self, db_path: str = "router_locations.db"):
        self.db_path = db_path
        self.scan_points: List[ScanPoint] = []
        self.router_estimates: Dict[str, RouterLocation] = {}
        self.running = False
        self.scan_thread = None
        
        self._init_database()
        self._load_from_db()
        
        # Check termux-api availability
        self.has_termux_api = self._check_termux_api()
    
    def _check_termux_api(self) -> bool:
        """Check if termux-api is installed and working"""
        try:
            result = subprocess.run(
                ['termux-wifi-scaninfo'],
                capture_output=True,
                text=True,
                timeout=5
            )
            return result.returncode == 0
        except:
            return False
    
    def _init_database(self):
        """Initialize SQLite database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS scan_points (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                latitude REAL,
                longitude REAL,
                altitude REAL,
                signal_strength INTEGER,
                router_mac TEXT,
                router_ssid TEXT,
                estimated_distance REAL
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS router_estimates (
                mac_address TEXT PRIMARY KEY,
                ssid TEXT,
                estimated_lat REAL,
                estimated_lon REAL,
                estimated_altitude REAL,
                confidence REAL,
                last_updated TEXT,
                scan_point_count INTEGER
            )
        ''')
        
        conn.commit()
        conn.close()
    
    def _load_from_db(self):
        """Load existing data"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT timestamp, latitude, longitude, altitude, signal_strength,
                   router_mac, router_ssid, estimated_distance
            FROM scan_points
            ORDER BY timestamp DESC
            LIMIT 1000
        ''')
        
        for row in cursor.fetchall():
            self.scan_points.append(ScanPoint(
                lat=row[1],
                lon=row[2],
                altitude=row[3],
                timestamp=datetime.fromisoformat(row[0]),
                signal_strength=row[4],
                router_mac=row[5],
                router_ssid=row[6],
                estimated_distance=row[7]
            ))
        
        cursor.execute('''
            SELECT mac_address, ssid, estimated_lat, estimated_lon, 
                   estimated_altitude, confidence, last_updated, scan_point_count
            FROM router_estimates
        ''')
        
        for row in cursor.fetchall():
            self.router_estimates[row[0]] = RouterLocation(
                mac_address=row[0],
                ssid=row[1],
                estimated_lat=row[2],
                estimated_lon=row[3],
                estimated_altitude=row[4],
                confidence=row[5],
                last_updated=datetime.fromisoformat(row[6]),
                scan_point_count=row[7]
            )
        
        conn.close()
        print(f"[+] Loaded {len(self.scan_points)} scan points")
    
    def _save_scan_point(self, point: ScanPoint):
        """Save scan point to database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO scan_points 
            (timestamp, latitude, longitude, altitude, signal_strength,
             router_mac, router_ssid, estimated_distance)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            point.timestamp.isoformat(),
            point.lat,
            point.lon,
            point.altitude,
            point.signal_strength,
            point.router_mac,
            point.router_ssid,
            point.estimated_distance
        ))
        
        conn.commit()
        conn.close()
    
    def _update_router_estimate(self, location: RouterLocation):
        """Update router estimate in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT OR REPLACE INTO router_estimates
            (mac_address, ssid, estimated_lat, estimated_lon, estimated_altitude,
             confidence, last_updated, scan_point_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            location.mac_address,
            location.ssid,
            location.estimated_lat,
            location.estimated_lon,
            location.estimated_altitude,
            location.confidence,
            location.last_updated.isoformat(),
            location.scan_point_count
        ))
        
        conn.commit()
        conn.close()
    
    def rssi_to_distance(self, rssi: int) -> float:
        """Convert RSSI to estimated distance in meters"""
        path_loss_exponent = 2.5
        
        try:
            distance = 10 ** ((self.REFERENCE_RSSI - rssi) / (10 * path_loss_exponent))
            return max(1.0, min(distance, 500))
        except:
            return 50.0
    
    def triangulate(self, points: List[ScanPoint]) -> Optional[Tuple[float, float, float]]:
        """Calculate router position using weighted trilateration"""
        if len(points) < 2:
            return None
        
        # Weight by inverse distance (closer points = more weight)
        total_weight = 0
        weighted_lat = 0
        weighted_lon = 0
        weighted_alt = 0
        
        for point in points:
            weight = 1.0 / max(point.estimated_distance, 1.0)
            total_weight += weight
            
            weighted_lat += point.lat * weight
            weighted_lon += point.lon * weight
            weighted_alt += point.altitude * weight
        
        if total_weight == 0:
            return None
        
        return (
            weighted_lat / total_weight,
            weighted_lon / total_weight,
            weighted_alt / total_weight
        )
    
    def calculate_confidence(self, points: List[ScanPoint]) -> float:
        """Calculate confidence score (0-1)"""
        if len(points) < 2:
            return 0.0
        
        count_factor = min(len(points) / 10.0, 0.5)
        
        lats = [p.lat for p in points]
        lons = [p.lon for p in points]
        
        lat_spread = max(lats) - min(lats)
        lon_spread = max(lons) - min(lons)
        
        spread_meters = max(lat_spread * 111000, 
                          lon_spread * 111000 * math.cos(math.radians(sum(lats)/len(lats))))
        
        spread_factor = min(spread_meters / 100.0, 0.5)
        
        return min(count_factor + spread_factor, 1.0)
    
    def get_gps_location(self) -> Optional[Tuple[float, float, float]]:
        """
        Get GPS location using termux-location.
        Returns (lat, lon, altitude) or None if unavailable.
        """
        if not self.has_termux_api:
            return self._mock_gps()
        
        try:
            # Request location update
            result = subprocess.run(
                ['termux-location', '-p', 'gps', '-r', 'once'],
                capture_output=True,
                text=True,
                timeout=30
            )
            
            if result.returncode != 0:
                print(f"[!] GPS error: {result.stderr}")
                return None
            
            data = json.loads(result.stdout)
            
            lat = data.get('latitude')
            lon = data.get('longitude')
            alt = data.get('altitude', 0.0)
            
            if lat is None or lon is None:
                return None
            
            return float(lat), float(lon), float(alt)
            
        except subprocess.TimeoutExpired:
            print("[!] GPS timeout - check location permissions")
            return None
        except Exception as e:
            print(f"[!] GPS error: {e}")
            return None
    
    def scan_wifi(self) -> List[Dict]:
        """
        Scan for WiFi networks using termux-wifi-scaninfo.
        No root required - uses Android's cached scan results.
        """
        if not self.has_termux_api:
            print("[!] termux-api not available, using mock data")
            return self._mock_wifi_scan()
        
        try:
            # Trigger a fresh scan (may not work on all Android versions)
            # Then get scan info
            result = subprocess.run(
                ['termux-wifi-scaninfo'],
                capture_output=True,
                text=True,
                timeout=10
            )
            
            if result.returncode != 0:
                print(f"[!] WiFi scan error: {result.stderr}")
                return []
            
            networks = json.loads(result.stdout)
            
            # Parse results
            parsed = []
            for net in networks:
                # termux-wifi-scaninfo returns different fields based on Android version
                ssid = net.get('ssid') or net.get('SSID') or 'Hidden'
                bssid = net.get('bssid') or net.get('BSSID') or '00:00:00:00:00:00'
                
                # Signal level might be in different formats
                level = net.get('level') or net.get('rssi') or -70
                
                parsed.append({
                    'mac': bssid,
                    'ssid': ssid,
                    'rssi': int(level)
                })
            
            return parsed
            
        except Exception as e:
            print(f"[!] WiFi scan error: {e}")
            return []
    
    def add_scan_point(self, lat: float, lon: float, altitude: float,
                      signal_strength: int, router_mac: str, router_ssid: str):
        """Add a new scan point and recalculate"""
        estimated_distance = self.rssi_to_distance(signal_strength)
        
        point = ScanPoint(
            lat=lat,
            lon=lon,
            altitude=altitude,
            timestamp=datetime.now(),
            signal_strength=signal_strength,
            router_mac=router_mac,
            router_ssid=router_ssid,
            estimated_distance=estimated_distance
        )
        
        self.scan_points.append(point)
        self._save_scan_point(point)
        
        self._recalculate_router(router_mac)
        
        print(f"[+] Scan: {router_ssid} @ {signal_strength}dBm, ~{estimated_distance:.0f}m away")
    
    def _recalculate_router(self, router_mac: str):
        """Recalculate router location"""
        router_points = [p for p in self.scan_points if p.router_mac == router_mac]
        
        if len(router_points) < 2:
            return
        
        result = self.triangulate(router_points)
        if result is None:
            return
        
        lat, lon, alt = result
        confidence = self.calculate_confidence(router_points)
        ssid = router_points[-1].router_ssid
        
        location = RouterLocation(
            mac_address=router_mac,
            ssid=ssid,
            estimated_lat=lat,
            estimated_lon=lon,
            estimated_altitude=alt,
            confidence=confidence,
            last_updated=datetime.now(),
            scan_point_count=len(router_points)
        )
        
        self.router_estimates[router_mac] = location
        self._update_router_estimate(location)
        
        accuracy = 100 * (1 - confidence)
        print(f"[+] Location updated: {ssid}")
        print(f"    Coords: {lat:.6f}, {lon:.6f} (±{accuracy:.0f}m accuracy)")
    
    def start_continuous_scan(self, scan_interval: int = 10):
        """
        Start continuous scanning mode.
        Moves around to collect multiple points for triangulation.
        """
        self.running = True
        
        def scan_loop():
            scan_count = 0
            
            while self.running:
                try:
                    print(f"\n[Scan #{scan_count + 1}] Getting location...")
                    
                    # Get GPS
                    gps = self.get_gps_location()
                    if gps is None:
                        print("[!] No GPS fix, skipping scan")
                        time.sleep(5)
                        continue
                    
                    lat, lon, alt = gps
                    print(f"    GPS: {lat:.6f}, {lon:.6f}")
                    
                    # Scan WiFi
                    print("    Scanning WiFi...")
                    networks = self.scan_wifi()
                    
                    if not networks:
                        print("[!] No networks found")
                    else:
                        print(f"    Found {len(networks)} networks")
                        
                        # Add scan point for each network
                        for net in networks:
                            self.add_scan_point(
                                lat=lat,
                                lon=lon,
                                altitude=alt,
                                signal_strength=net['rssi'],
                                router_mac=net['mac'],
                                router_ssid=net['ssid']
                            )
                    
                    scan_count += 1
                    print(f"\n[+] Waiting {scan_interval}s... (Ctrl+C to stop)")
                    time.sleep(scan_interval)
                    
                except KeyboardInterrupt:
                    break
                except Exception as e:
                    print(f"[!] Error: {e}")
                    time.sleep(5)
        
        self.scan_thread = threading.Thread(target=scan_loop, daemon=True)
        self.scan_thread.start()
        
        print("[+] Continuous scan started")
        print("[!] TIP: Walk around to different locations for better triangulation")
        print("[!] The more spread out your scan points, the better the accuracy")
        
        # Keep main thread alive
        try:
            while self.running:
                time.sleep(1)
        except KeyboardInterrupt:
            self.stop_continuous_scan()
    
    def stop_continuous_scan(self):
        """Stop scanning"""
        self.running = False
        if self.scan_thread:
            self.scan_thread.join(timeout=2)
        print("\n[+] Scanning stopped")
    
    def list_routers(self):
        """Display all tracked routers"""
        if not self.router_estimates:
            print("No routers tracked yet.")
            return
        
        print(f"\n{'SSID':<20} {'MAC':<18} {'Lat':>10} {'Lon':>11} {'Conf':>5} {'Points':>6}")
        print("-" * 80)
        
        for router in sorted(self.router_estimates.values(), 
                            key=lambda r: r.confidence, reverse=True):
            conf_pct = f"{router.confidence*100:.0f}%"
            print(f"{router.ssid[:19]:<20} {router.mac_address:<18} "
                  f"{router.estimated_lat:>10.5f} {router.estimated_lon:>11.5f} "
                  f"{conf_pct:>5} {router.scan_point_count:>6}")
    
    def export_map(self, filename: str = "wifi_map.html"):
        """Export to HTML map for viewing in browser"""
        if not self.router_estimates:
            print("No data to export")
            return
        
        html = """<!DOCTYPE html>
<html>
<head>
    <title>WiFi Router Map</title>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <style>
        body { margin: 0; padding: 0; }
        #map { height: 100vh; width: 100%; }
        .router-popup { font-family: monospace; font-size: 12px; }
    </style>
</head>
<body>
    <div id="map"></div>
    <script>
        var map = L.map('map');
        
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '© OpenStreetMap contributors'
        }).addTo(map);
        
        var routers = ["""
        
        points = []
        for router in self.router_estimates.values():
            color = "green" if router.confidence > 0.7 else "orange" if router.confidence > 0.4 else "red"
            popup = f"{router.ssid}<br>MAC: {router.mac_address}<br>Confidence: {router.confidence*100:.0f}%<br>Points: {router.scan_point_count}"
            points.append(f"""
            [{router.estimated_lat}, {router.estimated_lon}, "{popup}", "{color}"]
            """)
        
        html += ",".join(points)
        
        html += """];
        
        var group = new L.featureGroup();
        
        routers.forEach(function(r) {
            var marker = L.marker([r[0], r[1]], {
                icon: L.divIcon({
                    className: 'custom-div-icon',
                    html: "<div style='background-color:" + r[3] + ";width:12px;height:12px;border-radius:50%;'></div>",
                    iconSize: [12, 12],
                    iconAnchor: [6, 6]
                })
            }).bindPopup(r[2]);
            marker.addTo(group);
            marker.addTo(map);
        });
        
        map.fitBounds(group.getBounds().pad(0.1));
    </script>
</body>
</html>"""
        
        with open(filename, 'w') as f:
            f.write(html)
        
        print(f"[+] Map exported to: {filename}")
        print(f"    Open in browser: termux-open {filename}")
    
    def _mock_gps(self) -> Tuple[float, float, float]:
        """Mock GPS for testing"""
        import random
        # Simulate walking around (small movements)
        base_lat = 40.7128
        base_lon = -74.0060
        
        lat = base_lat + random.uniform(-0.005, 0.005)
        lon = base_lon + random.uniform(-0.005, 0.005)
        
        return lat, lon, 10.0
    
    def _mock_wifi_scan(self) -> List[Dict]:
        """Mock WiFi for testing"""
        import random
        
        routers = [
            {"mac": "AA:BB:CC:11:22:33", "ssid": "HomeWiFi", "base": -40},
            {"mac": "DD:EE:FF:44:55:66", "ssid": "Neighbor_5G", "base": -65},
            {"mac": "11:22:33:AA:BB:CC", "ssid": "CoffeeShop_Guest", "base": -55},
        ]
        
        return [
            {
                "mac": r["mac"],
                "ssid": r["ssid"],
                "rssi": r["base"] + random.randint(-15, 5)
            }
            for r in routers
        ]


def main():
    print("=" * 60)
    print("Termux WiFi Triangulator (No Root)")
    print("=" * 60)
    print()
    
    triangulator = TermuxTriangulator()
    
    if triangulator.has_termux_api:
        print("[+] termux-api detected")
    else:
        print("[!] termux-api not found")
        print("    Install: pkg install termux-api")
        print("    Also install Termux:API app from F-Droid")
        print("    Running in MOCK mode")
    print()
    
    print("Commands:")
    print("  1. Start continuous scan")
    print("  2. Manual entry")
    print("  3. List tracked routers")
    print("  4. Export HTML map")
    print("  5. Exit")
    
    while True:
        try:
            choice = input("\nSelect: ").strip()
            
            if choice == '1':
                interval = input("Scan interval seconds [10]: ").strip()
                interval = int(interval) if interval else 10
                
                print("\n[!] INSTRUCTIONS:")
                print("    Walk to different locations around the target router")
                print("    The app will scan every {} seconds".format(interval))
                print("    Minimum 3-5 points from different angles needed")
                print("    Press Ctrl+C to stop\n")
                
                triangulator.start_continuous_scan(interval)
                
            elif choice == '2':
                print("\nManual entry mode:")
                lat = float(input("Latitude: "))
                lon = float(input("Longitude: "))
                alt = float(input("Altitude (m): "))
                rssi = int(input("Signal strength (dBm, e.g. -65): "))
                mac = input("Router MAC: ").strip()
                ssid = input("Router SSID: ").strip()
                
                triangulator.add_scan_point(lat, lon, alt, rssi, mac, ssid)
                
            elif choice == '3':
                triangulator.list_routers()
                
            elif choice == '4':
                filename = input("Filename [wifi_map.html]: ").strip()
                if not filename:
                    filename = "wifi_map.html"
                triangulator.export_map(filename)
                
            elif choice == '5':
                break
                
            else:
                print("Invalid option")
                
        except KeyboardInterrupt:
            triangulator.stop_continuous_scan()
        except Exception as e:
            print(f"Error: {e}")
    
    print("Exiting...")


if __name__ == "__main__":
    main()
