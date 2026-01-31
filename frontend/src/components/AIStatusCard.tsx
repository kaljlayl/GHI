import { useState, useEffect } from 'react';

interface AIStatus {
  is_active: boolean;
  model_name?: string;
  last_check?: string;
}

export default function AIStatusCard() {
  const [status, setStatus] = useState<AIStatus>({ is_active: false });
  const [loading, setLoading] = useState(true);
  const [toggling, setToggling] = useState(false);

  const checkAIStatus = async () => {
    try {
      const response = await fetch('http://localhost:8001/health');
      if (response.ok) {
        const data = await response.json();
        setStatus({
          is_active: true,
          model_name: data.model || 'PandemIQ-Llama',
          last_check: new Date().toISOString(),
        });
      } else {
        setStatus({ is_active: false });
      }
    } catch (error) {
      setStatus({ is_active: false });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    checkAIStatus();
    const interval = setInterval(checkAIStatus, 30000); // Check every 30s
    return () => clearInterval(interval);
  }, []);

  const toggleAI = async () => {
    setToggling(true);
    try {
      // Note: This would require backend API endpoints to start/stop AI service
      // For now, just refresh the status
      await checkAIStatus();
    } finally {
      setToggling(false);
    }
  };

  return (
    <div className="glass-panel p-6 rounded-2xl border border-ghi-blue/10 relative overflow-hidden group hover:border-ghi-blue/30 transition-all duration-500">
      {/* Background glow effect */}
      <div className="absolute top-0 right-0 w-24 h-24 bg-ghi-teal/5 blur-3xl rounded-full -mr-12 -mt-12 group-hover:bg-ghi-teal/10 transition-colors"></div>

      {/* Header with label */}
      <p className="text-slate-500 text-[10px] font-black tracking-[0.2em] uppercase mb-3 relative z-10">
        Neural Link
      </p>

      {/* Status display */}
      <div className="flex items-end justify-between relative z-10 mb-4">
        <div className="flex items-center gap-3">
          {/* Pulsing indicator dot */}
          <div
            className={`w-2.5 h-2.5 rounded-full ${
              status.is_active
                ? 'bg-ghi-teal shadow-[0_0_8px_#00F2FF] animate-pulse'
                : 'bg-slate-600'
            }`}
          ></div>

          {/* Status text */}
          <h3 className="text-2xl font-black text-white tracking-tighter">
            {loading ? '...' : status.is_active ? 'ACTIVE' : 'OFFLINE'}
          </h3>
        </div>
      </div>

      {/* Model info */}
      {status.is_active && status.model_name && (
        <div className="text-[10px] text-slate-500 font-bold mb-3 relative z-10">
          Model: <span className="text-ghi-teal">{status.model_name}</span>
        </div>
      )}

      {/* Toggle button */}
      <button
        onClick={toggleAI}
        disabled={toggling}
        className={`
          w-full py-2 px-4 rounded-lg text-[10px] font-black uppercase tracking-wider
          transition-all duration-300 relative z-10
          ${
            status.is_active
              ? 'bg-ghi-critical/20 border border-ghi-critical/50 text-ghi-critical hover:bg-ghi-critical/30 hover:shadow-[0_0_12px_rgba(255,71,87,0.3)]'
              : 'bg-ghi-teal/20 border border-ghi-teal/50 text-ghi-teal hover:bg-ghi-teal/30 hover:shadow-[0_0_12px_rgba(0,242,255,0.3)]'
          }
        `}
      >
        {toggling
          ? 'CHECKING...'
          : status.is_active
          ? 'AI ENABLED'
          : 'AI DISABLED'}
      </button>
    </div>
  );
}
