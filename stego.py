#!/usr/bin/env python3
"""
Stego - LSB Steganography Tool
Encodes data in image pixel LSBs
"""

import sys
import os
from PIL import Image
import numpy as np

class Stego:
    def __init__(s):
        s.end = b'<<END>>'
        
    def encode(s, img_path, data, out_path, pwd=None):
        """Encode data into image"""
        img = Image.open(img_path)
        if img.mode != 'RGB':
            img = img.convert('RGB')
            
        px = np.array(img, dtype=np.uint8)
        h, w, c = px.shape
        
        # Prepare data
        if isinstance(data, str):
            data = data.encode('utf-8')
        if pwd:
            data = s._xor(data, pwd.encode())
        data = data + s.end
        
        # Check capacity
        max_b = (h * w * 3) // 8
        if len(data) > max_b:
            print(f"[!] Too big: {len(data)} > {max_b}")
            return False
            
        print(f"[*] Encoding {len(data)} bytes")
        
        # Convert to bits
        bits = ''.join(format(b, '08b') for b in data)
        
        # Flatten and encode
        flat = px.flatten().astype(np.int16)  # Use int16 to avoid overflow
        
        for i, bit in enumerate(bits):
            flat[i] = (flat[i] & 0xFE) | int(bit)  # Clear LSB, set new bit
            
        # Save
        enc = flat.reshape(px.shape).astype(np.uint8)
        Image.fromarray(enc).save(out_path)
        print(f"[+] Saved: {out_path}")
        return True
        
    def decode(s, img_path, pwd=None):
        """Decode data from image"""
        img = Image.open(img_path)
        if img.mode != 'RGB':
            img = img.convert('RGB')
            
        px = np.array(img)
        flat = px.flatten()
        
        # Extract LSBs
        bits = ''.join(str(p & 1) for p in flat)
        
        # To bytes
        data = bytearray()
        for i in range(0, len(bits), 8):
            b = bits[i:i+8]
            if len(b) < 8: break
            data.append(int(b, 2))
            
        # Find end marker
        try:
            idx = data.index(s.end)
            data = data[:idx]
        except ValueError:
            print("[!] No data found")
            return None
            
        if pwd:
            data = s._xor(data, pwd.encode())
            
        return bytes(data)
        
    def _xor(s, data, key):
        """XOR cipher"""
        return bytes([b ^ key[i % len(key)] for i, b in enumerate(data)])
        
    def analyze(s, path):
        """Show image stats"""
        img = Image.open(path)
        print(f"\n  Image: {path}")
        print(f"  Size: {img.size[0]}x{img.size[1]} ({img.mode})")
        if img.mode == 'RGB':
            cap = (img.size[0] * img.size[1] * 3) // 8
            print(f"  Capacity: {cap} bytes ({cap/1024:.1f} KB)")
        else:
            print("  [!] Use RGB mode")

def main():
    s = Stego()
    
    if len(sys.argv) < 2:
        print("""
Stego - Hide data in images

Usage:
  stego encode <img> <data> [out] [pass]
  stego decode <img> [pass]
  stego analyze <img>

Examples:
  stego encode photo.jpg "secret" out.png
  stego encode photo.jpg file.txt out.png pass123
  stego decode out.png pass123
  stego analyze photo.jpg
""")
        return
        
    cmd = sys.argv[1]
    
    if cmd == 'encode':
        if len(sys.argv) < 4:
            print("Usage: stego encode <img> <data/file> [out] [pass]")
            return
            
        img, data_in = sys.argv[2], sys.argv[3]
        out = sys.argv[4] if len(sys.argv) > 4 else 'stego.png'
        pwd = sys.argv[5] if len(sys.argv) > 5 else None
        
        # Load data
        if os.path.isfile(data_in):
            with open(data_in, 'rb') as f:
                data = f.read()
            print(f"[*] File: {data_in} ({len(data)} bytes)")
        else:
            data = data_in
            
        s.encode(img, data, out, pwd)
        
    elif cmd == 'decode':
        if len(sys.argv) < 3:
            print("Usage: stego decode <img> [pass]")
            return
            
        res = s.decode(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
        if res:
            try:
                print(f"\n[+] Text: {res.decode('utf-8')}")
            except:
                print(f"\n[+] Binary: {len(res)} bytes")
                fn = input("Save to: ")
                with open(fn, 'wb') as f: f.write(res)
                print(f"[+] Saved: {fn}")
                
    elif cmd == 'analyze':
        if len(sys.argv) < 3: return
        s.analyze(sys.argv[2])
        
    else:
        print(f"[!] Unknown: {cmd}")

if __name__ == '__main__':
    main()
