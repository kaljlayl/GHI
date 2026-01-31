import { useState, useEffect, useCallback } from 'react';
import { useLiveSignals } from '../hooks/useLiveSignals';
import type { Signal } from '../types';
import {
  generateComparison,
  submitPreference,
  fetchPreferenceStats,
  fetchPreferences,
  fetchTrainingJobs,
  fetchQueueStatus,
  startRewardModelTraining,
  startPPOTraining,
  type PreferencePair,
  type PreferenceStats,
  type TrainingJob,
  type QueueStatus,
  type GenerateComparisonResponse,
} from '../api/ghi';
import { useAuth } from '../contexts/AuthContext';

// ============== Comparison Card Component ==============
const ComparisonCard = ({
  comparison,
  onSubmit,
  isSubmitting,
}: {
  comparison: GenerateComparisonResponse;
  onSubmit: (preferred: 'A' | 'B' | 'E', notes?: string) => void;
  isSubmitting: boolean;
}) => {
  const [selected, setSelected] = useState<'A' | 'B' | 'E' | null>(null);
  const [notes, setNotes] = useState('');

  const handleSubmit = () => {
    if (selected) {
      onSubmit(selected, notes || undefined);
    }
  };

  return (
    <div className="glass-panel p-8 rounded-3xl border border-white/5">
      <div className="mb-6">
        <h3 className="text-xs font-black text-slate-500 uppercase tracking-widest mb-2">
          Context / Prompt
        </h3>
        <div className="p-4 rounded-xl bg-ghi-navy/50 border border-white/5 text-sm text-slate-300 whitespace-pre-wrap">
          {comparison.prompt}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-6 mb-6">
        {/* Response A */}
        <div
          onClick={() => setSelected('A')}
          className={`cursor-pointer p-6 rounded-2xl border-2 transition-all duration-300 ${
            selected === 'A'
              ? 'border-ghi-teal bg-ghi-teal/10 shadow-[0_0_20px_rgba(0,242,255,0.15)]'
              : 'border-white/10 hover:border-ghi-teal/30 hover:bg-ghi-teal/5'
          }`}
        >
          <div className="flex items-center gap-3 mb-4">
            <div
              className={`w-10 h-10 rounded-xl flex items-center justify-center text-lg font-black ${
                selected === 'A' ? 'bg-ghi-teal text-ghi-navy' : 'bg-white/5 text-slate-400'
              }`}
            >
              A
            </div>
            <span className="text-[10px] font-black text-slate-500 uppercase tracking-widest">
              Response A
            </span>
          </div>
          <div className="text-sm text-slate-300 whitespace-pre-wrap leading-relaxed max-h-64 overflow-y-auto">
            {comparison.response_a}
          </div>
        </div>

        {/* Response B */}
        <div
          onClick={() => setSelected('B')}
          className={`cursor-pointer p-6 rounded-2xl border-2 transition-all duration-300 ${
            selected === 'B'
              ? 'border-ghi-warning bg-ghi-warning/10 shadow-[0_0_20px_rgba(255,185,0,0.15)]'
              : 'border-white/10 hover:border-ghi-warning/30 hover:bg-ghi-warning/5'
          }`}
        >
          <div className="flex items-center gap-3 mb-4">
            <div
              className={`w-10 h-10 rounded-xl flex items-center justify-center text-lg font-black ${
                selected === 'B' ? 'bg-ghi-warning text-ghi-navy' : 'bg-white/5 text-slate-400'
              }`}
            >
              B
            </div>
            <span className="text-[10px] font-black text-slate-500 uppercase tracking-widest">
              Response B
            </span>
          </div>
          <div className="text-sm text-slate-300 whitespace-pre-wrap leading-relaxed max-h-64 overflow-y-auto">
            {comparison.response_b}
          </div>
        </div>
      </div>

      {/* Equal Option */}
      <div
        onClick={() => setSelected('E')}
        className={`cursor-pointer p-4 rounded-xl border-2 transition-all duration-300 mb-6 ${
          selected === 'E'
            ? 'border-slate-400 bg-slate-400/10'
            : 'border-white/10 hover:border-slate-400/30'
        }`}
      >
        <div className="flex items-center gap-3">
          <div
            className={`w-8 h-8 rounded-lg flex items-center justify-center text-sm font-black ${
              selected === 'E' ? 'bg-slate-400 text-ghi-navy' : 'bg-white/5 text-slate-400'
            }`}
          >
            =
          </div>
          <span className="text-[10px] font-black text-slate-500 uppercase tracking-widest">
            Both responses are equally good
          </span>
        </div>
      </div>

      {/* Notes */}
      <div className="mb-6">
        <label className="text-[10px] font-black text-slate-500 uppercase tracking-widest block mb-2">
          Notes (Optional)
        </label>
        <textarea
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Why did you choose this response?"
          className="w-full bg-ghi-navy/50 border border-white/10 rounded-xl p-4 text-sm text-slate-300 placeholder-slate-600 focus:border-ghi-teal/50 focus:outline-none resize-none"
          rows={2}
        />
      </div>

      {/* Submit Button */}
      <button
        onClick={handleSubmit}
        disabled={!selected || isSubmitting}
        className={`w-full py-4 rounded-xl text-[10px] font-black uppercase tracking-[0.2em] transition-all ${
          selected && !isSubmitting
            ? 'bg-ghi-teal/20 text-ghi-teal border border-ghi-teal/30 hover:bg-ghi-teal/30 hover:shadow-[0_0_20px_rgba(0,242,255,0.15)]'
            : 'bg-white/5 text-slate-600 border border-white/5 cursor-not-allowed'
        }`}
      >
        {isSubmitting ? 'Submitting...' : 'Submit Preference'}
      </button>
    </div>
  );
};

