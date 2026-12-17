#!/usr/bin/env python3
"""
Robust Stego - No scipy required
Uses redundancy and pattern matching
"""

import numpy as np
from PIL import Image

class RobustStego:
    def __init__(s):
        s.marker = b'##END##'
        s.redundancy = 3  # Repeat each bit 3 times
        
    def encode(s, img_path, data, out_path):
        """Encode with redundancy"""
        img = Image.open(img_path)
        if img.mode != 'RGB':
            img = img.convert('RGB')
            
        px = np.array(img, dtype=np.int16)
        h, w, c = px.shape
        
        # Prepare data
        if isinstance(data, str):
            data = data.encode()
        data = len(data).to_bytes(2, 'big') + data + s.marker
        
        # Convert to bits with redundancy
        bits = []
        for byte in data:
            for bit in format(byte, '08b'):
                bits.extend([int(bit)] * s.redundancy)
        
        total_bits = len(bits)
        max_bits = (h * w * c)
        
        if total_bits > max_bits:
            print(f"[!] Too big: {total_bits} > {max_bits}")
            return False
            
        print(f"[*] Encoding {len(data)} bytes with {s.redundancy}x redundancy")
        
        # Flatten and encode
        flat = px.flatten()
        for i, bit in enumerate(bits):
            # Use 2 LSBs: 00=0, 11=1, others = damaged
            if bit == 0:
                flat[i] = (flat[i] & 0xFC) | 0  # Clear to 00
            else:
                flat[i] = (flat[i] & 0xFC) | 3  # Set to 11
                
        # Save
        enc = flat.reshape(px.shape).astype(np.uint8)
        Image.fromarray(enc).save(out_path, 'PNG')
        print(f"[+] Saved: {out_path}")
        print(f"[*] Survives light compression")
        
    def decode(s, img_path):
        """Decode with majority voting"""
        img = Image.open(img_path)
        if img.mode != 'RGB':
            img = img.convert('RGB')
            
        px = np.array(img)
        flat = px.flatten()
        
        # Extract 2 LSBs
        bits = []
        for p in flat:
            lsb2 = p & 0x03
            if lsb2 == 0:
                bits.append(0)
            elif lsb2 == 3:
                bits.append(1)
            else:
                bits.append(-1)  # Damaged/corrupted
                
        # Majority voting on redundancy
        clean_bits = []
        for i in range(0, len(bits), s.redundancy):
            chunk = bits[i:i+s.redundancy]
            chunk = [b for b in chunk if b != -1]  # Remove damaged
            if len(chunk) == 0:
                break
            # Majority wins
            clean_bits.append(1 if sum(chunk) > len(chunk)/2 else 0)
            
        # To bytes
        data = bytearray()
        for i in range(0, len(clean_bits), 8):
            if i+8 <= len(clean_bits):
                data.append(int(''.join(map(str, clean_bits[i:i+8])), 2))
                
        # Find marker
        try:
            idx = data.index(s.marker)
            length = int.from_bytes(data[:2], 'big')
            return bytes(data[2:2+length])
        except:
            return None

if __name__ == '__main__':
    import sys
    s = RobustStego()
    
    if len(sys.argv) < 2:
        print("Robust Stego (no scipy):")
        print("  python3 stego_robust.py encode <img> <out> [text]")
        print("  python3 stego_robust.py decode <img>")
        sys.exit(1)
        
    if sys.argv[1] == 'encode':
        text = sys.argv[4] if len(sys.argv) > 4 else "Secret message"
        s.encode(sys.argv[2], text, sys.argv[3])
    else:
        r = s.decode(sys.argv[2])
        if r:
            print(f"[+] Found: {r.decode('utf-8', errors='ignore')}")
        else:
            print("[!] Nothing found (image may be too compressed)")
