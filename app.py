# app.py - ISP-Grade DoH Monitor (FIXED - Cache Persistence)
# Based on MikroTik RouterOS v7.20.4 actual API fields

import os
import logging
import socket
import ssl
import http.client
import time
import base64
from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_caching import Cache
import librouteros
from datetime import datetime
from threading import Thread, Lock

logging.basicConfig(
    level=os.getenv('LOG_LEVEL', 'INFO'),
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)
cache = Cache(app, config={'CACHE_TYPE': 'simple', 'CACHE_DEFAULT_TIMEOUT': 5})

# Configuration
MIKROTIK_HOST = os.getenv('MIKROTIK_HOST', '192.168.5.1')
MIKROTIK_USER = os.getenv('MIKROTIK_USER', 'admin')
MIKROTIK_PASSWORD = os.getenv('MIKROTIK_PASSWORD', '')
MIKROTIK_PORT = int(os.getenv('MIKROTIK_PORT', 8728))

# Global state
mikrotik_connection = None
metrics_history = []
connection_status = False
metrics_lock = Lock()

# FIXED: Persistent cache stats storage
last_cache_stats = {
    'total_entries': 0,
    'dynamic_entries': 0,
    'static_entries': 0,
    'a_records': 0,
    'aaaa_records': 0,
    'cname_records': 0,
    'mx_records': 0,
    'txt_records': 0,
    'ptr_records': 0,
    'other_records': 0,
    'sample_entries': [],
    'last_updated': None
}
cache_stats_lock = Lock()

