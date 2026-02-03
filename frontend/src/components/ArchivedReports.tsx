import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { getArchivedAssessments, getSignal, reopenArchivedAssessment } from '../api/ghi';
import type { Assessment, Signal } from '../types';

const ArchivedReports = () => {
  const navigate = useNavigate();
  const [assessments, setAssessments] = useState<Assessment[]>([]);
  const [signalMap, setSignalMap] = useState<Record<string, Signal>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  const [hasMore, setHasMore] = useState(true);
  const [reopeningId, setReopeningId] = useState<string | null>(null);

  const PAGE_SIZE = 20;

  const loadArchivedAssessments = async (pageNum: number) => {
    try {
      setLoading(true);
      setError(null);
      const data = await getArchivedAssessments(pageNum * PAGE_SIZE, PAGE_SIZE);

      if (pageNum === 0) {
        setAssessments(data);
      } else {
        setAssessments(prev => [...prev, ...data]);
      }

      setHasMore(data.length === PAGE_SIZE);

      // Load signal details for each assessment
      const newSignalMap: Record<string, Signal> = { ...signalMap };
      for (const assessment of data) {
        if (!newSignalMap[assessment.signal_id]) {
          try {
            const signal = await getSignal(assessment.signal_id);
            newSignalMap[assessment.signal_id] = signal;
          } catch (err) {
            console.error(`Failed to load signal ${assessment.signal_id}:`, err);
          }
        }
      }
      setSignalMap(newSignalMap);
    } catch (err: any) {
      setError(err.message || 'Failed to load archived assessments');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadArchivedAssessments(0);
  }, []);

  const handleReopenAssessment = async (assessmentId: string) => {
    try {
      setReopeningId(assessmentId);
      await reopenArchivedAssessment(assessmentId);
      // Remove from archived list and navigate to assessment
      setAssessments(prev => prev.filter(a => a.id !== assessmentId));

      // Find the associated signal ID
      const assessment = assessments.find(a => a.id === assessmentId);
      if (assessment) {
        navigate(`/assessments/${assessment.signal_id}`);
      }
    } catch (err: any) {
      alert(err.message || 'Failed to reopen assessment');
    } finally {
      setReopeningId(null);
    }
  };

  const handleLoadMore = () => {
    setPage(prev => prev + 1);
    loadArchivedAssessments(page + 1);
  };

  return (
    <div className="glass-panel rounded-2xl border border-ghi-teal/10 p-6 space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <div className="w-2 h-2 rounded-full bg-ghi-teal shadow-[0_0_8px_#00F2FF]"></div>
          <h3 className="text-[11px] font-black uppercase tracking-[0.15em] text-ghi-teal">
            Archived Reports
          </h3>
          <span className="text-[9px] text-slate-500 font-bold">({assessments.length})</span>
        </div>
      </div>

      {error && (
        <div className="bg-ghi-critical/10 border border-ghi-critical/30 rounded-lg p-3 text-[10px] text-ghi-critical">
          {error}
        </div>
      )}

      {assessments.length === 0 && !loading && !error && (
        <div className="text-center py-8">
          <p className="text-slate-500 text-[10px] uppercase tracking-widest font-bold">
            No archived assessments yet
          </p>
        </div>
      )}

      {/* Assessment List */}
      <div className="space-y-2 max-h-[400px] overflow-y-auto custom-scrollbar">
        {assessments.map((assessment) => {
          const signal = signalMap[assessment.signal_id];
          const completedDate = assessment.completed_at
            ? new Date(assessment.completed_at).toLocaleDateString()
            : 'Unknown';

          return (
            <div
              key={assessment.id}
              className="bg-black/20 border border-white/5 rounded-lg p-3 hover:border-ghi-teal/20 transition-all"
            >
              <div className="flex items-start justify-between mb-2">
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-[10px] font-black text-white uppercase tracking-wider">
                      {signal?.disease || 'Unknown Disease'}
                    </span>
                    <span className="text-[8px] text-slate-500">
                      {signal?.country || 'Unknown'}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 text-[9px] text-slate-400">
                    <span>
                      {assessment.assessment_type === 'IHR Annex 2' ? '📋 IHR Annex 2' : '📊 RRA'}
                    </span>
                    <span>•</span>
                    <span>{completedDate}</span>
                  </div>
                </div>
                <span
                  className={`text-[9px] font-black uppercase tracking-wider px-2 py-1 rounded ${
                    assessment.outcome_decision === 'escalate'
                      ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                      : 'bg-slate-700/30 text-slate-400 border border-slate-600/30'
                  }`}
                >
                  {assessment.outcome_decision === 'escalate' ? '⚠ Escalated' : '✓ Archived'}
                </span>
              </div>

              {assessment.outcome_justification && (
                <p className="text-[9px] text-slate-400 mb-2 line-clamp-2 italic">
                  "{assessment.outcome_justification}"
                </p>
              )}

              <button
                onClick={() => handleReopenAssessment(assessment.id)}
                disabled={reopeningId === assessment.id}
                className="w-full px-3 py-2 bg-ghi-blue/10 hover:bg-ghi-blue/20 text-ghi-blue text-[9px] font-black uppercase tracking-[0.1em] rounded transition-all border border-ghi-blue/30 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {reopeningId === assessment.id ? '🔄 Re-opening...' : '↩ Re-assess'}
              </button>
            </div>
          );
        })}
      </div>

      {/* Load More Button */}
      {hasMore && (
        <button
          onClick={handleLoadMore}
          disabled={loading}
          className="w-full px-4 py-2 bg-white/5 hover:bg-white/10 text-slate-400 hover:text-white text-[9px] font-bold uppercase tracking-widest rounded-lg transition-all disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {loading ? 'Loading...' : 'Load More'}
        </button>
      )}
    </div>
  );
};

export default ArchivedReports;