// ============== Signal Selector Component ==============
const SignalSelector = ({
  signals,
  selectedSignal,
  onSelect,
}: {
  signals: Signal[];
  selectedSignal: Signal | null;
  onSelect: (signal: Signal) => void;
}) => {
  return (
    <div className="glass-panel p-6 rounded-2xl border border-white/5 h-[400px] overflow-y-auto">
      <h3 className="text-[10px] font-black text-slate-500 uppercase tracking-widest mb-4">
        Select Signal for Comparison
      </h3>
      <div className="space-y-2">
        {signals.map((signal) => (
          <div
            key={signal.id}
            onClick={() => onSelect(signal)}
            className={`p-4 rounded-xl cursor-pointer transition-all ${
              selectedSignal?.id === signal.id
                ? 'bg-ghi-teal/10 border border-ghi-teal/30'
                : 'bg-white/[0.02] border border-white/5 hover:border-white/10'
            }`}
          >
            <div className="flex justify-between items-start mb-2">
              <span className="text-sm font-bold text-white">{signal.disease}</span>
              <span
                className={`px-2 py-0.5 rounded-md text-[8px] font-black uppercase ${
                  (signal.priority_score ?? 0) > 85
                    ? 'bg-ghi-critical/10 text-ghi-critical'
                    : 'bg-ghi-warning/10 text-ghi-warning'
                }`}
              >
                {Math.round(signal.priority_score ?? 0)}
              </span>
            </div>
            <p className="text-[10px] text-slate-500 uppercase tracking-wider">
              {signal.country} {signal.location ? `/ ${signal.location}` : ''}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
};

// ============== Stats Panel Component ==============
const StatsPanel = ({ stats }: { stats: PreferenceStats | null }) => {
  if (!stats) return null;

  const total = stats.total_preferences;
  const { A, B, E } = stats.preferences_by_choice;

  return (
    <div className="glass-panel p-6 rounded-2xl border border-white/5">
      <h3 className="text-[10px] font-black text-slate-500 uppercase tracking-widest mb-4">
        Preference Statistics
      </h3>
      <div className="grid grid-cols-4 gap-4">
        <div className="text-center">
          <p className="text-2xl font-black text-ghi-teal">{total}</p>
          <p className="text-[9px] text-slate-500 uppercase tracking-wider">Total</p>
        </div>
        <div className="text-center">
          <p className="text-2xl font-black text-ghi-teal">{A}</p>
          <p className="text-[9px] text-slate-500 uppercase tracking-wider">Prefer A</p>
        </div>
        <div className="text-center">
          <p className="text-2xl font-black text-ghi-warning">{B}</p>
          <p className="text-[9px] text-slate-500 uppercase tracking-wider">Prefer B</p>
        </div>
        <div className="text-center">
          <p className="text-2xl font-black text-slate-400">{E}</p>
          <p className="text-[9px] text-slate-500 uppercase tracking-wider">Equal</p>
        </div>
      </div>

      {/* Progress bar */}
      {total > 0 && (
        <div className="mt-4 h-2 rounded-full bg-white/5 overflow-hidden flex">
          <div
            className="h-full bg-ghi-teal"
            style={{ width: `${(A / total) * 100}%` }}
          />
          <div
            className="h-full bg-ghi-warning"
            style={{ width: `${(B / total) * 100}%` }}
          />
          <div
            className="h-full bg-slate-500"
            style={{ width: `${(E / total) * 100}%` }}
          />
        </div>
      )}

      <div className="mt-4 pt-4 border-t border-white/5">
        <div className="flex justify-between text-[10px]">
          <span className="text-slate-500">Recent (24h)</span>
          <span className="text-white font-bold">{stats.recent_count}</span>
        </div>
      </div>
    </div>
  );
};

// ============== Training Panel Component ==============
const TrainingPanel = ({
  jobs,
  queueStatus,
  stats,
  onStartRewardTraining,
  onStartPPOTraining,
}: {
  jobs: TrainingJob[];
  queueStatus: QueueStatus | null;
  stats: PreferenceStats | null;
  onStartRewardTraining: () => void;
  onStartPPOTraining: () => void;
}) => {
  const { user } = useAuth();
  const canTrain = user?.role === 'Admin' || user?.role === 'Director';
  const availableSamples = stats ? stats.total_preferences : 0;
  const hasEnoughData = availableSamples >= 100;

  return (
    <div className="glass-panel p-6 rounded-2xl border border-white/5">
      <h3 className="text-[10px] font-black text-slate-500 uppercase tracking-widest mb-4">
        RLHF Training
      </h3>

      {/* Queue Status */}
      {queueStatus && (
        <div className="grid grid-cols-4 gap-3 mb-6">
          <div className="p-3 rounded-xl bg-white/[0.02] border border-white/5 text-center">
            <p className="text-lg font-black text-ghi-warning">{queueStatus.pending_jobs}</p>
            <p className="text-[8px] text-slate-500 uppercase">Pending</p>
          </div>
          <div className="p-3 rounded-xl bg-white/[0.02] border border-white/5 text-center">
            <p className="text-lg font-black text-ghi-teal">{queueStatus.running_jobs}</p>
            <p className="text-[8px] text-slate-500 uppercase">Running</p>
          </div>
          <div className="p-3 rounded-xl bg-white/[0.02] border border-white/5 text-center">
            <p className="text-lg font-black text-green-400">{queueStatus.completed_jobs}</p>
            <p className="text-[8px] text-slate-500 uppercase">Complete</p>
          </div>
          <div className="p-3 rounded-xl bg-white/[0.02] border border-white/5 text-center">
            <p className="text-lg font-black text-ghi-critical">{queueStatus.failed_jobs}</p>
            <p className="text-[8px] text-slate-500 uppercase">Failed</p>
          </div>
        </div>
      )}

      {/* Training Actions */}
      {canTrain && (
        <div className="space-y-3 mb-6">
          <button
            onClick={onStartRewardTraining}
            disabled={!hasEnoughData}
            className={`w-full py-3 rounded-xl text-[10px] font-black uppercase tracking-widest transition-all ${
              hasEnoughData
                ? 'bg-ghi-teal/10 text-ghi-teal border border-ghi-teal/30 hover:bg-ghi-teal/20'
                : 'bg-white/5 text-slate-600 border border-white/5 cursor-not-allowed'
            }`}
          >
            Train Reward Model ({availableSamples} samples)
          </button>
          <button
            onClick={onStartPPOTraining}
            className="w-full py-3 rounded-xl bg-ghi-warning/10 text-ghi-warning border border-ghi-warning/30 text-[10px] font-black uppercase tracking-widest hover:bg-ghi-warning/20 transition-all"
          >
            Start PPO Training
          </button>
        </div>
      )}

      {/* Recent Jobs */}
      <div>
        <h4 className="text-[9px] font-black text-slate-600 uppercase tracking-widest mb-3">
          Recent Jobs
        </h4>
        <div className="space-y-2 max-h-48 overflow-y-auto">
          {jobs.slice(0, 5).map((job) => (
            <div
              key={job.id}
              className="p-3 rounded-lg bg-white/[0.02] border border-white/5 flex justify-between items-center"
            >
              <div>
                <p className="text-xs font-bold text-white">{job.job_type}</p>
                <p className="text-[9px] text-slate-500">
                  {new Date(job.created_at).toLocaleDateString()}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {job.status === 'running' && (
                  <div className="w-12 h-1.5 rounded-full bg-white/10 overflow-hidden">
                    <div
                      className="h-full bg-ghi-teal animate-pulse"
                      style={{ width: `${job.progress * 100}%` }}
                    />
                  </div>
                )}
                <span
                  className={`px-2 py-1 rounded-md text-[8px] font-black uppercase ${
                    job.status === 'completed'
                      ? 'bg-green-400/10 text-green-400'
                      : job.status === 'running'
                      ? 'bg-ghi-teal/10 text-ghi-teal'
                      : job.status === 'failed'
                      ? 'bg-ghi-critical/10 text-ghi-critical'
                      : 'bg-slate-400/10 text-slate-400'
                  }`}
                >
                  {job.status}
                </span>
              </div>
            </div>
          ))}
          {jobs.length === 0 && (
            <p className="text-[10px] text-slate-600 text-center py-4">No training jobs yet</p>
          )}
        </div>
      </div>
    </div>
  );
};

// ============== Recent Preferences Component ==============
const RecentPreferences = ({ preferences }: { preferences: PreferencePair[] }) => {
  return (
    <div className="glass-panel p-6 rounded-2xl border border-white/5">
      <h3 className="text-[10px] font-black text-slate-500 uppercase tracking-widest mb-4">
        Recent Submissions
      </h3>
      <div className="space-y-2 max-h-64 overflow-y-auto">
        {preferences.slice(0, 10).map((pref) => (
          <div
            key={pref.id}
            className="p-3 rounded-lg bg-white/[0.02] border border-white/5 flex justify-between items-center"
          >
            <div className="flex items-center gap-3">
              <div
                className={`w-8 h-8 rounded-lg flex items-center justify-center text-sm font-black ${
                  pref.preferred === 'A'
                    ? 'bg-ghi-teal/20 text-ghi-teal'
                    : pref.preferred === 'B'
                    ? 'bg-ghi-warning/20 text-ghi-warning'
                    : 'bg-slate-400/20 text-slate-400'
                }`}
              >
                {pref.preferred}
              </div>
              <div>
                <p className="text-xs text-white font-medium truncate max-w-[200px]">
                  {pref.prompt.substring(0, 50)}...
                </p>
                <p className="text-[9px] text-slate-500">
                  {new Date(pref.created_at).toLocaleString()}
                </p>
              </div>
            </div>
          </div>
        ))}
        {preferences.length === 0 && (
          <p className="text-[10px] text-slate-600 text-center py-4">No preferences submitted yet</p>
        )}
      </div>
    </div>
  );
};

// ============== Main PreferenceView Component ==============
const PreferenceView = () => {
  const { signals } = useLiveSignals({ pollIntervalMs: 30000 });
  const [selectedSignal, setSelectedSignal] = useState<Signal | null>(null);
  const [comparison, setComparison] = useState<GenerateComparisonResponse | null>(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [stats, setStats] = useState<PreferenceStats | null>(null);
  const [preferences, setPreferences] = useState<PreferencePair[]>([]);
  const [jobs, setJobs] = useState<TrainingJob[]>([]);
  const [queueStatus, setQueueStatus] = useState<QueueStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Load stats and preferences
  const loadData = useCallback(async () => {
    try {
      const [statsData, prefsData, jobsData, queueData] = await Promise.all([
        fetchPreferenceStats().catch(() => null),
        fetchPreferences().catch(() => []),
        fetchTrainingJobs().catch(() => []),
        fetchQueueStatus().catch(() => null),
      ]);
      setStats(statsData);
      setPreferences(prefsData);
      setJobs(jobsData);
      setQueueStatus(queueData);
    } catch (err) {
      console.error('Failed to load data:', err);
    }
  }, []);

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 30000);
    return () => clearInterval(interval);
  }, [loadData]);

  // Generate comparison for selected signal
  const handleGenerateComparison = async () => {
    if (!selectedSignal) return;

    setIsGenerating(true);
    setError(null);
    setComparison(null);

    try {
      const result = await generateComparison(selectedSignal.id);
      setComparison(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate comparison');
    } finally {
      setIsGenerating(false);
    }
  };

  // Submit preference
  const handleSubmitPreference = async (preferred: 'A' | 'B' | 'E', notes?: string) => {
    if (!comparison || !selectedSignal) return;

    setIsSubmitting(true);
    setError(null);

    try {
      await submitPreference(
        selectedSignal.id,
        comparison.prompt,
        comparison.response_a,
        comparison.response_b,
        preferred,
        notes
      );

      // Reset and reload
      setComparison(null);
      setSelectedSignal(null);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit preference');
    } finally {
      setIsSubmitting(false);
    }
  };

  // Start training
  const handleStartRewardTraining = async () => {
    try {
      await startRewardModelTraining();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start training');
    }
  };

  const handleStartPPOTraining = async () => {
    try {
      await startPPOTraining();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start PPO training');
    }
  };

  return (
    <div className="space-y-8 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      {/* Header */}
      <div className="flex justify-between items-center bg-ghi-teal/5 p-4 rounded-2xl border border-ghi-teal/10">
        <div>
          <h2 className="text-lg font-black text-white uppercase tracking-wider">
            AI Preference Collection
          </h2>
          <p className="text-[10px] text-slate-500 uppercase tracking-widest mt-1">
            Compare AI responses to train the reward model
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="px-4 py-2 rounded-xl bg-ghi-navy/50 border border-white/5">
            <p className="text-slate-500 text-[9px] font-black tracking-widest uppercase">
              Training Data:{' '}
              <span className="text-ghi-teal neon-text">{stats?.total_preferences ?? 0} pairs</span>
            </p>
          </div>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-ghi-critical/10 border border-ghi-critical/30 text-ghi-critical text-sm">
          {error}
        </div>
      )}

      <div className="grid grid-cols-12 gap-6">
        {/* Left Column - Signal Selection & Comparison */}
        <div className="col-span-8 space-y-6">
          {!comparison ? (
            <>
              <SignalSelector
                signals={signals}
                selectedSignal={selectedSignal}
                onSelect={setSelectedSignal}
              />
              {selectedSignal && (
                <button
                  onClick={handleGenerateComparison}
                  disabled={isGenerating}
                  className="w-full py-4 rounded-xl bg-ghi-teal/10 text-ghi-teal border border-ghi-teal/30 text-[10px] font-black uppercase tracking-[0.2em] hover:bg-ghi-teal/20 hover:shadow-[0_0_20px_rgba(0,242,255,0.15)] transition-all disabled:opacity-50"
                >
                  {isGenerating ? 'Generating Responses...' : 'Generate A/B Comparison'}
                </button>
              )}
            </>
          ) : (
            <>
              <ComparisonCard
                comparison={comparison}
                onSubmit={handleSubmitPreference}
                isSubmitting={isSubmitting}
              />
              <button
                onClick={() => {
                  setComparison(null);
                  setSelectedSignal(null);
                }}
                className="w-full py-3 rounded-xl bg-white/5 text-slate-400 border border-white/5 text-[10px] font-black uppercase tracking-widest hover:bg-white/10 transition-all"
              >
                Cancel &amp; Select Different Signal
              </button>
            </>
          )}
        </div>

        {/* Right Column - Stats & Training */}
        <div className="col-span-4 space-y-6">
          <StatsPanel stats={stats} />
          <TrainingPanel
            jobs={jobs}
            queueStatus={queueStatus}
            stats={stats}
            onStartRewardTraining={handleStartRewardTraining}
            onStartPPOTraining={handleStartPPOTraining}
          />
          <RecentPreferences preferences={preferences} />
        </div>
      </div>
    </div>
  );
};

export default PreferenceView;