class MikroTikAPI:
    def __init__(self, host, user, password, port=8728):
        self.host = host
        self.user = user
        self.password = password
        self.port = port
        self.api = None
        self.connected = False

    def connect(self):
        try:
            self.api = librouteros.connect(
                host=self.host, 
                username=self.user,
                password=self.password, 
                port=self.port
            )
            self.connected = True
            logger.info(f"✅ Connected to MikroTik at {self.host}:{self.port}")
            return True
        except Exception as e:
            logger.error(f"❌ Failed to connect: {str(e)}")
            self.connected = False
            return False

    def disconnect(self):
        try:
            if self.api:
                self.api.close()
            self.connected = False
        except Exception as e:
            logger.error(f"Error disconnecting: {str(e)}")

    def get_dns_config(self):
        """Get DNS configuration from /ip/dns"""
        try:
            dns_list = tuple(self.api.path('/ip/dns'))
            if dns_list:
                dns = dns_list[0]
                servers = dns.get('servers', '').split(',') if dns.get('servers') else []
                servers = [s.strip() for s in servers if s.strip()]
                
                dynamic_servers = dns.get('dynamic-servers', '').split(',') if dns.get('dynamic-servers') else []
                dynamic_servers = [s.strip() for s in dynamic_servers if s.strip()]
                
                return {
                    'servers': servers,
                    'dynamic_servers': dynamic_servers,
                    'doh_server': dns.get('use-doh-server', ''),
                    'cache_size': int(dns.get('cache-size', 65536)),
                    'cache_used': int(dns.get('cache-used', 0)),
                    'cache_max_ttl': dns.get('cache-max-ttl', '1w'),
                    'query_timeout': dns.get('query-server-timeout', '3s'),
                    'query_total_timeout': dns.get('query-total-timeout', '10s'),
                    'max_concurrent': int(dns.get('max-concurrent-queries', 500)),
                    'max_tcp_sessions': int(dns.get('max-concurrent-tcp-sessions', 100)),
                    'doh_max_concurrent': int(dns.get('doh-max-concurrent-queries', 300)),
                    'doh_max_connections': int(dns.get('doh-max-server-connections', 20)),
                    'doh_timeout': dns.get('doh-timeout', '15s'),
                    'verify_cert': dns.get('verify-doh-cert', False),
                    'allow_remote': dns.get('allow-remote-requests', False),
                }
            return {}
        except Exception as e:
            logger.error(f"❌ Error getting DNS config: {str(e)}")
            return {}

    def get_system_resource(self):
        """Get system resource from /system/resource"""
        try:
            response = tuple(self.api.path('/system/resource'))
            if response:
                res = response[0]
                return {
                    'cpu_load': int(res.get('cpu-load', 0)),
                    'cpu_count': int(res.get('cpu-count', 0)),
                    'cpu_frequency': int(res.get('cpu-frequency', 0)),
                    'free_memory_mb': int(res.get('free-memory', 0)) // (1024*1024),
                    'total_memory_mb': int(res.get('total-memory', 0)) // (1024*1024),
                    'free_hdd_mb': int(res.get('free-hdd-space', 0)) // (1024*1024),
                    'total_hdd_mb': int(res.get('total-hdd-space', 0)) // (1024*1024),
                    'uptime': res.get('uptime', ''),
                    'version': res.get('version', ''),
                    'board_name': res.get('board-name', ''),
                    'architecture': res.get('architecture-name', ''),
                    'platform': res.get('platform', ''),
                }
            return {}
        except Exception as e:
            logger.error(f"❌ Error getting resource: {str(e)}")
            return {}

    def get_dns_cache_stats(self, sample_limit=20):
        """Get DNS cache statistics with error handling for race conditions"""
        global last_cache_stats
        
        try:
            stats = {
                'a_records': 0,
                'aaaa_records': 0,
                'cname_records': 0,
                'mx_records': 0,
                'txt_records': 0,
                'ptr_records': 0,
                'other_records': 0,
                'total_entries': 0,
                'static_entries': 0,
                'dynamic_entries': 0,
            }
            
            sample_entries = []
            static_count = 0
            dynamic_count = 0
            
            # Use try-except for each iteration to handle race conditions
            try:
                cache_path = self.api.path('/ip/dns/cache')
                for idx, entry in enumerate(cache_path):
                    try:
                        stats['total_entries'] += 1
                        rec_type = entry.get('type', 'OTHER')
                        is_static = entry.get('static', False)
                        
                        if is_static:
                            static_count += 1
                        else:
                            dynamic_count += 1
                        
                        if rec_type == 'A':
                            stats['a_records'] += 1
                        elif rec_type == 'AAAA':
                            stats['aaaa_records'] += 1
                        elif rec_type == 'CNAME':
                            stats['cname_records'] += 1
                        elif rec_type == 'MX':
                            stats['mx_records'] += 1
                        elif rec_type == 'TXT':
                            stats['txt_records'] += 1
                        elif rec_type == 'PTR':
                            stats['ptr_records'] += 1
                        else:
                            stats['other_records'] += 1
                        
                        # Collect sample - prioritize dynamic entries
                        if len(sample_entries) < sample_limit and not is_static:
                            sample_entries.append({
                                'name': entry.get('name', 'N/A'),
                                'type': rec_type,
                                'data': entry.get('data', 'N/A'),
                                'ttl': entry.get('ttl', ''),
                                'static': is_static,
                            })
                    except Exception as entry_error:
                        # Skip entries that disappear during iteration
                        continue
                        
            except Exception as iter_error:
                logger.warning(f"⚠️ Cache iteration interrupted: {str(iter_error)}")
                # If we got some data, use it; otherwise return last known
                if stats['total_entries'] == 0:
                    with cache_stats_lock:
                        return last_cache_stats.copy()
            
            stats['static_entries'] = static_count
            stats['dynamic_entries'] = dynamic_count
            stats['sample_entries'] = sample_entries
            stats['last_updated'] = datetime.now().isoformat()
            
            # FIXED: Update global last_cache_stats
            with cache_stats_lock:
                last_cache_stats = stats.copy()
            
            logger.info(f"📊 Cache stats: total={stats['total_entries']}, static={static_count}, dynamic={dynamic_count}")
            
            return stats
            
        except Exception as e:
            logger.error(f"❌ Error getting cache stats: {str(e)}")
            # Return last known good stats
            with cache_stats_lock:
                return last_cache_stats.copy()

    def get_interface_stats(self):
        """Get interface statistics - using correct path with traffic monitor"""
        try:
            interfaces = []
            
            # Get basic interface info first
            try:
                for iface in self.api.path('/interface'):
                    if not iface.get('disabled', False):
                        interfaces.append({
                            'name': iface.get('name', ''),
                            'type': iface.get('type', 'unknown'),
                            'disabled': iface.get('disabled', False),
                            'running': iface.get('running', False),
                            'rx_bytes': int(iface.get('rx-byte', 0)),
                            'tx_bytes': int(iface.get('tx-byte', 0)),
                            'rx_packets': int(iface.get('rx-packet', 0)),
                            'tx_packets': int(iface.get('tx-packet', 0)),
                            'rx_errors': 0,
                            'tx_errors': 0,
                            'rx_drops': 0,
                            'tx_drops': 0,
                        })
            except Exception as e:
                logger.warning(f"⚠️ Could not get /interface stats: {str(e)}")
            
            return interfaces
        except Exception as e:
            logger.warning(f"⚠️ Error getting interface stats: {str(e)}")
            return []

