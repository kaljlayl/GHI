import { useNavigate } from 'react-router-dom';
import { useEffect, useState } from 'react';
import type { Signal } from '../types';
import { useLiveSignals } from '../hooks/useLiveSignals';
import { fetchFilterOptions } from '../api/ghi';
import type { FilterOptions } from '../api/ghi';

const SignalCard = ({ signal }: { signal: Signal }) => {
  const navigate = useNavigate();
  const priority = Math.round(signal.priority_score ?? 0);
  const cfr =
    signal.case_fatality_rate ??
    (signal.cases > 0 ? Math.round((signal.deaths / signal.cases) * 1000) / 10 : 0);

  return (
    <div
      className={`glass-panel p-8 rounded-3xl border border-white/5 relative transition-all duration-500 hover:border-ghi-blue/30 group ${priority > 85 ? 'pulse-critical ring-1 ring-ghi-critical/20' : ''
        }`}
    >
      <div className="absolute top-0 right-0 w-32 h-32 bg-ghi-teal/5 blur-3xl rounded-full -mr-16 -mt-16 group-hover:bg-ghi-teal/10 transition-all overflow-hidden pointer-events-none"></div>

      <div className="flex justify-between items-start mb-6 relative z-10">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <span
              className={`px-3 py-1 rounded-full text-[8px] font-black uppercase tracking-[0.2em] ${priority > 85
                ? 'bg-ghi-critical/10 text-ghi-critical border border-ghi-critical/20 shadow-[0_0_10px_rgba(255,49,49,0.1)]'
                : 'bg-ghi-warning/10 text-ghi-warning border border-ghi-warning/20'
                }`}
            >
              {priority > 85 ? 'Biohazard Critical' : 'Priority Assessment'}
            </span>
            {/* AI Analysis Badge - inline with priority badge */}
            {signal.ai_risk_score !== null && signal.ai_risk_score !== undefined && (
              <div className="ai-tooltip">
                <div className={`ai-badge text-[8px] ${
                  signal.ihr_critical ? 'ai-score-critical border border-red-400 animate-pulse' :
                  signal.ai_classification === 'Critical' ? 'ai-score-critical' :
                  signal.ai_classification === 'High' ? 'ai-score-high' :
                  signal.ai_classification === 'Medium' ? 'ai-score-medium' :
                  'ai-score-low'
                }`}>
                  <div className="flex flex-col gap-0.5">
                    <div className="flex items-center gap-1">
                      <span className="text-[7px] opacity-75">Risk:</span>
                      <span className="font-bold">{signal.ai_risk_score}</span>
                      {signal.ihr_critical && (
                        <span className="text-[6px] bg-red-600 px-1 rounded">IHR</span>
                      )}
                    </div>
                    {signal.ai_confidence && (
                      <div className="text-[7px] opacity-75">
                        Conf: {Math.round(signal.ai_confidence * 100)}%
                      </div>
                    )}
                  </div>
                </div>
                {/* Enhanced Tooltip */}
                <div className="ai-tooltip-content">
                  <div className="font-bold mb-1">{signal.ai_classification} Risk</div>

                  {/* Priority Score Explanation */}
                  <div className="text-[10px] mb-2 pb-2 border-b border-white/20">
                    <div className="opacity-75 mb-1">Priority Score: {signal.ai_risk_score}/100</div>
                    <div className="opacity-60 text-[9px]">
                      Based on severity, spread potential, scale, international concern
                    </div>
                  </div>

                  {/* Confidence Explanation */}
                  {signal.ai_confidence && (
                    <div className="text-[10px] mb-2 pb-2 border-b border-white/20">
                      <div className="opacity-75 mb-1">Confidence: {Math.round(signal.ai_confidence * 100)}%</div>
                      <div className="opacity-60 text-[9px]">
                        AI certainty based on data quality and pattern recognition
                      </div>
                    </div>
                  )}

                  {/* IHR Status */}
                  {signal.ihr_critical && (
                    <div className="text-[10px] mb-2 pb-2 border-b border-white/20 text-red-300">
                      <div className="font-bold">⚠️ IHR CRITICAL ({signal.ihr_yes_count || '2+'}/4 Yes)</div>
                      <div className="opacity-75 text-[9px]">
                        2+ IHR criteria met - Potential PHEIC, notify WHO
                      </div>
                    </div>
                  )}

                  {signal.ai_summary && (
                    <div className="text-xs opacity-90">{signal.ai_summary}</div>
                  )}
                  {signal.ai_suggested_actions && signal.ai_suggested_actions.length > 0 && (
                    <div className="mt-2 pt-2 border-t border-white/20">
                      <div className="font-semibold text-[10px] uppercase">Suggested Actions:</div>
                      <ul className="text-xs opacity-90 list-disc list-inside">
                        {signal.ai_suggested_actions.slice(0, 2).map((action, i) => (
                          <li key={i}>{action}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
          <h3 className="text-2xl font-black text-white mt-4 uppercase tracking-wider">{signal.disease}</h3>
          <div className="flex items-center gap-2 mt-1">
            <div className="w-1.5 h-1.5 rounded-full bg-slate-500"></div>
            <p className="text-slate-400 text-[10px] font-bold uppercase tracking-widest">
              {signal.country} {signal.location ? `// ${signal.location}` : ''}
            </p>
          </div>
          <div className="mt-2">
            <span className="px-2 py-1 rounded-md text-[9px] font-black uppercase tracking-wider bg-ghi-blue/10 text-ghi-blue border border-ghi-blue/20">
              {signal.source || 'WHO Beacon'}
            </span>
          </div>
        </div>
        <div className="text-right">
          <p className="text-slate-500 text-[9px] font-black uppercase tracking-widest mb-1">Impact Score</p>
          <p className="text-3xl font-black text-ghi-teal neon-text">
            {priority}
            <span className="text-[10px] text-slate-600 ml-1">/100</span>
          </p>
        </div>
      </div>

      <div className="grid grid-cols-3 gap-6 mb-6 py-5 border-y border-white/5 relative z-10">
        <div>
          <p className="text-slate-500 text-[9px] uppercase font-black tracking-widest mb-1">Reported Cases</p>
          <p className="text-white font-black text-lg">{signal.cases}</p>
        </div>
        <div>
          <p className="text-slate-500 text-[9px] uppercase font-black tracking-widest mb-1">Confirmed Deaths</p>
          <p className="text-white font-black text-lg">{signal.deaths}</p>
        </div>
        <div>
          <p className="text-slate-500 text-[9px] uppercase font-black tracking-widest mb-1">Fatal Ratio</p>
          <p className="text-ghi-critical font-black text-lg">{cfr}%</p>
        </div>
      </div>

      <p className="text-slate-400 text-xs mb-8 leading-relaxed font-medium italic relative z-10" title={signal.description || 'No description available.'}>
        "{signal.description || 'No description available.'}"
      </p>

      <div className="flex gap-4 relative z-10">
        <button className="flex-1 px-5 py-3 bg-white/5 hover:bg-ghi-critical/10 text-slate-400 hover:text-ghi-critical text-[10px] font-black tracking-[0.2em] rounded-xl transition-all border border-white/5 hover:border-ghi-critical/30 uppercase">
          REJECT INTEL
        </button>
        <button
          onClick={() => navigate(`/assessments/${signal.id}`)}
          className="flex-1 px-5 py-3 bg-ghi-teal/10 hover:bg-ghi-teal/20 text-ghi-teal text-[10px] font-black tracking-[0.2em] rounded-xl transition-all border border-ghi-teal/30 hover:shadow-[0_0_20px_rgba(0,242,255,0.15)] uppercase"
        >
          INITIATE RESPONSE
        </button>
        <button
          onClick={() => window.open(signal.source_url, '_blank')}
          className="px-5 py-3 glass-panel hover:bg-white/5 text-slate-500 hover:text-white text-[10px] font-black tracking-[0.2em] rounded-xl transition-all border border-white/10 uppercase"
        >
          SOURCE
        </button>
      </div>
    </div>
  );
};

const Triage = () => {
  const [selectedDisease, setSelectedDisease] = useState<string>('');
  const [selectedLocation, setSelectedLocation] = useState<string>('');
  const [filterOptions, setFilterOptions] = useState<FilterOptions>({
    diseases: [],
    locations: []
  });

  const { signals, loading, error } = useLiveSignals({
    needs_human_review: true,  // Only show signals explicitly sent for human review
    disease: selectedDisease || undefined,
    location: selectedLocation || undefined,
    pollIntervalMs: 15000,
  });

  useEffect(() => {
    const loadFilters = async () => {
      try {
        const options = await fetchFilterOptions();
        setFilterOptions(options);
      } catch (err) {
        console.error('Failed to load filter options:', err);
      }
    };
    loadFilters();
  }, []);

  return (
    <div className="space-y-8 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <div className="flex justify-between items-center bg-ghi-teal/5 p-4 rounded-2xl border border-ghi-teal/10">
        <div className="flex gap-4">
          <select
            className="bg-ghi-navy border-white/10 text-[10px] font-black tracking-widest text-slate-400 rounded-xl px-4 py-2 focus:ring-1 ring-ghi-teal transition-all outline-none uppercase"
            value={selectedDisease}
            onChange={(e) => setSelectedDisease(e.target.value)}
          >
            <option value="">ALL DISEASES</option>
            {filterOptions.diseases.map(disease => (
              <option key={disease} value={disease}>{disease}</option>
            ))}
          </select>
          <select
            className="bg-ghi-navy border-white/10 text-[10px] font-black tracking-widest text-slate-400 rounded-xl px-4 py-2 focus:ring-1 ring-ghi-teal transition-all outline-none uppercase"
            value={selectedLocation}
            onChange={(e) => setSelectedLocation(e.target.value)}
          >
            <option value="">ALL REGIONS</option>
            {filterOptions.locations.map(location => (
              <option key={location} value={location}>{location}</option>
            ))}
          </select>
        </div>
        <div className="flex items-center gap-3">
          <div className="px-4 py-2 rounded-xl bg-ghi-navy/50 border border-white/5">
            <p className="text-slate-500 text-[9px] font-black tracking-widest uppercase">
              Intel Queue:{' '}
              <span className="text-ghi-teal neon-text">{signals.length} Active Signals</span>
            </p>
          </div>
        </div>
      </div>

      {/* Workflow Banner */}
      <div className="bg-gradient-to-r from-amber-900/30 to-orange-900/20 border border-amber-500/30 rounded-2xl p-5">
        <div className="flex items-start gap-3">
          <span className="text-2xl">🧠</span>
          <div className="flex-1">
            <p className="text-sm text-slate-200 leading-relaxed">
              <span className="font-bold text-amber-300">Expert Analysis Queue:</span>
              These signals were flagged from Signal Review and require deep human expertise for IHR assessment.
            </p>
            {signals.length === 0 && !loading && (
              <p className="text-slate-400 text-xs mt-2 flex items-center gap-2">
                <span>✨</span>
                <span>Queue is empty - all signals are being handled by AI!</span>
              </p>
            )}
          </div>
        </div>
      </div>

      {error && (
        <div className="text-ghi-critical text-[10px] uppercase tracking-widest font-black">
          Live feed error: {error}
        </div>
      )}
      {loading && !signals.length && (
        <div className="text-slate-500 text-[10px] uppercase tracking-widest font-black">
          Loading live signals...
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
        {signals.map((signal) => (
          <SignalCard key={signal.id} signal={signal} />
        ))}
      </div>
    </div>
  );
};

export default Triage;
