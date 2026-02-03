import { useState, useEffect, useRef, useCallback } from 'react';
import { useAuth } from '../contexts/AuthContext';
import { pollAllCollectors, getCollectorsStatus, getAIAnalysisQueueStatus, pauseQueue, resumeQueue } from '../api/ghi';
import type { CollectorResult, AIAnalysisQueueStatus } from '../api/ghi';
import ModelManager from '../components/ModelManager';
import ArchivedReports from '../components/ArchivedReports';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

interface ServiceStatus {
  name: string;
  description: string;
  status: string;
}

interface TerminalProps {
  title: string;
  service: string;
  color: string;
  icon: React.ReactNode;
}

const Terminal = ({ title, service, color, icon }: TerminalProps) => {
  const [logs, setLogs] = useState<string[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isExpanded, setIsExpanded] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);
  const logsContainerRef = useRef<HTMLDivElement>(null);
  const logsEndRef = useRef<HTMLDivElement>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const { token } = useAuth();

  const scrollToBottom = useCallback(() => {
    if (autoScroll && logsEndRef.current) {
      logsEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [autoScroll]);

  useEffect(() => {
    scrollToBottom();
  }, [logs, scrollToBottom]);

  // Detect manual scroll to disable auto-scroll
  const handleScroll = useCallback(() => {
    if (!logsContainerRef.current) return;
    const { scrollTop, scrollHeight, clientHeight } = logsContainerRef.current;
    const isAtBottom = scrollHeight - scrollTop - clientHeight < 50;
    setAutoScroll(isAtBottom);
  }, []);

  const fetchLogs = useCallback(async () => {
    try {
      setError(null);
      const response = await fetch(
        `${API_BASE_URL}/api/v1/devtools/logs-snapshot/${service}?lines=100`,
        { headers: { Authorization: `Bearer ${token}` } }
      );
      const data = await response.json();
      if (data.error) {
        setError(data.error);
      } else {
        setLogs(data.logs || []);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to fetch logs');
    }
  }, [service, token]);

  const startStreaming = useCallback(async () => {
    if (isStreaming) return;

    setIsStreaming(true);
    setError(null);
    abortControllerRef.current = new AbortController();

    try {
      const response = await fetch(
        `${API_BASE_URL}/api/v1/devtools/logs/${service}?lines=50`,
        {
          headers: { Authorization: `Bearer ${token}` },
          signal: abortControllerRef.current.signal
        }
      );

      const reader = response.body?.getReader();
      const decoder = new TextDecoder();

      if (reader) {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          const text = decoder.decode(value);
          const lines = text.split('\n\n').filter(Boolean);

          for (const line of lines) {
            if (line.startsWith('data: ')) {
              const logLine = line.slice(6).trim();
              if (logLine && logLine !== '[keepalive]') {
                setLogs(prev => [...prev.slice(-500), logLine]);
              }
            }
          }
        }
      }
    } catch (err: any) {
      if (err.name !== 'AbortError') {
        setError(err.message || 'Stream error');
      }
    } finally {
      setIsStreaming(false);
    }
  }, [service, token, isStreaming]);

  const stopStreaming = useCallback(() => {
    abortControllerRef.current?.abort();
    setIsStreaming(false);
  }, []);

  const clearLogs = () => setLogs([]);

  useEffect(() => {
    fetchLogs();
  }, [fetchLogs]);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  const colorClasses: Record<string, { border: string; text: string; bg: string; glow: string }> = {
    teal: {
      border: 'border-ghi-teal/30',
      text: 'text-ghi-teal',
      bg: 'bg-ghi-teal',
      glow: 'shadow-[0_0_10px_#00F2FF]'
    },
    purple: {
      border: 'border-purple-500/30',
      text: 'text-purple-400',
      bg: 'bg-purple-500',
      glow: 'shadow-[0_0_10px_#A855F7]'
    },
    orange: {
      border: 'border-orange-500/30',
      text: 'text-orange-400',
      bg: 'bg-orange-500',
      glow: 'shadow-[0_0_10px_#F97316]'
    }
  };

  const colors = colorClasses[color] || colorClasses.teal;

  // Calculate height based on expanded state
  const terminalHeight = isExpanded ? 'h-[500px]' : 'h-[280px]';

  return (
    <div className={`glass-panel rounded-2xl border ${colors.border} flex flex-col ${terminalHeight} transition-all duration-300`}>
      {/* Terminal Header */}
      <div className={`px-4 py-2 border-b ${colors.border} flex items-center justify-between flex-shrink-0`}>
        <div className="flex items-center gap-2">
          <div className={`${colors.text}`}>{icon}</div>
          <span className={`text-[9px] font-black uppercase tracking-[0.15em] ${colors.text}`}>
            {title}
          </span>
          <div className={`w-1.5 h-1.5 rounded-full ${isStreaming ? `${colors.bg} animate-pulse ${colors.glow}` : 'bg-slate-600'}`}></div>
          <span className="text-[8px] text-slate-500 font-mono">{logs.length} lines</span>
        </div>
        <div className="flex items-center gap-1">
          <button
            onClick={() => setIsExpanded(!isExpanded)}
            className="px-2 py-1 text-[8px] font-bold uppercase tracking-widest text-slate-400 hover:text-white bg-white/5 hover:bg-white/10 rounded transition-all"
            title={isExpanded ? 'Collapse' : 'Expand'}
          >
            {isExpanded ? '▼' : '▲'}
          </button>
          <button
            onClick={fetchLogs}
            className="px-2 py-1 text-[8px] font-bold uppercase tracking-widest text-slate-400 hover:text-white bg-white/5 hover:bg-white/10 rounded transition-all"
          >
            Refresh
          </button>
          {isStreaming ? (
            <button
              onClick={stopStreaming}
              className="px-2 py-1 text-[8px] font-bold uppercase tracking-widest text-ghi-critical hover:text-white bg-ghi-critical/10 hover:bg-ghi-critical/20 rounded transition-all"
            >
              Stop
            </button>
          ) : (
            <button
              onClick={startStreaming}
              className={`px-2 py-1 text-[8px] font-bold uppercase tracking-widest ${colors.text} hover:text-white bg-white/5 hover:bg-white/10 rounded transition-all`}
            >
              Stream
            </button>
          )}
          <button
            onClick={clearLogs}
            className="px-2 py-1 text-[8px] font-bold uppercase tracking-widest text-slate-400 hover:text-white bg-white/5 hover:bg-white/10 rounded transition-all"
          >
            Clear
          </button>
        </div>
      </div>

      {/* Terminal Body - Fixed height with internal scroll */}
      <div
        ref={logsContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto overflow-x-hidden p-3 font-mono text-[10px] leading-tight custom-scrollbar bg-black/40 min-h-0"
      >
        {error && (
          <div className="text-ghi-critical mb-2 font-bold text-[9px]">[ERROR] {error}</div>
        )}
        {logs.length === 0 && !error && (
          <div className="text-slate-500 text-[9px]">No logs available. Click "Stream" to start live streaming.</div>
        )}
        {logs.map((line, i) => (
          <div
            key={i}
            className={`py-0.5 whitespace-pre-wrap break-all ${line.includes('ERROR') || line.includes('error') ? 'text-ghi-critical' :
                line.includes('WARNING') || line.includes('warning') ? 'text-ghi-warning' :
                  line.includes('INFO') ? 'text-slate-400' :
                    'text-slate-300'
              }`}
          >
            {line}
          </div>
        ))}
        <div ref={logsEndRef} />
      </div>

      {/* Auto-scroll indicator */}
      {!autoScroll && logs.length > 10 && (
        <button
          onClick={() => {
            setAutoScroll(true);
            logsEndRef.current?.scrollIntoView({ behavior: 'smooth' });
          }}
          className={`absolute bottom-2 right-2 px-2 py-1 text-[8px] font-bold uppercase ${colors.text} bg-black/80 rounded border ${colors.border} hover:bg-black/90 transition-all`}
        >
          ↓ Latest
        </button>
      )}
    </div>
  );
};

const BackendIcon = () => (
  <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M5 12h14M5 12a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v4a2 2 0 01-2 2M5 12a2 2 0 00-2 2v4a2 2 0 002 2h14a2 2 0 002-2v-4a2 2 0 00-2-2m-2-4h.01M17 16h.01" />
  </svg>
);

const AIIcon = () => (
  <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
  </svg>
);

const ScraperIcon = () => (
  <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M21 12a9 9 0 01-9 9m9-9a9 9 0 00-9-9m9 9H3m9 9a9 9 0 01-9-9m9 9c1.657 0 3-4.03 3-9s-1.343-9-3-9m0 18c-1.657 0-3-4.03-3-9s1.343-9 3-9m-9 9a9 9 0 019-9" />
  </svg>
);

const CollectorIcon = () => (
  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M4 7v10c0 2.21 3.582 4 8 4s8-1.79 8-4V7M4 7c0 2.21 3.582 4 8 4s8-1.79 8-4M4 7c0-2.21 3.582-4 8-4s8 1.79 8 4m0 5c0 2.21-3.582 4-8 4s-8-1.79-8-4" />
  </svg>
);

const DevCenter = () => {
  const [services, setServices] = useState<ServiceStatus[]>([]);
  const [isPolling, setIsPolling] = useState(false);
  const [pollResults, setPollResults] = useState<CollectorResult[] | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [collectorsStatus, setCollectorsStatus] = useState<Record<string, any>>({});
  const [queueStatus, setQueueStatus] = useState<AIAnalysisQueueStatus | null>(null);
  const [isTogglingQueue, setIsTogglingQueue] = useState(false);
  const { token } = useAuth();

  const handlePollAllCollectors = async () => {
    setIsPolling(true);
    setPollError(null);
    setPollResults(null);

    try {
      const response = await pollAllCollectors();
      setPollResults(response.results);
      // Refresh collector status after poll
      fetchCollectorsStatus();
    } catch (err: any) {
      setPollError(err.message || 'Failed to poll collectors');
    } finally {
      setIsPolling(false);
    }
  };

  const fetchCollectorsStatus = async () => {
    try {
      const response = await getCollectorsStatus();
      setCollectorsStatus(response.collectors || {});
    } catch (err) {
      console.error('Failed to fetch collectors status:', err);
    }
  };

  const fetchQueueStatus = async () => {
    try {
      const status = await getAIAnalysisQueueStatus();
      setQueueStatus(status);
    } catch (err) {
      console.error('Failed to fetch queue status:', err);
    }
  };

  const handleToggleQueue = async () => {
    if (!queueStatus) return;

    setIsTogglingQueue(true);
    try {
      if (queueStatus.status === 'running') {
        await pauseQueue();
      } else {
        await resumeQueue();
      }
      await fetchQueueStatus();
    } catch (err: any) {
      alert(err.message || 'Failed to toggle queue');
    } finally {
      setIsTogglingQueue(false);
    }
  };

  useEffect(() => {
    const fetchStatus = async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/api/v1/devtools/status`, {
          headers: { Authorization: `Bearer ${token}` }
        });
        const data = await response.json();
        setServices(data.services || []);
      } catch (err) {
        console.error('Failed to fetch service status:', err);
      }
    };

    fetchStatus();
    fetchCollectorsStatus();
    fetchQueueStatus();
    const interval = setInterval(fetchStatus, 30000);
    const collectorInterval = setInterval(fetchCollectorsStatus, 60000);
    const queueInterval = setInterval(fetchQueueStatus, 15000);
    return () => {
      clearInterval(interval);
      clearInterval(collectorInterval);
      clearInterval(queueInterval);
    };
  }, [token]);

  return (
    <div className="space-y-4 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      {/* Services Status Bar */}
      <div className="glass-panel rounded-xl p-3 border border-ghi-blue/10">
        <div className="flex items-center gap-4 flex-wrap">
          <span className="text-[9px] font-black uppercase tracking-[0.15em] text-slate-500">Services</span>
          <div className="flex gap-4 flex-wrap">
            {services.map(svc => (
              <div key={svc.name} className="flex items-center gap-1.5">
                <div className={`w-1.5 h-1.5 rounded-full ${svc.status === 'running' ? 'bg-ghi-success shadow-[0_0_6px_#39FF14]' :
                    svc.status === 'healthy' ? 'bg-ghi-success shadow-[0_0_6px_#39FF14]' :
                      'bg-ghi-critical shadow-[0_0_6px_#FF3131]'
                  }`}></div>
                <span className="text-[8px] font-bold uppercase tracking-widest text-slate-400">
                  {svc.description}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Data Collectors Control Panel */}
      <div className="glass-panel rounded-xl p-4 border border-ghi-blue/10">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <div className="text-ghi-teal"><CollectorIcon /></div>
            <span className="text-[9px] font-black uppercase tracking-[0.15em] text-slate-400">Data Collectors</span>
          </div>
          <button
            onClick={handlePollAllCollectors}
            disabled={isPolling}
            className={`px-4 py-2 text-[10px] font-bold uppercase tracking-widest rounded-lg transition-all ${isPolling
                ? 'bg-slate-700 text-slate-500 cursor-not-allowed'
                : 'bg-ghi-teal/20 text-ghi-teal hover:bg-ghi-teal/30 border border-ghi-teal/30'
              }`}
          >
            {isPolling ? (
              <span className="flex items-center gap-2">
                <svg className="animate-spin h-3 w-3" viewBox="0 0 24 24">
                  <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
                  <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                </svg>
                Polling...
              </span>
            ) : (
              'Poll All Collectors'
            )}
          </button>
        </div>

        {/* Collector Status Grid */}
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-3">
          {Object.entries(collectorsStatus).map(([name, status]: [string, any]) => {
            // Determine status: error (red), working (green), or inactive (gray)
            const hasError = status.last_error && status.last_error.trim() !== '';
            const isWorking = status.enabled && !hasError && status.last_poll;
            const statusColor = hasError
              ? 'bg-ghi-critical shadow-[0_0_6px_#FF3131]'
              : isWorking
                ? 'bg-ghi-success shadow-[0_0_6px_#39FF14]'
                : 'bg-slate-600';
            const borderColor = hasError
              ? 'border-ghi-critical/30'
              : isWorking
                ? 'border-ghi-success/30'
                : 'border-white/5';
            const textColor = hasError
              ? 'text-ghi-critical'
              : isWorking
                ? 'text-ghi-success'
                : 'text-slate-500';

            return (
              <div
                key={name}
                className={`bg-black/30 rounded-lg p-2 border ${borderColor} transition-all`}
                title={hasError ? `Error: ${status.last_error}` : status.last_poll ? `Last poll: ${new Date(status.last_poll).toLocaleString()}` : 'Never polled'}
              >
                <div className="text-[8px] font-bold uppercase tracking-widest text-slate-500 mb-1">{name}</div>
                <div className="flex items-center gap-1.5">
                  <div className={`w-1.5 h-1.5 rounded-full ${statusColor}`} />
                  <span className={`text-[9px] font-bold ${textColor}`}>
                    {hasError
                      ? 'Error'
                      : status.last_poll
                        ? new Date(status.last_poll).toLocaleTimeString()
                        : 'Never'}
                  </span>
                </div>
                {hasError && (
                  <div className="text-[7px] text-ghi-critical/80 mt-1 truncate" title={status.last_error}>
                    {status.last_error.length > 30 ? `${status.last_error.substring(0, 30)}...` : status.last_error}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Poll Results */}
        {pollError && (
          <div className="bg-ghi-critical/10 border border-ghi-critical/30 rounded-lg p-3 text-[10px] text-ghi-critical">
            {pollError}
          </div>
        )}

        {pollResults && (
          <div className="bg-black/30 rounded-lg p-3 border border-white/5">
            <div className="text-[8px] font-bold uppercase tracking-widest text-slate-500 mb-2">Poll Results</div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2">
              {pollResults.map((result, i) => (
                <div key={i} className={`p-2 rounded border ${result.success
                    ? 'bg-ghi-success/10 border-ghi-success/30'
                    : 'bg-ghi-critical/10 border-ghi-critical/30'
                  }`}>
                  <div className="text-[9px] font-bold text-slate-300">{result.source}</div>
                  {result.success ? (
                    <div className="text-[8px] text-ghi-success">
                      +{result.new_signals || 0} new signals
                    </div>
                  ) : (
                    <div className="text-[8px] text-ghi-critical truncate" title={result.error}>
                      {result.error}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* AI Analysis Queue Control */}
      <div className="glass-panel rounded-xl p-4 border border-purple-500/10">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="text-purple-400">
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M9 3v2m6-2v2M9 19v2m6-2v2M5 9H3m2 6H3m18-6h-2m2 6h-2M7 19h10a2 2 0 002-2V7a2 2 0 00-2-2H7a2 2 0 00-2 2v10a2 2 0 002 2zM9 9h6v6H9V9z" />
              </svg>
            </div>
            <span className="text-[9px] font-black uppercase tracking-[0.15em] text-slate-400">AI Analysis Queue</span>
            {queueStatus && (
              <>
                <div className={`w-1.5 h-1.5 rounded-full ${
                  queueStatus.status === 'running' ? 'bg-ghi-success shadow-[0_0_6px_#39FF14]' :
                  queueStatus.status === 'paused' ? 'bg-ghi-warning shadow-[0_0_6px_#FFDD00]' :
                  'bg-slate-600'
                }`}></div>
                <span className="text-[8px] text-slate-500 font-mono">
                  {queueStatus.queue_size}/{queueStatus.max_size} queued
                </span>
              </>
            )}
          </div>
          <button
            onClick={handleToggleQueue}
            disabled={isTogglingQueue || !queueStatus}
            className={`px-4 py-2 text-[10px] font-bold uppercase tracking-widest rounded-lg transition-all ${
              isTogglingQueue || !queueStatus
                ? 'bg-slate-700 text-slate-500 cursor-not-allowed'
                : queueStatus.status === 'running'
                ? 'bg-ghi-warning/20 text-ghi-warning hover:bg-ghi-warning/30 border border-ghi-warning/30'
                : 'bg-ghi-success/20 text-ghi-success hover:bg-ghi-success/30 border border-ghi-success/30'
            }`}
          >
            {isTogglingQueue ? (
              <span className="flex items-center gap-2">
                <svg className="animate-spin h-3 w-3" viewBox="0 0 24 24">
                  <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
                  <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                </svg>
                {queueStatus?.status === 'running' ? 'Pausing...' : 'Resuming...'}
              </span>
            ) : queueStatus?.status === 'running' ? (
              '⏸ Pause Queue'
            ) : (
              '▶ Resume Queue'
            )}
          </button>
        </div>
      </div>

      {/* AI Model Manager */}
      <ModelManager />

      {/* Archived Reports */}
      <ArchivedReports />

      {/* Terminal Grid - Each terminal has its own fixed height */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="relative">
          <Terminal
            title="Backend API"
            service="backend"
            color="teal"
            icon={<BackendIcon />}
          />
        </div>
        <div className="relative">
          <Terminal
            title="PandiQ AI"
            service="ai"
            color="purple"
            icon={<AIIcon />}
          />
        </div>
        <div className="relative">
          <Terminal
            title="Beacon Scraper"
            service="scraper"
            color="orange"
            icon={<ScraperIcon />}
          />
        </div>
      </div>
    </div>
  );
};

export default DevCenter;