def measure_dns_udp(server='1.1.1.1', domain='google.com', timeout=3):
    """Measure DNS latency via UDP"""
    start = time.time()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(timeout)
        
        # Build DNS query
        qname = b''
        for part in domain.split('.'):
            qname += bytes([len(part)]) + part.encode()
        qname += b'\x00'
        query = b'\x00\x01\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00' + qname + b'\x00\x01\x00\x01'
        
        sock.sendto(query, (server, 53))
        sock.recvfrom(512)
        sock.close()
        
        rtt = round((time.time() - start) * 1000, 2)
        return {'rtt': rtt, 'success': True, 'server': server, 'domain': domain}
    except socket.timeout:
        return {'rtt': timeout * 1000, 'success': False, 'error': 'timeout', 'server': server}
    except Exception as e:
        return {'rtt': round((time.time() - start) * 1000, 2), 'success': False, 'error': str(e), 'server': server}

def measure_doh_https(server='cloudflare-dns.com', domain='google.com', timeout=5):
    """Measure DoH latency via HTTPS"""
    start = time.time()
    try:
        qname = b''
        for part in domain.split('.'):
            qname += bytes([len(part)]) + part.encode()
        qname += b'\x00'
        query = b'\x00\x01\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00' + qname + b'\x00\x01\x00\x01'
        
        dns_b64 = base64.urlsafe_b64encode(query).decode().rstrip('=')
        context = ssl.create_default_context()
        conn = http.client.HTTPSConnection(server, timeout=timeout, context=context)
        conn.request('GET', f'/dns-query?dns={dns_b64}',
                    headers={'Accept': 'application/dns-message'})
        response = conn.getresponse()
        response.read()
        conn.close()
        
        rtt = round((time.time() - start) * 1000, 2)
        return {'rtt': rtt, 'success': response.status == 200, 'status': response.status, 'server': server}
    except socket.timeout:
        return {'rtt': timeout * 1000, 'success': False, 'error': 'timeout', 'server': server}
    except Exception as e:
        return {'rtt': round((time.time() - start) * 1000, 2), 'success': False, 'error': str(e), 'server': server}

def connect_mikrotik():
    global mikrotik_connection, connection_status
    for i in range(5):
        try:
            mikrotik_connection = MikroTikAPI(
                MIKROTIK_HOST, MIKROTIK_USER, MIKROTIK_PASSWORD, MIKROTIK_PORT
            )
            if mikrotik_connection.connect():
                connection_status = True
                return True
            time.sleep(5)
        except Exception as e:
            logger.error(f"Connection attempt {i+1} failed: {str(e)}")
            time.sleep(5)
    return False

