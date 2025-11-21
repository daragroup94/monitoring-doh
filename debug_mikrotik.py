#!/usr/bin/env python3
"""
MikroTik DNS Field Discovery Script
Untuk menentukan field names yang sebenarnya di MikroTik v7.20.4
"""

import librouteros
import json
import sys

def debug_mikrotik():
    """Debug dan print semua available fields"""
    
    # Configuration
    HOST = '192.168.5.1'
    USER = 'admin'
    PASSWORD = '10041994fAk@#'  # Ganti dengan password sebenarnya
    PORT = 8728
    
    try:
        print("=" * 70)
        print("🔍 MikroTik RouterOS v7 Field Discovery")
        print("=" * 70)
        
        # Connect
        print(f"\n📡 Connecting to {HOST}:{PORT}...")
        api = librouteros.connect(host=HOST, username=USER, password=PASSWORD, port=PORT)
        print("✅ Connected!\n")
        
        # ===== DEBUG 1: /ip/dns fields =====
        print("\n" + "=" * 70)
        print("1️⃣  /ip/dns - DNS Configuration & Statistics")
        print("=" * 70)
        
        dns_path = tuple(api.path('/ip/dns'))
        if dns_path:
            dns = dns_path[0]
            print("\n📋 Available fields in /ip/dns:")
            print(json.dumps(dict(dns), indent=2))
            
            print("\n🔑 Field names (keys):")
            for key in sorted(dns.keys()):
                value = dns.get(key)
                print(f"  ✓ {key:40s} = {value}")
        
        # ===== DEBUG 2: /system/resource =====
        print("\n" + "=" * 70)
        print("2️⃣  /system/resource - System Information")
        print("=" * 70)
        
        res_path = tuple(api.path('/system/resource'))
        if res_path:
            res = res_path[0]
            print("\n📋 Available fields in /system/resource:")
            
            print("\n🔑 Field names (keys):")
            for key in sorted(res.keys()):
                value = res.get(key)
                print(f"  ✓ {key:40s} = {value}")
        
        # ===== DEBUG 3: /ip/dns/cache count =====
        print("\n" + "=" * 70)
        print("3️⃣  /ip/dns/cache - Cache Statistics")
        print("=" * 70)
        
        cache_count = 0
        cache_types = {
            'A': 0,
            'AAAA': 0,
            'CNAME': 0,
            'MX': 0,
            'TXT': 0,
            'PTR': 0,
            'OTHER': 0
        }
        
        print("\n⏳ Counting cache entries (this may take a moment)...")
        for entry in api.path('/ip/dns/cache'):
            cache_count += 1
            entry_type = entry.get('type', 'OTHER')
            if entry_type in cache_types:
                cache_types[entry_type] += 1
            else:
                cache_types['OTHER'] += 1
            
            # Print sample dari first 5 entries
            if cache_count <= 5:
                print(f"\n  Sample entry #{cache_count}:")
                for key in sorted(entry.keys()):
                    print(f"    {key:40s} = {entry.get(key)}")
        
        print(f"\n📊 Cache Summary:")
        print(f"  Total entries: {cache_count}")
        for rtype, count in sorted(cache_types.items()):
            if count > 0:
                print(f"    {rtype:8s}: {count}")
        
        # ===== DEBUG 4: /ip/interface =====
        print("\n" + "=" * 70)
        print("4️⃣  /ip/interface - Interface Information")
        print("=" * 70)
        
        print("\n🔑 Sample interface fields:")
        iface_count = 0
        for iface in api.path('/ip/interface'):
            if iface_count == 0:
                print(f"\n  First interface ({iface.get('name')}):")
                for key in sorted(iface.keys()):
                    if not key.startswith('.'):
                        value = iface.get(key)
                        print(f"    {key:40s} = {value}")
            iface_count += 1
        
        print(f"\n  Total interfaces: {iface_count}")
        
        # ===== DEBUG 5: Test DNS query =====
        print("\n" + "=" * 70)
        print("5️⃣  Test DNS Query Performance")
        print("=" * 70)
        
        import socket
        import time
        
        test_domains = ['google.com', 'cloudflare.com']
        dns_server = '192.168.5.1'
        
        for domain in test_domains:
            try:
                start = time.time()
                result = socket.gethostbyname_ex(domain)
                elapsed = (time.time() - start) * 1000
                print(f"\n  ✓ {domain:20s} -> {result[2][0]:15s} ({elapsed:.2f}ms)")
            except Exception as e:
                print(f"\n  ✗ {domain:20s} -> Error: {str(e)}")
        
        # ===== SUMMARY =====
        print("\n" + "=" * 70)
        print("📝 SUMMARY FOR ISP MONITORING")
        print("=" * 70)
        
        print("\n✅ Fields to use for REAL data:")
        print("""
  DNS Statistics:
    - total-requests  (untuk total DNS queries)
    - total-cached    (untuk cache hits) [atau cache-hits?]
    - cache-size      (max cache size)
    - cache-used      (current cache usage)
    
  System Info:
    - cpu-load
    - free-memory
    - total-memory
    - uptime
    - version
    - board-name
    
  Cache Details:
    - /ip/dns/cache entries (untuk count by type)
""")
        
        api.close()
        print("\n✅ Debug complete! Share output ini untuk analysis.")
        
    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == '__main__':
    debug_mikrotik()
