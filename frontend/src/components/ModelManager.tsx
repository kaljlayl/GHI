import { useState, useEffect, useCallback } from 'react';
import {
  fetchModelStatus,
  loadStudentModel,
  unloadStudentModel,
  loadTeacherModel,
  unloadTeacherModel,
} from '../api/ghi';
import type { ModelStatus } from '../api/ghi';

interface ModelCardProps {
  name: string;
  displayName: string;
  modelName: string | null;
  loaded: boolean;
  loading: boolean;
  onLoad: () => void;
  onUnload: () => void;
}

function ModelCard({ name, displayName, modelName, loaded, loading, onLoad, onUnload }: ModelCardProps) {
  return (
    <div className="glass-panel p-4 rounded-xl border border-ghi-blue/10 hover:border-ghi-blue/30 transition-all duration-300">
      {/* Model header */}
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <div
            className={`w-2 h-2 rounded-full ${
              loaded
                ? 'bg-ghi-teal shadow-[0_0_6px_#00F2FF] animate-pulse'
                : 'bg-slate-600'
            }`}
          />
          <span className="text-xs font-bold text-slate-400 uppercase tracking-wider">
            {name}
          </span>
        </div>
        <span
          className={`text-[10px] font-black px-2 py-0.5 rounded ${
            loaded
              ? 'bg-ghi-teal/20 text-ghi-teal'
              : 'bg-slate-700/50 text-slate-500'
          }`}
        >
          {loaded ? 'LOADED' : 'UNLOADED'}
        </span>
      </div>

      {/* Model name */}
      <p className="text-white text-sm font-bold mb-1">{displayName}</p>
      {modelName && (
        <p className="text-slate-500 text-[10px] font-mono mb-3 truncate" title={modelName}>
          {modelName}
        </p>
      )}
      {!modelName && <p className="text-slate-600 text-[10px] mb-3">Not loaded</p>}

      {/* Action button */}
      <button
        onClick={loaded ? onUnload : onLoad}
        disabled={loading}
        className={`
          w-full py-2 px-3 rounded-lg text-[10px] font-black uppercase tracking-wider
          transition-all duration-300 disabled:opacity-50 disabled:cursor-not-allowed
          ${
            loaded
              ? 'bg-ghi-critical/20 border border-ghi-critical/40 text-ghi-critical hover:bg-ghi-critical/30'
              : 'bg-ghi-teal/20 border border-ghi-teal/40 text-ghi-teal hover:bg-ghi-teal/30'
          }
        `}
      >
        {loading ? (
          <span className="flex items-center justify-center gap-2">
            <svg className="w-3 h-3 animate-spin" viewBox="0 0 24 24">
              <circle
                className="opacity-25"
                cx="12"
                cy="12"
                r="10"
                stroke="currentColor"
                strokeWidth="4"
                fill="none"
              />
              <path
                className="opacity-75"
                fill="currentColor"
                d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z"
              />
            </svg>
            {loaded ? 'Unloading...' : 'Loading...'}
          </span>
        ) : loaded ? (
          'Unload Model'
        ) : (
          'Load Model'
        )}
      </button>
    </div>
  );
}