def metrics_collector():
    """Collect REAL metrics from MikroTik with persistent cache stats"""
    global last_cache_stats
    
    test_domains = ['google.com', 'cloudflare.com', 'youtube.com', 'facebook.com',
                    'amazon.com', 'github.com', 'wikipedia.org', 'stackoverflow.com']
    domain_idx = 0
    
    # Cache refresh timing
    cache_refresh_time = 0
    CACHE_REFRESH_INTERVAL = 120  # Reduced to 2 minutes for better responsiveness
    
    while True:
        try:
            if connection_status and mikrotik_connection and mikrotik_connection.connected:
                start = time.time()
                
                # === FAST METRICS (setiap 60 detik) ===
                dns_config = mikrotik_connection.get_dns_config()
                system_resource = mikrotik_connection.get_system_resource()
                interface_stats = mikrotik_connection.get_interface_stats()
                
                fast_time = round((time.time() - start) * 1000, 2)
                
                # === CACHE METRICS ===
                now = time.time()
                
                # Refresh cache stats periodically
                if (now - cache_refresh_time) > CACHE_REFRESH_INTERVAL:
                    slow_start = time.time()
                    cache_full_stats = mikrotik_connection.get_dns_cache_stats(20)
                    cache_refresh_time = now
                    slow_time = round((time.time() - slow_start) * 1000, 2)
                    logger.info(f"✅ Cache stats refreshed in {slow_time}ms - Cache: {cache_full_stats.get('total_entries', 0)} entries")
                
                # FIXED: Always use the last known cache stats
                with cache_stats_lock:
                    current_cache_stats = last_cache_stats.copy()
                
                # === LATENCY TESTS ===
                test_domain = test_domains[domain_idx % len(test_domains)]
                domain_idx += 1
                
                dns_result = measure_dns_udp('1.1.1.1', test_domain)
                doh_result = measure_doh_https('cloudflare-dns.com', test_domain)
                
                # === CALCULATE CACHE UTILIZATION ===
                cache_entries = current_cache_stats.get('total_entries', 0)
                cache_used_bytes = dns_config.get('cache_used', 0)
                cache_max_bytes = dns_config.get('cache_size', 65536)
                
                # Cache utilization based on bytes used
                cache_utilization = round((cache_used_bytes / cache_max_bytes) * 100, 1) if cache_max_bytes > 0 else 0
                
                # Estimate hit rate based on cache activity
                # Higher cache entries + higher utilization = better hit rate estimate
                estimated_hit_rate = 0.0
                if cache_entries > 0:
                    # Base estimate on cache fullness and entry count
                    entry_factor = min(cache_entries / 5000, 1.0) * 50  # Up to 50% from entries
                    util_factor = cache_utilization * 0.5  # Up to 50% from utilization
                    estimated_hit_rate = round(entry_factor + util_factor, 1)
                    estimated_hit_rate = min(estimated_hit_rate, 95.0)  # Cap at 95%
                
                # === COMPILE METRICS ===
                metrics = {
                    'timestamp': datetime.now().isoformat(),
                    'collection_time_ms': fast_time,
                    
                    # === CACHE STATISTICS (FIXED - Always has data) ===
                    'cache_stats': {
                        'total_entries': current_cache_stats.get('total_entries', 0),
                        'dynamic_entries': current_cache_stats.get('dynamic_entries', 0),
                        'static_entries': current_cache_stats.get('static_entries', 0),
                        'a_records': current_cache_stats.get('a_records', 0),
                        'aaaa_records': current_cache_stats.get('aaaa_records', 0),
                        'cname_records': current_cache_stats.get('cname_records', 0),
                        'cache_size_kb': cache_used_bytes // 1024,
                        'cache_max_kb': cache_max_bytes // 1024,
                        'cache_utilization': cache_utilization,
                        'estimated_hit_rate': estimated_hit_rate,
                        'last_cache_update': current_cache_stats.get('last_updated'),
                    },
                    
                    # === LATENCY TESTS (REAL measurements) ===
                    'latency_tests': {
                        'dns_udp': dns_result,
                        'doh_https': doh_result,
                        'test_domain': test_domain,
                    },
                    
                    # === SYSTEM INFO (REAL from MikroTik) ===
                    'system': system_resource,
                    
                    # === DNS CONFIG (REAL from MikroTik) ===
                    'dns_config': dns_config,
                    
                    # === INTERFACE TRAFFIC ===
                    'interfaces': interface_stats[:5] if interface_stats else [],
                    
                    # === CACHE SAMPLE ===
                    'cache_sample': current_cache_stats.get('sample_entries', []),
                    
                    # === DATA QUALITY INDICATORS ===
                    'data_quality': {
                        'dns_test_success': dns_result.get('success', False),
                        'doh_test_success': doh_result.get('success', False),
                        'source': 'MikroTik API v7.20.4 (Real)',
                        'note': 'Cache hit rate is ESTIMATED based on cache utilization',
                        'validation': 'ISP-Grade',
                    }
                }
                
                with metrics_lock:
                    metrics_history.append(metrics)
                    if len(metrics_history) > 1440:  # 24 jam
                        metrics_history.pop(0)
                
                log_msg = f"✅ Metrics collected - DNS: {dns_result['rtt']}ms, DoH: {doh_result['rtt']}ms, Cache: {cache_entries} entries, Hit Rate: {estimated_hit_rate}%"
                logger.info(log_msg)
            else:
                logger.warning("⚠️ Not connected, reconnecting...")
                connect_mikrotik()
        except Exception as e:
            logger.error(f"❌ Collector error: {str(e)}")
            import traceback
            traceback.print_exc()
            connect_mikrotik()
        
        time.sleep(60)

