import type { Signal, Assessment, Escalation, DirectorDecision, MapDataResponse, ScraperStatus } from '../types';

const API_BASE_URL = (import.meta as any).env?.VITE_API_BASE_URL || 'http://localhost:8000';
const AUTH_TOKEN_KEY = 'ghi_auth_token';

// Helper to get auth token from localStorage
export const getAuthToken = (): string | null => {
  return localStorage.getItem(AUTH_TOKEN_KEY);
};

// Helper to create headers with auth token
const getHeaders = (additionalHeaders: Record<string, string> = {}): HeadersInit => {
  const token = getAuthToken();
  const headers: Record<string, string> = {
    ...additionalHeaders,
  };

  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  return headers;
};

// Helper to handle API responses and 401 errors
const handleResponse = async <T>(response: Response): Promise<T> => {
  if (response.status === 401) {
    // Clear token and redirect to login
    localStorage.removeItem(AUTH_TOKEN_KEY);
    window.location.href = '/login';
    throw new Error('Unauthorized - please login again');
  }

  if (!response.ok) {
    throw new Error(`API error (${response.status})`);
  }

  return response.json();
};

export const fetchSignals = async (
  status?: string,
  disease?: string,
  location?: string
): Promise<Signal[]> => {
  const url = new URL(`${API_BASE_URL}/api/v1/signals`);
  if (status) url.searchParams.set('status', status);
  if (disease) url.searchParams.set('disease', disease);
  if (location) url.searchParams.set('location', location);

  const response = await fetch(url.toString(), {
    headers: getHeaders(),
  });
  return handleResponse<Signal[]>(response);
};

export type FilterOptions = {
  diseases: string[];
  locations: string[];
};

export const fetchFilterOptions = async (): Promise<FilterOptions> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/signals/filters`, {
    headers: getHeaders(),
  });
  return handleResponse<FilterOptions>(response);
};

export const getSignal = async (id: string): Promise<Signal> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/signals/${id}`, {
    headers: getHeaders(),
  });
  return handleResponse<Signal>(response);
};

export const createAssessment = async (
  signalId: string,
  assessmentType: 'IHR Annex 2' | 'RRA'
): Promise<Assessment> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/assessments`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({
      signal_id: signalId,
      assessment_type: assessmentType,
    }),
  });
  return handleResponse<Assessment>(response);
};

export const updateAssessment = async (
  id: string,
  data: Partial<Assessment>
): Promise<Assessment> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/assessments/${id}`, {
    method: 'PATCH',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(data),
  });
  return handleResponse<Assessment>(response);
};

export const completeAssessment = async (
  id: string,
  outcome: 'archive' | 'escalate',
  justification: string
): Promise<Assessment> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/assessments/${id}/complete`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ outcome, justification }),
  });
  return handleResponse<Assessment>(response);
};

export const getPendingEscalations = async (): Promise<Escalation[]> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/escalations/pending`, {
    headers: getHeaders(),
  });
  return handleResponse<Escalation[]>(response);
};

export const getEscalationDetails = async (
  id: string
): Promise<Escalation & { signal: Signal; assessment: Assessment }> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/escalations/${id}`, {
    headers: getHeaders(),
  });
  return handleResponse<Escalation & { signal: Signal; assessment: Assessment }>(response);
};

export const submitDirectorDecision = async (
  id: string,
  data: DirectorDecision
): Promise<Escalation> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/escalations/${id}/decision`, {
    method: 'PATCH',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(data),
  });
  return handleResponse<Escalation>(response);
};

export const pollBeacon = async (): Promise<{ message: string }> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/signals/poll-beacon`, {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse<{ message: string }>(response);
};

export const fetchMapData = async (): Promise<MapDataResponse> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/signals/map-data`, {
    headers: getHeaders(),
  });
  return handleResponse<MapDataResponse>(response);
};

export const fetchScraperStatus = async (): Promise<ScraperStatus> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/signals/scraper-status`, {
    headers: getHeaders(),
  });
  return handleResponse<ScraperStatus>(response);
};

// triggerManualSync is an alias for pollBeacon for backward compatibility
export const triggerManualSync = pollBeacon;

export type CollectorResult = {
  source: string;
  success: boolean;
  new_signals?: number;
  error?: string;
};

export type PollAllResponse = {
  message: string;
  results: CollectorResult[];
};

export const pollAllCollectors = async (): Promise<PollAllResponse> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/signals/collectors/poll-all`, {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse<PollAllResponse>(response);
};

