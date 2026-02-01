import { useState, useEffect, useCallback } from 'react';
import { getAuthToken } from '../api/ghi';

const API_BASE_URL = (import.meta as any).env?.VITE_API_BASE_URL || 'http://localhost:8000';

interface AIResult {
    id: string;
    disease: string;
    country: string;
    location: string;
    cases: number;
    deaths: number;
    description: string | null;  // Original signal description
    ai_summary: string | null;
    ai_risk_score: number | null;
    ai_confidence: number | null;
    ai_classification: string | null;
    ai_suggested_actions: string[] | null;
    ai_disease_progression: {
        current_phase?: string;
        expected_trend?: string;
        timeline_estimate?: string;
        peak_estimate?: string;
    } | null;
    ai_recommendations: {
        immediate_actions?: string[];
        short_term?: string[];
        monitoring_priorities?: string[];
        resource_needs?: string[];
    } | null;
    ai_risk_factors: string[] | null;
    ai_analysis_status: string;
    ai_review_notes: string | null;
    ai_last_processed_at: string | null;
    ai_processing_error: string | null;
    priority_score: number | null;
    date_reported: string | null;
}

interface AIStats {
    total_signals: number;
    ai_processed: number;
    unprocessed: number;
    by_status: {
        pending: number;
        completed: number;
        needs_review: number;
        failed: number;
    };
    by_criticality: {
        critical: number;
        high: number;
        medium: number;
        low: number;
    };
    by_classification: Record<string, number>;
    average_confidence: number | null;
}

const statusColors: Record<string, { bg: string; text: string; border: string }> = {
    completed: { bg: 'bg-emerald-500/20', text: 'text-emerald-400', border: 'border-emerald-500/30' },
    needs_review: { bg: 'bg-amber-500/20', text: 'text-amber-400', border: 'border-amber-500/30' },
    pending: { bg: 'bg-blue-500/20', text: 'text-blue-400', border: 'border-blue-500/30' },
    failed: { bg: 'bg-red-500/20', text: 'text-red-400', border: 'border-red-500/30' },
};

const classificationColors: Record<string, string> = {
    Critical: 'text-red-400',
    High: 'text-orange-400',
    Medium: 'text-yellow-400',
    Low: 'text-emerald-400',
    outbreak: 'text-red-400',
    unknown: 'text-gray-400',
};

