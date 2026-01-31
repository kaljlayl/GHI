import { useState, useEffect } from 'react';

export default function AIStatusInline() {
  const [isActive, setIsActive] = useState(false);
  const [loading, setLoading] = useState(true);

  const checkAIStatus = async () => {
    try {
      const response = await fetch('http://localhost:8001/health');
      setIsActive(response.ok);
    } catch (error) {
      setIsActive(false);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    checkAIStatus();
    const interval = setInterval(checkAIStatus, 30000); // Check every 30s
    return () => clearInterval(interval);
  }, []);

  return (
    <div className="flex items-center gap-2">
      <div
        className={`w-2 h-2 rounded-full ${
          isActive
            ? 'bg-ghi-teal shadow-[0_0_8px_#00F2FF] animate-pulse'
            : 'bg-slate-600'
        }`}
      ></div>
      <p className="text-slate-500 text-[10px] font-bold uppercase tracking-widest">
        Neural Link:{' '}
        <span className={isActive ? 'text-ghi-teal' : 'text-slate-600'}>
          {loading ? '...' : isActive ? 'Active' : 'Offline'}
        </span>
      </p>
    </div>
  );
}