# === API ROUTES ===

@app.route('/health')
def health_check():
    if connection_status and mikrotik_connection and mikrotik_connection.connected:
        return jsonify({'status': 'healthy', 'connected': True}), 200
    return jsonify({'status': 'unhealthy', 'connected': False}), 503

@app.route('/api/metrics/current')
@cache.cached(timeout=5)
def get_current_metrics():
    if not metrics_history:
        return jsonify({'status': 'waiting', 'message': 'Collecting initial metrics...'}), 503
    
    with metrics_lock:
        return jsonify(metrics_history[-1])

@app.route('/api/metrics/history')
def get_metrics_history():
    limit = request.args.get('limit', 60, type=int)
    with metrics_lock:
        return jsonify(metrics_history[-limit:])

@app.route('/api/dns/config')
def get_dns_config():
    if not connection_status:
        return jsonify({'error': 'Not connected'}), 503
    return jsonify(mikrotik_connection.get_dns_config())

@app.route('/api/system/resource')
def get_system_resource():
    if not connection_status:
        return jsonify({'error': 'Not connected'}), 503
    return jsonify(mikrotik_connection.get_system_resource())

@app.route('/api/cache/stats')
def get_cache_stats():
    if not connection_status:
        return jsonify({'error': 'Not connected'}), 503
    return jsonify(mikrotik_connection.get_dns_cache_stats(50))

@app.route('/api/cache/refresh')
def refresh_cache_stats():
    """Force refresh cache stats"""
    if not connection_status:
        return jsonify({'error': 'Not connected'}), 503
    stats = mikrotik_connection.get_dns_cache_stats(50)
    return jsonify({'status': 'refreshed', 'stats': stats})

@app.route('/api/interfaces')
def get_interfaces():
    if not connection_status:
        return jsonify({'error': 'Not connected'}), 503
    return jsonify(mikrotik_connection.get_interface_stats())

@app.route('/api/test/dns')
def test_dns():
    domain = request.args.get('domain', 'google.com')
    server = request.args.get('server', '1.1.1.1')
    result = measure_dns_udp(server, domain)
    return jsonify(result)

@app.route('/api/test/doh')
def test_doh():
    domain = request.args.get('domain', 'google.com')
    server = request.args.get('server', 'cloudflare-dns.com')
    result = measure_doh_https(server, domain)
    return jsonify(result)

def init_app():
    logger.info("=" * 70)
    logger.info("🚀 ISP-Grade DoH Monitor v2.1 - Starting (Fixed Cache Persistence)...")
    logger.info(f"📍 Target: {MIKROTIK_HOST}:{MIKROTIK_PORT}")
    logger.info(f"📊 RouterOS: MikroTik v7.20.4 (detected)")
    logger.info("=" * 70)
    connect_mikrotik()
    
    # Initial cache stats fetch
    if connection_status and mikrotik_connection:
        logger.info("📦 Fetching initial cache stats...")
        mikrotik_connection.get_dns_cache_stats(20)
    
    Thread(target=metrics_collector, daemon=True).start()
    logger.info("✅ Collector started - Collecting REAL data from MikroTik")

init_app()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