export default function ModelManager() {
  const [status, setStatus] = useState<ModelStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [studentLoading, setStudentLoading] = useState(false);
  const [teacherLoading, setTeacherLoading] = useState(false);

  const refreshStatus = useCallback(async () => {
    try {
      const data = await fetchModelStatus();
      setStatus(data);
      setError(null);
    } catch (err) {
      setError('AI Service unavailable');
      setStatus(null);
    }
  }, []);

  useEffect(() => {
    refreshStatus();
    const interval = setInterval(refreshStatus, 10000); // Refresh every 10s
    return () => clearInterval(interval);
  }, [refreshStatus]);

  const handleLoadStudent = async () => {
    setStudentLoading(true);
    try {
      await loadStudentModel();
      await refreshStatus();
    } catch (err) {
      setError('Failed to load student model');
    } finally {
      setStudentLoading(false);
    }
  };

  const handleUnloadStudent = async () => {
    setStudentLoading(true);
    try {
      await unloadStudentModel();
      await refreshStatus();
    } catch (err) {
      setError('Failed to unload student model');
    } finally {
      setStudentLoading(false);
    }
  };

  const handleLoadTeacher = async () => {
    setTeacherLoading(true);
    try {
      await loadTeacherModel();
      await refreshStatus();
    } catch (err) {
      setError('Failed to load teacher model');
    } finally {
      setTeacherLoading(false);
    }
  };

  const handleUnloadTeacher = async () => {
    setTeacherLoading(true);
    try {
      await unloadTeacherModel();
      await refreshStatus();
    } catch (err) {
      setError('Failed to unload teacher model');
    } finally {
      setTeacherLoading(false);
    }
  };

  // Calculate GPU memory percentage
  const gpuUsagePercent = status
    ? Math.round((status.gpu_memory_used_gb / status.gpu_memory_total_gb) * 100)
    : 0;

  return (
    <div className="glass-panel p-6 rounded-2xl border border-ghi-blue/10 relative overflow-hidden">
      {/* Background glow */}
      <div className="absolute top-0 right-0 w-32 h-32 bg-ghi-purple/5 blur-3xl rounded-full -mr-16 -mt-16" />

      {/* Header */}
      <div className="flex items-center justify-between mb-4 relative z-10">
        <div>
          <p className="text-slate-500 text-[10px] font-black tracking-[0.2em] uppercase">
            Model Manager
          </p>
          <h3 className="text-lg font-black text-white tracking-tight">GPU Resources</h3>
        </div>
        <button
          onClick={refreshStatus}
          className="p-2 rounded-lg bg-slate-800/50 hover:bg-slate-700/50 transition-colors"
          title="Refresh status"
        >
          <svg className="w-4 h-4 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
            />
          </svg>
        </button>
      </div>

      {/* Error state */}
      {error && (
        <div className="mb-4 p-3 rounded-lg bg-ghi-critical/10 border border-ghi-critical/30">
          <p className="text-ghi-critical text-xs font-bold">{error}</p>
        </div>
      )}

      {/* GPU Memory Bar */}
      {status && (
        <div className="mb-5 relative z-10">
          <div className="flex items-center justify-between text-[10px] mb-1.5">
            <span className="text-slate-500 font-bold">VRAM Usage</span>
            <span className="text-white font-mono">
              {status.gpu_memory_used_gb.toFixed(1)} / {status.gpu_memory_total_gb.toFixed(1)} GB
            </span>
          </div>
          <div className="h-2 bg-slate-800 rounded-full overflow-hidden">
            <div
              className={`h-full rounded-full transition-all duration-500 ${
                gpuUsagePercent > 90
                  ? 'bg-ghi-critical'
                  : gpuUsagePercent > 70
                  ? 'bg-ghi-warning'
                  : 'bg-ghi-teal'
              }`}
              style={{ width: `${gpuUsagePercent}%` }}
            />
          </div>
          <div className="flex items-center justify-between text-[10px] mt-1">
            <span className="text-slate-600">
              {status.gpu_memory_free_gb.toFixed(1)} GB free
            </span>
            <span
              className={`font-bold ${
                gpuUsagePercent > 90
                  ? 'text-ghi-critical'
                  : gpuUsagePercent > 70
                  ? 'text-ghi-warning'
                  : 'text-ghi-teal'
              }`}
            >
              {gpuUsagePercent}%
            </span>
          </div>
        </div>
      )}

      {/* Model cards */}
      {status ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 relative z-10">
          <ModelCard
            name="Student"
            displayName="Llama-3.1-8B-Instruct"
            modelName={status.student_model_name}
            loaded={status.student_model_loaded}
            loading={studentLoading}
            onLoad={handleLoadStudent}
            onUnload={handleUnloadStudent}
          />
          <ModelCard
            name="Teacher"
            displayName="DeepSeek-R1-Distill-Llama-8B"
            modelName={status.teacher_model_name}
            loaded={status.teacher_model_loaded}
            loading={teacherLoading}
            onLoad={handleLoadTeacher}
            onUnload={handleUnloadTeacher}
          />
        </div>
      ) : (
        !error && (
          <div className="flex items-center justify-center py-8">
            <div className="flex items-center gap-2 text-slate-500">
              <svg className="w-4 h-4 animate-spin" viewBox="0 0 24 24">
                <circle
                  className="opacity-25"
                  cx="12"
                  cy="12"
                  r="10"
                  stroke="currentColor"
                  strokeWidth="4"
                  fill="none"
                />
                <path
                  className="opacity-75"
                  fill="currentColor"
                  d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z"
                />
              </svg>
              <span className="text-xs font-bold">Loading status...</span>
            </div>
          </div>
        )
      )}
    </div>
  );
}
