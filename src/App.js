import React, { useState, useEffect } from 'react';
import { LineChart, Line, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, AreaChart, Area } from 'recharts';
import { AlertCircle, TrendingUp, Zap, Server, Clock, Wifi, Database, RefreshCw, Activity, Shield, Info } from 'lucide-react';
import axios from 'axios';
import './App.css';

const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:5000';
const REFRESH_INTERVAL = parseInt(process.env.REACT_APP_REFRESH_INTERVAL || '5000');

export default function DOHMonitor() {
  const [metrics, setMetrics] = useState({
    // Latency
    responseTime: 0,
    dohResponseTime: 0,
    testDomain: '',
    dnsSuccess: false,
    dohSuccess: false,
    
    // Cache
    cacheHitRate: 0,
    cacheEntries: 0,
    dynamicEntries: 0,
    staticEntries: 0,
    cacheUtilization: 0,
    cacheUsedKb: 0,
    cacheMaxKb: 0,
    
    // System
    uptime: 'N/A',
    cpuLoad: 0,
    cpuCount: 0,
    freeMemory: 0,
    totalMemory: 0,
    boardName: 'Unknown',
    version: 'Unknown',
    
    // Connection
    connected: false,
    loading: true,
    error: null,
    apiTime: 0,
    dataQualityNote: '',
  });

  const [history, setHistory] = useState([]);
  const [logs, setLogs] = useState([
    { id: 1, time: new Date().toLocaleTimeString(), message: 'Dashboard initialized', level: 'info' }
  ]);

  const addLog = (level, message) => {
    const newLog = {
      id: Date.now(),
      time: new Date().toLocaleTimeString(),
      message,
      level
    };
    setLogs(prev => [newLog, ...prev.slice(0, 19)]);
  };

  const fetchMetrics = async () => {
    try {
      const start = Date.now();
      const res = await axios.get(`${API_URL}/api/metrics/current`, { timeout: 10000 });
      const apiResponseTime = Date.now() - start;
      const d = res.data;

      // Extract data from new structure
      const cacheStats = d.cache_stats || {};
      const latencyTests = d.latency_tests || {};
      const system = d.system || {};
      const dnsConfig = d.dns_config || {};
      const dataQuality = d.data_quality || {};

      const newMetrics = {
        // === Latency (REAL measurements)
        responseTime: latencyTests.dns_udp?.rtt?.toFixed(2) || 0,
        dohResponseTime: latencyTests.doh_https?.rtt?.toFixed(2) || 0,
        testDomain: latencyTests.test_domain || 'unknown',
        dnsSuccess: latencyTests.dns_udp?.success || false,
        dohSuccess: latencyTests.doh_https?.success || false,

        // === Cache (REAL from MikroTik)
        cacheHitRate: cacheStats.estimated_hit_rate || 0,
        cacheEntries: cacheStats.total_entries || 0,
        dynamicEntries: cacheStats.dynamic_entries || 0,
        staticEntries: cacheStats.static_entries || 0,
        cacheUtilization: cacheStats.cache_utilization || 0,
        cacheUsedKb: cacheStats.cache_size_kb || 0,
        cacheMaxKb: cacheStats.cache_max_kb || 0,

        // === System (REAL from MikroTik)
        uptime: system.uptime || 'N/A',
        cpuLoad: system.cpu_load || 0,
        cpuCount: system.cpu_count || 0,
        freeMemory: system.free_memory_mb || 0,
        totalMemory: system.total_memory_mb || 0,
        boardName: system.board_name || 'Unknown',
        version: system.version || 'Unknown',

        // === Status
        connected: dataQuality.source?.includes('Real') || false,
        apiTime: apiResponseTime,
        loading: false,
        error: null,
        dataQualityNote: dataQuality.note || '',
      };

      setMetrics(newMetrics);

      // Add to history for charts
      setHistory(prev => {
        const newEntry = {
          time: new Date().toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
          dns: parseFloat(latencyTests.dns_udp?.rtt) || 0,
          doh: parseFloat(latencyTests.doh_https?.rtt) || 0,
          cpu: system.cpu_load || 0,
          cache: cacheStats.total_entries || 0,
          hitRate: cacheStats.estimated_hit_rate || 0,
        };
        const updated = [...prev, newEntry];
        return updated.slice(-60); // Keep last 60 entries (5 minutes at 5s interval)
      });

      // Add log
      const statusIcon = (latencyTests.dns_udp?.success && latencyTests.doh_https?.success) ? '✓' : '⚠';
      addLog('success', 
        `${statusIcon} DNS: ${latencyTests.dns_udp?.rtt?.toFixed(2)}ms | DoH: ${latencyTests.doh_https?.rtt?.toFixed(2)}ms | Cache: ${cacheStats.total_entries} | Hit: ${cacheStats.estimated_hit_rate?.toFixed(1)}%`
      );

    } catch (err) {
      console.error('Fetch error:', err.message);
      setMetrics(prev => ({ ...prev, connected: false, loading: false, error: err.message }));
      addLog('error', `❌ ${err.message}`);
    }
  };

  useEffect(() => {
    fetchMetrics();
    const interval = setInterval(fetchMetrics, REFRESH_INTERVAL);
    return () => clearInterval(interval);
  }, []);

  const MetricCard = ({ icon: Icon, label, value, unit = '', color, subtitle }) => (
    <div className={`metric-card ${color}`}>
      <div className="metric-content">
        <div>
          <p className="metric-label">{label}</p>
          <p className="metric-value">
            {typeof value === 'number' && value > 1000 ? value.toLocaleString() : value}
            <span className="metric-unit">{unit}</span>
          </p>
          {subtitle && <p className="metric-subtitle">{subtitle}</p>}
        </div>
        <Icon className="metric-icon" />
      </div>
    </div>
  );

  const cachePieData = [
    { name: 'Dynamic', value: metrics.dynamicEntries, fill: '#3b82f6' },
    { name: 'Static', value: metrics.staticEntries, fill: '#10b981' }
  ];

  const memoryUsage = metrics.totalMemory > 0 
    ? (((metrics.totalMemory - metrics.freeMemory) / metrics.totalMemory) * 100).toFixed(1)
    : 0;

  return (
    <div className="container">
      {/* Header */}
      <div className="header">
        <div>
          <h1 className="title">🛡️ DoH Monitor - MikroTik</h1>
          <p className="subtitle">Real-time DNS over HTTPS • {metrics.boardName} • RouterOS {metrics.version}</p>
        </div>
        <div className="header-right">
          <span className={`status-badge ${metrics.connected ? 'connected' : 'disconnected'}`}>
            {metrics.connected ? '● Live' : '○ Offline'}
          </span>
          <button className="refresh-btn" onClick={fetchMetrics} title="Manual Refresh">
            <RefreshCw size={20} />
          </button>
        </div>
      </div>

      {/* Error Banner */}
      {metrics.error && (
        <div className="error-banner">
          <AlertCircle size={20} />
          <span>{metrics.error}</span>
        </div>
      )}

      {/* Data Quality Notice */}
      {metrics.dataQualityNote && (
        <div style={{
          background: 'rgba(59, 130, 246, 0.1)',
          border: '1px solid rgba(59, 130, 246, 0.3)',
          borderRadius: '0.75rem',
          padding: '1rem 1.5rem',
          marginBottom: '1.5rem',
          color: '#3b82f6',
          fontSize: '0.9rem',
          display: 'flex',
          gap: '1rem',
          alignItems: 'center'
        }}>
          <Info size={20} />
          <span>ℹ️ {metrics.dataQualityNote}</span>
        </div>
      )}

      {/* Key Metrics - 6 Cards */}
      <div className="metrics-grid">
        <MetricCard
          icon={Clock}
          label="DNS Response (UDP)"
          value={metrics.responseTime}
          unit="ms"
          color="blue"
          subtitle={metrics.dnsSuccess ? "✓ Success" : "✗ Failed"}
        />
        <MetricCard
          icon={Shield}
          label="DoH Response (HTTPS)"
          value={metrics.dohResponseTime}
          unit="ms"
          color="green"
          subtitle={metrics.dohSuccess ? "✓ Success" : "✗ Failed"}
        />
        <MetricCard
          icon={TrendingUp}
          label="Cache Hit Rate"
          value={parseFloat(metrics.cacheHitRate).toFixed(1)}
          unit="%"
          color="purple"
          subtitle="(Estimated)"
        />
        <MetricCard
          icon={Zap}
          label="Cache Entries"
          value={metrics.cacheEntries.toLocaleString()}
          color="orange"
          subtitle={`${parseFloat(metrics.cacheUtilization).toFixed(1)}% used`}
        />
        <MetricCard
          icon={Server}
          label="CPU Load"
          value={metrics.cpuLoad}
          unit="%"
          color="blue"
          subtitle={`${metrics.cpuCount} cores`}
        />
        <MetricCard
          icon={Database}
          label="API Response"
          value={metrics.apiTime}
          unit="ms"
          color="green"
          subtitle="Fetch time"
        />
      </div>

      {/* Charts */}
      <div className="charts-section">
        {/* Response Time & Cache History */}
        <div className="chart-container">
          <h2><Activity size={20} style={{display:'inline', marginRight:'8px'}} />Performance & Cache Trends</h2>
          <ResponsiveContainer width="100%" height={280}>
            <AreaChart data={history}>
              <defs>
                <linearGradient id="colorDns" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.8}/>
                  <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.1}/>
                </linearGradient>
                <linearGradient id="colorDoh" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#10b981" stopOpacity={0.8}/>
                  <stop offset="95%" stopColor="#10b981" stopOpacity={0.1}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
              <XAxis dataKey="time" stroke="#9ca3af" fontSize={10} />
              <YAxis stroke="#9ca3af" fontSize={10} yAxisId="left" label={{ value: 'Time (ms)', angle: -90, position: 'insideLeft' }} />
              <YAxis yAxisId="right" orientation="right" stroke="#9ca3af" fontSize={10} label={{ value: 'Entries', angle: 90, position: 'insideRight' }} />
              <Tooltip
                contentStyle={{ background: '#1e293b', border: '1px solid #475569', borderRadius: '8px' }}
                labelStyle={{ color: '#fff' }}
              />
              <Legend />
              <Area yAxisId="left" type="monotone" dataKey="dns" name="DNS (ms)" stroke="#3b82f6" fill="url(#colorDns)" />
              <Area yAxisId="left" type="monotone" dataKey="doh" name="DoH (ms)" stroke="#10b981" fill="url(#colorDoh)" />
              <Line yAxisId="right" type="monotone" dataKey="cache" name="Cache Entries" stroke="#f59e0b" strokeWidth={2} dot={false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>

        {/* Cache Distribution */}
        <div className="chart-container">
          <h2><Database size={20} style={{display:'inline', marginRight:'8px'}} />Cache Composition</h2>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-around' }}>
            <ResponsiveContainer width="50%" height={200}>
              <PieChart>
                <Pie
                  data={cachePieData}
                  cx="50%" cy="50%"
                  innerRadius={50}
                  outerRadius={80}
                  dataKey="value"
                  label={({ name, value }) => `${name}: ${value.toLocaleString()}`}
                >
                  {cachePieData.map((e, i) => <Cell key={i} fill={e.fill} />)}
                </Pie>
                <Tooltip formatter={(value) => value.toLocaleString()} />
              </PieChart>
            </ResponsiveContainer>
            <div style={{ textAlign: 'left', color: '#94a3b8', lineHeight: '2.2' }}>
              <p>📊 <strong style={{color:'#fff'}}>{metrics.cacheEntries.toLocaleString()}</strong> total</p>
              <p>🔵 <strong style={{color:'#3b82f6'}}>{metrics.dynamicEntries.toLocaleString()}</strong> dynamic</p>
              <p>🟢 <strong style={{color:'#10b981'}}>{metrics.staticEntries.toLocaleString()}</strong> static</p>
              <p>💾 <strong style={{color:'#fff'}}>{(metrics.cacheUsedKb / 1024).toFixed(2)} MB</strong> used</p>
              <p>📈 <strong style={{color:'#fff'}}>{parseFloat(metrics.cacheUtilization).toFixed(1)}%</strong> utilized</p>
            </div>
          </div>
        </div>
      </div>

      {/* System Resources */}
      <div className="charts-section">
        <div className="chart-container">
          <h2><Server size={20} style={{display:'inline', marginRight:'8px'}} />System Resources</h2>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1.5rem', padding: '1rem' }}>
            <div>
              <p style={{ color: '#9ca3af', marginBottom: '0.5rem' }}>CPU Load</p>
              <div style={{ background: '#374151', borderRadius: '0.5rem', height: '1.5rem', overflow: 'hidden' }}>
                <div style={{
                  width: `${metrics.cpuLoad}%`,
                  height: '100%',
                  background: metrics.cpuLoad > 80 ? '#ef4444' : metrics.cpuLoad > 50 ? '#f59e0b' : '#10b981',
                  transition: 'width 0.5s ease'
                }} />
              </div>
              <p style={{ color: '#fff', marginTop: '0.5rem', fontSize: '1.25rem', fontWeight: 'bold' }}>{metrics.cpuLoad}%</p>
            </div>
            <div>
              <p style={{ color: '#9ca3af', marginBottom: '0.5rem' }}>Memory Usage</p>
              <div style={{ background: '#374151', borderRadius: '0.5rem', height: '1.5rem', overflow: 'hidden' }}>
                <div style={{
                  width: `${memoryUsage}%`,
                  height: '100%',
                  background: '#3b82f6',
                  transition: 'width 0.5s ease'
                }} />
              </div>
              <p style={{ color: '#fff', marginTop: '0.5rem', fontSize: '1.25rem', fontWeight: 'bold' }}>
                {metrics.freeMemory} MB <span style={{color:'#9ca3af', fontSize:'0.9rem'}}>free / {metrics.totalMemory} MB</span>
              </p>
            </div>
          </div>
        </div>

        {/* System Info */}
        <div className="info-card">
          <h3><Wifi size={20} /> System Information</h3>
          <div className="info-grid">
            <div className="info-item"><span>Device</span><span>{metrics.boardName}</span></div>
            <div className="info-item"><span>RouterOS</span><span>{metrics.version}</span></div>
            <div className="info-item"><span>Uptime</span><span>{metrics.uptime}</span></div>
            <div className="info-item"><span>CPU Cores</span><span>{metrics.cpuCount}</span></div>
            <div className="info-item"><span>Test Domain</span><span className="text-blue">{metrics.testDomain}</span></div>
            <div className="info-item"><span>Data Quality</span><span className="text-green">ISP-Grade REAL</span></div>
          </div>
        </div>
      </div>

      {/* Logs */}
      <div className="logs-section">
        <h2><AlertCircle size={20} /> Activity Logs</h2>
        <div className="logs-list">
          {logs.map(log => (
            <div key={log.id} className={`log-item ${log.level === 'error' ? 'error' : 'excellent'}`}>
              <div className="log-dot"></div>
              <div className="log-content">
                <p>{log.message}</p>
                <span className="log-time">{log.time}</span>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="footer">
        <p>🔒 ISP-Grade Monitoring • Real Data from MikroTik RouterOS v7.20.4 • Updates every {REFRESH_INTERVAL/1000}s</p>
      </div>
    </div>
  );
}
