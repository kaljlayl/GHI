import type { Signal, Assessment, Escalation, DirectorDecision, MapDataResponse, ScraperStatus } from '../types';

const API_BASE_URL = (import.meta as any).env?.VITE_API_BASE_URL || 'http://localhost:8000';
const AUTH_TOKEN_KEY = 'ghi_auth_token';

// Retry configuration
const MAX_RETRIES = 3;
const INITIAL_RETRY_DELAY_MS = 1000; // 1 second
const MAX_RETRY_DELAY_MS = 8000; // 8 seconds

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

// Sleep helper for retry delays
const sleep = (ms: number): Promise<void> => new Promise(resolve => setTimeout(resolve, ms));

// Determine if an error is retryable
const isRetryableError = (status: number): boolean => {
  // Retry on server errors (5xx) and some client errors
  return status >= 500 || status === 408 || status === 429;
};

// Custom error class with more context
export class ApiError extends Error {
  status: number;
  isNetworkError: boolean;
  isAuthError: boolean;

  constructor(
    message: string,
    status: number,
    isNetworkError: boolean = false,
    isAuthError: boolean = false
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.isNetworkError = isNetworkError;
    this.isAuthError = isAuthError;
  }
}

// Helper to handle API responses with retry logic
const handleResponse = async <T>(response: Response): Promise<T> => {
  if (response.status === 401) {
    // Clear token and redirect to login
    localStorage.removeItem(AUTH_TOKEN_KEY);
    window.location.href = '/login';
    throw new ApiError('Session expired - please login again', 401, false, true);
  }

  if (!response.ok) {
    // Try to extract error message from response body
    let errorMessage = `API error (${response.status})`;
    try {
      const errorBody = await response.json();
      if (errorBody.detail) {
        errorMessage = typeof errorBody.detail === 'string'
          ? errorBody.detail
          : JSON.stringify(errorBody.detail);
      } else if (errorBody.message) {
        errorMessage = errorBody.message;
      }
    } catch {
      // Use status text if body parsing fails
      errorMessage = `${response.statusText || 'Request failed'} (${response.status})`;
    }
    throw new ApiError(errorMessage, response.status);
  }

  return response.json();
};

// Fetch with retry logic
async function fetchWithRetry<T>(
  url: string,
  options: RequestInit,
  retries: number = MAX_RETRIES
): Promise<T> {
  let lastError: Error | null = null;
  let delay = INITIAL_RETRY_DELAY_MS;

  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      const response = await fetch(url, options);

      // Check if we should retry
      if (!response.ok && isRetryableError(response.status) && attempt < retries) {
        console.warn(`API request failed with ${response.status}, retrying in ${delay}ms (attempt ${attempt + 1}/${retries})`);
        await sleep(delay);
        delay = Math.min(delay * 2, MAX_RETRY_DELAY_MS); // Exponential backoff with cap
        continue;
      }

      return await handleResponse<T>(response);
    } catch (error) {
      lastError = error as Error;

      // Don't retry auth errors or non-retryable API errors
      if (error instanceof ApiError) {
        if (error.isAuthError || !isRetryableError(error.status)) {
          throw error;
        }
      }

      // Network errors are retryable
      if (error instanceof TypeError && error.message.includes('fetch')) {
        if (attempt < retries) {
          console.warn(`Network error, retrying in ${delay}ms (attempt ${attempt + 1}/${retries})`);
          await sleep(delay);
          delay = Math.min(delay * 2, MAX_RETRY_DELAY_MS);
          continue;
        }
        throw new ApiError('Network error - please check your connection', 0, true);
      }

      // For other errors, retry if attempts remain
      if (attempt < retries) {
        console.warn(`Request failed, retrying in ${delay}ms (attempt ${attempt + 1}/${retries})`);
        await sleep(delay);
        delay = Math.min(delay * 2, MAX_RETRY_DELAY_MS);
        continue;
      }

      throw error;
    }
  }

  throw lastError || new Error('Request failed after all retries');
}