export default function AIReviewDashboard() {
    const [results, setResults] = useState<AIResult[]>([]);
    const [stats, setStats] = useState<AIStats | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [selectedResult, setSelectedResult] = useState<AIResult | null>(null);
    const [statusFilter, setStatusFilter] = useState<string>('');
    const [criticalityFilter, setCriticalityFilter] = useState<string>('');
    const [reanalyzing, setReanalyzing] = useState<string | null>(null);
    const [reviewNotes, setReviewNotes] = useState('');

    const fetchData = useCallback(async () => {
        setLoading(true);
        setError(null);
        try {
            const headers: HeadersInit = {};
            const token = getAuthToken();
            if (token) headers['Authorization'] = `Bearer ${token}`;

            let url = `${API_BASE_URL}/api/v1/signals/ai/recent-results?limit=50`;
            if (statusFilter) url += `&status=${statusFilter}`;
            if (criticalityFilter) url += `&criticality=${criticalityFilter}`;

            const [resultsRes, statsRes] = await Promise.all([
                fetch(url, { headers }),
                fetch(`${API_BASE_URL}/api/v1/signals/ai/stats`, { headers }),
            ]);

            if (!resultsRes.ok || !statsRes.ok) throw new Error('Failed to fetch AI results');

            const resultsData = await resultsRes.json();
            const statsData = await statsRes.json();

            setResults(resultsData.results);
            setStats(statsData);
        } catch (err: any) {
            setError(err.message || 'Failed to fetch AI results');
        } finally {
            setLoading(false);
        }
    }, [statusFilter, criticalityFilter]);

    useEffect(() => {
        fetchData();
    }, [fetchData]);

    const handleStatusUpdate = async (signalId: string, newStatus: string) => {
        try {
            const headers: HeadersInit = {};
            const token = getAuthToken();
            if (token) headers['Authorization'] = `Bearer ${token}`;

            const res = await fetch(`${API_BASE_URL}/api/v1/signals/ai/review/${signalId}?status=${newStatus}${reviewNotes ? `&notes=${encodeURIComponent(reviewNotes)}` : ''}`, {
                method: 'POST',
                headers,
            });
            if (!res.ok) throw new Error('Failed to update status');

            setReviewNotes('');
            fetchData();
        } catch (err: any) {
            setError(err.message || 'Failed to update status');
        }
    };

    const handleReanalyze = async (signalId: string) => {
        setReanalyzing(signalId);
        try {
            const headers: HeadersInit = {};
            const token = getAuthToken();
            if (token) headers['Authorization'] = `Bearer ${token}`;

            const res = await fetch(`${API_BASE_URL}/api/v1/signals/ai/reanalyze/${signalId}`, {
                method: 'POST',
                headers,
            });
            if (!res.ok) throw new Error('Re-analysis failed');

            fetchData();
        } catch (err: any) {
            setError(err.message || 'Re-analysis failed');
        } finally {
            setReanalyzing(null);
        }
    };

    const getConfidenceColor = (confidence: number | null) => {
        if (!confidence) return 'text-gray-400';
        if (confidence >= 0.8) return 'text-emerald-400';
        if (confidence >= 0.6) return 'text-yellow-400';
        if (confidence >= 0.4) return 'text-orange-400';
        return 'text-red-400';
    };

    const formatDate = (dateStr: string | null) => {
        if (!dateStr) return 'N/A';
        return new Date(dateStr).toLocaleString();
    };

    return (
        <div className="min-h-screen bg-gradient-to-br from-slate-900 via-slate-800 to-slate-900 p-6">
            <div className="max-w-7xl mx-auto space-y-6">
                {/* Header */}
                <div className="flex items-center justify-between">
                    <div>
                        <h1 className="text-3xl font-bold text-white flex items-center gap-3">
                            <span className="text-2xl">🧠</span>
                            AI Analysis Review
                        </h1>
                        <p className="text-slate-400 mt-1">
                            Review and validate AI analysis results
                        </p>
                    </div>
                    <button
                        onClick={fetchData}
                        disabled={loading}
                        className="px-4 py-2 bg-cyan-600/80 hover:bg-cyan-500/80 text-white rounded-lg transition-all duration-200 flex items-center gap-2 disabled:opacity-50"
                    >
                        {loading ? (
                            <span className="animate-spin">⟳</span>
                        ) : (
                            <span>↻</span>
                        )}
                        Refresh
                    </button>
                </div>

                {/* Stats Cards */}
                {stats && (
                    <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
                        <div className="bg-slate-800/50 backdrop-blur-xl border border-slate-700/50 rounded-xl p-4">
                            <div className="text-slate-400 text-sm">Total Processed</div>
                            <div className="text-2xl font-bold text-white">{stats.ai_processed}</div>
                            <div className="text-xs text-slate-500">of {stats.total_signals} signals</div>
                        </div>
                        <div className={`bg-slate-800/50 backdrop-blur-xl border border-emerald-500/30 rounded-xl p-4`}>
                            <div className="text-emerald-400 text-sm">✓ Completed</div>
                            <div className="text-2xl font-bold text-emerald-400">{stats.by_status.completed}</div>
                        </div>
                        <div className={`bg-slate-800/50 backdrop-blur-xl border border-amber-500/30 rounded-xl p-4`}>
                            <div className="text-amber-400 text-sm">⚠ Needs Review</div>
                            <div className="text-2xl font-bold text-amber-400">{stats.by_status.needs_review}</div>
                        </div>
                        <div className={`bg-slate-800/50 backdrop-blur-xl border border-blue-500/30 rounded-xl p-4`}>
                            <div className="text-blue-400 text-sm">◷ Pending</div>
                            <div className="text-2xl font-bold text-blue-400">{stats.by_status.pending}</div>
                        </div>
                        <div className="bg-slate-800/50 backdrop-blur-xl border border-cyan-500/30 rounded-xl p-4">
                            <div className="text-slate-400 text-sm">Avg Confidence</div>
                            <div className={`text-2xl font-bold ${getConfidenceColor(stats.average_confidence)}`}>
                                {stats.average_confidence ? `${(stats.average_confidence * 100).toFixed(0)}%` : 'N/A'}
                            </div>
                        </div>
                    </div>
                )}

                {/* Criticality Stats */}
                {stats && stats.by_criticality && (
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                        <div
                            onClick={() => setCriticalityFilter(criticalityFilter === 'critical' ? '' : 'critical')}
                            className={`bg-gradient-to-br from-red-900/30 to-red-800/20 backdrop-blur-xl border rounded-xl p-4 cursor-pointer transition-all hover:scale-105 ${criticalityFilter === 'critical' ? 'border-red-400 ring-2 ring-red-400/50' : 'border-red-500/40'}`}
                        >
                            <div className="text-red-400 text-sm font-medium">🔴 Critical (90-100)</div>
                            <div className="text-3xl font-bold text-red-400">{stats.by_criticality.critical}</div>
                            <div className="text-xs text-red-400/60">{criticalityFilter === 'critical' ? '✓ Filtering' : 'Click to filter'}</div>
                        </div>
                        <div
                            onClick={() => setCriticalityFilter(criticalityFilter === 'high' ? '' : 'high')}
                            className={`bg-gradient-to-br from-orange-900/30 to-orange-800/20 backdrop-blur-xl border rounded-xl p-4 cursor-pointer transition-all hover:scale-105 ${criticalityFilter === 'high' ? 'border-orange-400 ring-2 ring-orange-400/50' : 'border-orange-500/40'}`}
                        >
                            <div className="text-orange-400 text-sm font-medium">🟠 High (70-89)</div>
                            <div className="text-3xl font-bold text-orange-400">{stats.by_criticality.high}</div>
                            <div className="text-xs text-orange-400/60">{criticalityFilter === 'high' ? '✓ Filtering' : 'Click to filter'}</div>
                        </div>
                        <div
                            onClick={() => setCriticalityFilter(criticalityFilter === 'medium' ? '' : 'medium')}
                            className={`bg-gradient-to-br from-yellow-900/30 to-yellow-800/20 backdrop-blur-xl border rounded-xl p-4 cursor-pointer transition-all hover:scale-105 ${criticalityFilter === 'medium' ? 'border-yellow-400 ring-2 ring-yellow-400/50' : 'border-yellow-500/40'}`}
                        >
                            <div className="text-yellow-400 text-sm font-medium">🟡 Medium (50-69)</div>
                            <div className="text-3xl font-bold text-yellow-400">{stats.by_criticality.medium}</div>
                            <div className="text-xs text-yellow-400/60">{criticalityFilter === 'medium' ? '✓ Filtering' : 'Click to filter'}</div>
                        </div>
                        <div
                            onClick={() => setCriticalityFilter(criticalityFilter === 'low' ? '' : 'low')}
                            className={`bg-gradient-to-br from-emerald-900/30 to-emerald-800/20 backdrop-blur-xl border rounded-xl p-4 cursor-pointer transition-all hover:scale-105 ${criticalityFilter === 'low' ? 'border-emerald-400 ring-2 ring-emerald-400/50' : 'border-emerald-500/40'}`}
                        >
                            <div className="text-emerald-400 text-sm font-medium">🟢 Low (0-49)</div>
                            <div className="text-3xl font-bold text-emerald-400">{stats.by_criticality.low}</div>
                            <div className="text-xs text-emerald-400/60">{criticalityFilter === 'low' ? '✓ Filtering' : 'Click to filter'}</div>
                        </div>
                    </div>
                )}

                {/* Classification Breakdown */}
                {stats && stats.by_classification && Object.keys(stats.by_classification).length > 0 && (
                    <div className="bg-slate-800/50 backdrop-blur-xl border border-slate-700/50 rounded-xl p-4">
                        <h3 className="text-sm font-medium text-slate-400 mb-3">Classification Breakdown</h3>
                        <div className="flex flex-wrap gap-3">
                            {Object.entries(stats.by_classification).map(([classification, count]) => (
                                <div key={classification} className="flex items-center gap-2 px-3 py-1.5 bg-slate-700/50 rounded-lg">
                                    <span className={`text-sm font-medium ${classification === 'outbreak' ? 'text-red-400' :
                                        classification === 'emerging_pathogen' ? 'text-purple-400' :
                                            classification === 'rumor' ? 'text-yellow-400' :
                                                classification === 'misinformation' ? 'text-gray-400' :
                                                    classification === 'public_health_event' ? 'text-blue-400' :
                                                        'text-slate-400'
                                        }`}>
                                        {classification.replace(/_/g, ' ')}
                                    </span>
                                    <span className="text-white font-bold">{count}</span>
                                </div>
                            ))}
                        </div>
                    </div>
                )}

                {/* Filter */}
                <div className="flex gap-2">
                    <button
                        onClick={() => setStatusFilter('')}
                        className={`px-4 py-2 rounded-lg transition-all ${!statusFilter ? 'bg-cyan-600 text-white' : 'bg-slate-700/50 text-slate-300 hover:bg-slate-600/50'}`}
                    >
                        All
                    </button>
                    {['completed', 'needs_review', 'pending', 'failed'].map((status) => (
                        <button
                            key={status}
                            onClick={() => setStatusFilter(status)}
                            className={`px-4 py-2 rounded-lg transition-all capitalize ${statusFilter === status ? 'bg-cyan-600 text-white' : 'bg-slate-700/50 text-slate-300 hover:bg-slate-600/50'}`}
                        >
                            {status.replace('_', ' ')}
                        </button>
                    ))}
                </div>

                {error && (
                    <div className="bg-red-500/20 border border-red-500/30 rounded-xl p-4 text-red-400">
                        {error}
                    </div>
                )}

                {/* Results List */}
                <div className="grid gap-4">
                    {loading ? (
                        <div className="text-center text-slate-400 py-12">
                            <div className="text-4xl animate-pulse mb-4">🧠</div>
                            Loading AI results...
                        </div>
                    ) : results.length === 0 ? (
                        <div className="text-center text-slate-400 py-12">
                            <div className="text-4xl mb-4">📭</div>
                            No AI results found
                        </div>
                    ) : (
                        results.map((result) => {
                            const colors = statusColors[result.ai_analysis_status] || statusColors.pending;
                            return (
                                <div
                                    key={result.id}
                                    className={`bg-slate-800/50 backdrop-blur-xl border ${colors.border} rounded-xl p-6 cursor-pointer hover:bg-slate-700/50 transition-all`}
                                    onClick={() => setSelectedResult(selectedResult?.id === result.id ? null : result)}
                                >
                                    <div className="flex items-start justify-between">
                                        <div className="flex-1">
                                            <div className="flex items-center gap-3 mb-2">
                                                <h3 className="text-lg font-semibold text-white">{result.disease}</h3>
                                                <span className={`px-3 py-1 rounded-full text-xs font-medium ${colors.bg} ${colors.text}`}>
                                                    {result.ai_analysis_status.replace('_', ' ').toUpperCase()}
                                                </span>
                                                {result.ai_classification && (
                                                    <span className={`text-sm ${classificationColors[result.ai_classification] || 'text-slate-400'}`}>
                                                        ● {result.ai_classification}
                                                    </span>
                                                )}
                                            </div>
                                            <div className="text-slate-400 text-sm">
                                                📍 {result.country}{result.location ? `, ${result.location}` : ''}
                                                <span className="mx-2">•</span>
                                                🏥 {result.cases || 0} cases, {result.deaths || 0} deaths
                                            </div>
                                            {result.ai_summary && (
                                                <p className="text-slate-300 mt-2 line-clamp-2">{result.ai_summary}</p>
                                            )}
                                        </div>
                                        <div className="text-right ml-4">
                                            <div className={`text-2xl font-bold ${getConfidenceColor(result.ai_confidence)}`}>
                                                {result.ai_confidence ? `${(result.ai_confidence * 100).toFixed(0)}%` : 'N/A'}
                                            </div>
                                            <div className="text-slate-500 text-xs">confidence</div>
                                            <div className="text-slate-500 text-xs mt-2">
                                                {formatDate(result.ai_last_processed_at)}
                                            </div>
                                        </div>
                                    </div>

                                    {/* Expanded View */}
                                    {selectedResult?.id === result.id && (
                                        <div className="mt-6 pt-6 border-t border-slate-700/50 space-y-4" onClick={(e) => e.stopPropagation()}>

                                            {/* Original Signal Info (from source) */}
                                            {result.description && (
                                                <div className="bg-slate-900/50 border border-slate-700/50 rounded-lg p-4">
                                                    <h4 className="text-sm font-semibold text-slate-400 mb-2 flex items-center gap-2">
                                                        📄 Original Signal
                                                    </h4>
                                                    <p className="text-slate-300 text-sm whitespace-pre-wrap">{result.description}</p>
                                                </div>
                                            )}

                                            {/* AI Triage Summary - Simple Box */}
                                            <div className="bg-gradient-to-br from-cyan-900/20 to-blue-900/20 border border-cyan-500/30 rounded-xl p-4">
                                                <h4 className="text-sm font-bold text-cyan-400 mb-3 flex items-center gap-2">
                                                    🤖 AI Triage
                                                    {result.ai_risk_score !== null && (
                                                        <span className={`ml-2 px-2 py-0.5 rounded text-xs ${result.ai_risk_score >= 90 ? 'bg-red-500/30 text-red-300' :
                                                                result.ai_risk_score >= 70 ? 'bg-orange-500/30 text-orange-300' :
                                                                    result.ai_risk_score >= 50 ? 'bg-yellow-500/30 text-yellow-300' :
                                                                        'bg-emerald-500/30 text-emerald-300'
                                                            }`}>
                                                            Risk: {result.ai_risk_score}
                                                        </span>
                                                    )}
                                                    {result.ai_confidence !== null && result.ai_confidence > 0 && (
                                                        <span className={`text-xs font-normal ${getConfidenceColor(result.ai_confidence)}`}>
                                                            ({(result.ai_confidence * 100).toFixed(0)}% confidence)
                                                        </span>
                                                    )}
                                                </h4>

                                                {/* AI Summary */}
                                                {result.ai_summary && (
                                                    <p className="text-slate-200 text-sm mb-3">{result.ai_summary}</p>
                                                )}

                                                {/* Suggested Actions */}
                                                {result.ai_suggested_actions && result.ai_suggested_actions.length > 0 && (
                                                    <div className="mt-3 pt-3 border-t border-slate-700/50">
                                                        <h5 className="text-xs font-medium text-slate-400 mb-2">Suggested Actions:</h5>
                                                        <ul className="space-y-1">
                                                            {result.ai_suggested_actions.map((action, idx) => (
                                                                <li key={idx} className="text-slate-300 flex items-start gap-2 text-sm">
                                                                    <span className="text-cyan-400">→</span>
                                                                    {action}
                                                                </li>
                                                            ))}
                                                        </ul>
                                                    </div>
                                                )}

                                                {/* Show 0% confidence warning */}
                                                {result.ai_confidence === 0 && (
                                                    <div className="mt-3 pt-3 border-t border-slate-700/50">
                                                        <p className="text-amber-400 text-xs">
                                                            ⚠️ AI parsing failed - manual review required
                                                        </p>
                                                    </div>
                                                )}
                                            </div>

                                            {/* Review Notes */}
                                            {result.ai_review_notes && (
                                                <div className="bg-slate-700/30 rounded-lg p-3">
                                                    <h4 className="text-sm font-medium text-slate-400 mb-1">Review Notes</h4>
                                                    <p className="text-slate-300">{result.ai_review_notes}</p>
                                                </div>
                                            )}

                                            {/* Error if any */}
                                            {result.ai_processing_error && (
                                                <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-3">
                                                    <h4 className="text-sm font-medium text-red-400 mb-1">Error</h4>
                                                    <p className="text-red-300 text-sm">{result.ai_processing_error}</p>
                                                </div>
                                            )}

                                            {/* Actions */}
                                            <div className="flex flex-wrap gap-3 pt-4">
                                                <button
                                                    onClick={() => handleStatusUpdate(result.id, 'completed')}
                                                    className="px-4 py-2 bg-emerald-600/80 hover:bg-emerald-500/80 text-white rounded-lg transition-all text-sm"
                                                >
                                                    ✓ Mark Completed
                                                </button>
                                                <button
                                                    onClick={() => handleStatusUpdate(result.id, 'needs_review')}
                                                    className="px-4 py-2 bg-amber-600/80 hover:bg-amber-500/80 text-white rounded-lg transition-all text-sm"
                                                >
                                                    ⚠ Needs Review
                                                </button>
                                                <button
                                                    onClick={() => handleReanalyze(result.id)}
                                                    disabled={reanalyzing === result.id}
                                                    className="px-4 py-2 bg-cyan-600/80 hover:bg-cyan-500/80 text-white rounded-lg transition-all text-sm disabled:opacity-50 flex items-center gap-2"
                                                >
                                                    {reanalyzing === result.id ? (
                                                        <>
                                                            <span className="animate-spin">⟳</span>
                                                            Re-analyzing...
                                                        </>
                                                    ) : (
                                                        <>🔄 Re-analyze</>
                                                    )}
                                                </button>
                                            </div>

                                            {/* Add Review Notes */}
                                            <div className="flex gap-2 mt-2">
                                                <input
                                                    type="text"
                                                    value={reviewNotes}
                                                    onChange={(e) => setReviewNotes(e.target.value)}
                                                    placeholder="Add review notes..."
                                                    className="flex-1 px-4 py-2 bg-slate-700/50 border border-slate-600 rounded-lg text-white placeholder-slate-500 text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500/50"
                                                    onClick={(e) => e.stopPropagation()}
                                                />
                                                <button
                                                    onClick={() => {
                                                        if (reviewNotes) {
                                                            handleStatusUpdate(result.id, result.ai_analysis_status);
                                                        }
                                                    }}
                                                    disabled={!reviewNotes}
                                                    className="px-4 py-2 bg-slate-600 hover:bg-slate-500 text-white rounded-lg transition-all text-sm disabled:opacity-50"
                                                >
                                                    Save Note
                                                </button>
                                            </div>
                                        </div>
                                    )}
                                </div>
                            );
                        })
                    )}
                </div>
            </div>
        </div>
    );
}