export const getCollectorsStatus = async (): Promise<{ collectors: Record<string, any> }> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/signals/collectors/status`, {
    headers: getHeaders(),
  });
  return handleResponse<{ collectors: Record<string, any> }>(response);
};

// ============== RLHF / Preference API ==============
// TODO: Re-enable RLHF/Preference API when AI features are added back
/*
export type PreferencePair = {
  id: string;
  signal_id: string;
  prompt: string;
  response_a: string;
  response_b: string;
  preferred: 'A' | 'B' | 'E' | null;
  user_id?: string;
  notes?: string;
  created_at: string;
};

export type PreferenceStats = {
  total_preferences: number;
  preferences_by_choice: { A: number; B: number; E: number };
  recent_count: number;
};

export type GenerateComparisonResponse = {
  signal_id: string;
  prompt: string;
  response_a: string;
  response_b: string;
};

export type TrainingJob = {
  id: string;
  job_type: string;
  status: string;
  progress: number;
  current_step: number;
  total_steps?: number;
  metrics: Record<string, any>;
  output_path?: string;
  error_message?: string;
  model_version?: string;
  created_at: string;
  started_at?: string;
  completed_at?: string;
};

export type QueueStatus = {
  pending_jobs: number;
  running_jobs: number;
  completed_jobs: number;
  failed_jobs: number;
  current_job?: string;
  worker_active: boolean;
};

export type ModelVersionInfo = {
  id: string;
  version: string;
  adapter_path: string;
  base_model: string;
  training_samples: number;
  reward_score?: number;
  is_active: boolean;
  created_at: string;
};

export const generateComparison = async (signalId: string): Promise<GenerateComparisonResponse> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/preferences/generate-comparison`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ signal_id: signalId }),
  });
  return handleResponse<GenerateComparisonResponse>(response);
};

export const submitPreference = async (
  signalId: string,
  prompt: string,
  responseA: string,
  responseB: string,
  preferred: 'A' | 'B' | 'E',
  notes?: string
): Promise<PreferencePair> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/preferences`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({
      signal_id: signalId,
      prompt,
      response_a: responseA,
      response_b: responseB,
      preferred,
      notes,
    }),
  });
  return handleResponse<PreferencePair>(response);
};

export const fetchPreferences = async (limit = 50): Promise<PreferencePair[]> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/preferences?limit=${limit}`, {
    headers: getHeaders(),
  });
  return handleResponse<PreferencePair[]>(response);
};

export const fetchPreferenceStats = async (): Promise<PreferenceStats> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/preferences/stats`, {
    headers: getHeaders(),
  });
  return handleResponse<PreferenceStats>(response);
};

export const fetchModelVersions = async (): Promise<ModelVersionInfo[]> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/preferences/models`, {
    headers: getHeaders(),
  });
  return handleResponse<ModelVersionInfo[]>(response);
};

export const activateModelVersion = async (version: string): Promise<{ message: string }> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/preferences/models/${version}/activate`, {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse<{ message: string }>(response);
};

// RLHF Training API (uses /api/v1/rlhf endpoints)
export const fetchTrainingJobs = async (limit = 20): Promise<TrainingJob[]> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/rlhf/training/jobs?limit=${limit}`, {
    headers: getHeaders(),
  });
  return handleResponse<TrainingJob[]>(response);
};

export const fetchQueueStatus = async (): Promise<QueueStatus> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/rlhf/training/queue/status`, {
    headers: getHeaders(),
  });
  return handleResponse<QueueStatus>(response);
};

export const startRewardModelTraining = async (
  minSamples = 100,
  epochs = 3
): Promise<{ job_id: string; status: string; available_samples: number }> => {
  const url = new URL(`${API_BASE_URL}/api/v1/rlhf/training/reward-model/start`);
  url.searchParams.set('min_samples', minSamples.toString());
  url.searchParams.set('epochs', epochs.toString());

  const response = await fetch(url.toString(), {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse<{ job_id: string; status: string; available_samples: number }>(response);
};

export const startPPOTraining = async (
  epochs = 1,
  rewardModelVersion?: string
): Promise<{ job_id: string; status: string; reward_model_version: string }> => {
  const url = new URL(`${API_BASE_URL}/api/v1/rlhf/training/ppo/start`);
  url.searchParams.set('epochs', epochs.toString());
  if (rewardModelVersion) {
    url.searchParams.set('reward_model_version', rewardModelVersion);
  }

  const response = await fetch(url.toString(), {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse<{ job_id: string; status: string; reward_model_version: string }>(response);
};
*/