export const fetchSignals = async (
  status?: string,
  disease?: string,
  location?: string,
  needs_human_review?: boolean
): Promise<Signal[]> => {
  const url = new URL(`${API_BASE_URL}/api/v1/signals`);
  if (status) url.searchParams.set('status', status);
  if (disease) url.searchParams.set('disease', disease);
  if (location) url.searchParams.set('location', location);
  if (needs_human_review !== undefined) url.searchParams.set('needs_human_review', String(needs_human_review));

  return fetchWithRetry<Signal[]>(url.toString(), {
    headers: getHeaders(),
  });
};

export type FilterOptions = {
  diseases: string[];
  locations: string[];
};

export const fetchFilterOptions = async (): Promise<FilterOptions> => {
  return fetchWithRetry<FilterOptions>(`${API_BASE_URL}/api/v1/signals/filters`, {
    headers: getHeaders(),
  });
};

export const getSignal = async (id: string): Promise<Signal> => {
  return fetchWithRetry<Signal>(`${API_BASE_URL}/api/v1/signals/${id}`, {
    headers: getHeaders(),
  });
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

export const getArchivedAssessments = async (skip: number = 0, limit: number = 50): Promise<Assessment[]> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/assessments/archived/list?skip=${skip}&limit=${limit}`, {
    headers: getHeaders(),
  });
  return handleResponse<Assessment[]>(response);
};

export const reopenArchivedAssessment = async (id: string): Promise<Assessment> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/assessments/${id}/reopen`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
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

// ============== AI Analysis Queue Control ==============
export interface AIAnalysisQueueStatus {
  enabled: boolean;
  queue_size: number;
  max_size: number;
  status: 'disabled' | 'not_started' | 'running' | 'paused';
}

export const getAIAnalysisQueueStatus = async (): Promise<AIAnalysisQueueStatus> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/devtools/queue/status`, {
    headers: getHeaders(),
  });
  return handleResponse<AIAnalysisQueueStatus>(response);
};

export const pauseQueue = async (): Promise<{ status: string; message: string }> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/devtools/queue/pause`, {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse<{ status: string; message: string }>(response);
};

export const resumeQueue = async (): Promise<{ status: string; message: string }> => {
  const response = await fetch(`${API_BASE_URL}/api/v1/devtools/queue/resume`, {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse<{ status: string; message: string }>(response);
};

// ============== RLHF / Preference API ==============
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

// ============== Model Management API (PandiQ AI Service) ==============

const AI_SERVICE_URL = (import.meta as any).env?.VITE_AI_SERVICE_URL || 'http://localhost:8001';

export type ModelStatus = {
  student_model_loaded: boolean;
  teacher_model_loaded: boolean;
  student_model_name: string | null;
  teacher_model_name: string | null;
  gpu_memory_used_gb: number;
  gpu_memory_total_gb: number;
  gpu_memory_free_gb: number;
};

export type ModelActionResponse = {
  success: boolean;
  message: string;
  gpu_memory_used_gb: number;
};

export const fetchModelStatus = async (): Promise<ModelStatus> => {
  const response = await fetch(`${AI_SERVICE_URL}/models/status`);
  if (!response.ok) {
    throw new Error(`AI service error (${response.status})`);
  }
  return response.json();
};

export const loadStudentModel = async (): Promise<ModelActionResponse> => {
  const response = await fetch(`${AI_SERVICE_URL}/models/student/load`, {
    method: 'POST',
  });
  if (!response.ok) {
    throw new Error(`AI service error (${response.status})`);
  }
  return response.json();
};

export const unloadStudentModel = async (): Promise<ModelActionResponse> => {
  const response = await fetch(`${AI_SERVICE_URL}/models/student/unload`, {
    method: 'POST',
  });
  if (!response.ok) {
    throw new Error(`AI service error (${response.status})`);
  }
  return response.json();
};

export const loadTeacherModel = async (): Promise<ModelActionResponse> => {
  const response = await fetch(`${AI_SERVICE_URL}/models/teacher/load`, {
    method: 'POST',
  });
  if (!response.ok) {
    throw new Error(`AI service error (${response.status})`);
  }
  return response.json();
};

export const unloadTeacherModel = async (): Promise<ModelActionResponse> => {
  const response = await fetch(`${AI_SERVICE_URL}/models/teacher/unload`, {
    method: 'POST',
  });
  if (!response.ok) {
    throw new Error(`AI service error (${response.status})`);
  }
  return response.json();
};
