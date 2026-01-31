import { useMemo, useState, useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useNavigate, useLocation } from 'react-router-dom';
import Dashboard from './views/Dashboard';
import Triage from './views/Triage';
import AssessmentView from './views/AssessmentView';
import EscalationView from './views/EscalationView';
import LoginView from './views/LoginView';
import DevCenter from './views/DevCenter';
import PreferenceView from './views/PreferenceView';
import NotificationBell from './components/NotificationBell';
import AIReviewDashboard from './components/AIReviewDashboard';
import { useLiveSignals } from './hooks/useLiveSignals';
import { AuthProvider, useAuth } from './contexts/AuthContext';

// ProtectedRoute component
const ProtectedRoute = ({ children }: { children: React.ReactNode }) => {
  const { isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="flex h-screen w-screen bg-ghi-navy items-center justify-center">
        <div className="text-ghi-teal text-sm font-bold animate-pulse">Loading...</div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return <>{children}</>;
};

const GHICLogo = () => (
  <div className="relative flex items-center justify-center group">
    <div className="absolute inset-0 bg-ghi-teal/20 blur-2xl rounded-full opacity-40 group-hover:opacity-100 transition-opacity duration-700"></div>
    <svg className="w-16 h-16 relative z-10" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
      <circle cx="24" cy="24" r="22" stroke="currentColor" strokeWidth="0.5" className="stroke-ghi-teal/30" strokeDasharray="4 4" opacity="0.4" />
      <circle cx="24" cy="24" r="18" stroke="currentColor" strokeWidth="1" className="stroke-ghi-teal/50" />
      <ellipse cx="24" cy="24" rx="18" ry="6" stroke="currentColor" strokeWidth="0.5" className="stroke-ghi-teal/40" strokeDasharray="2 1" />
      <ellipse cx="24" cy="24" rx="6" ry="18" stroke="currentColor" strokeWidth="0.5" className="stroke-ghi-teal/40" strokeDasharray="2 1" />
      <circle cx="24" cy="24" r="3" className="fill-ghi-teal" />
      <circle cx="24" cy="24" r="1.5" className="fill-ghi-teal animate-ping" />
    </svg>
  </div>
);

const DashboardIcon = () => (
  <svg className="w-6 h-6 transition-transform group-hover:scale-110" fill="none" stroke="currentColor" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M4 5a1 1 0 011-1h4a1 1 0 011 1v5a1 1 0 01-1 1H5a1 1 0 01-1-1V5zM14 5a1 1 0 011-1h4a1 1 0 011 1v2a1 1 0 01-1 1h-4a1 1 0 01-1-1V5zM4 13a1 1 0 011-1h4a1 1 0 011 1v6a1 1 0 01-1 1H5a1 1 0 01-1-1v-6zM14 11a1 1 0 011-1h4a1 1 0 011 1v8a1 1 0 01-1 1h-4a1 1 0 01-1-1v-8z"></path>
  </svg>
);

const TriageIcon = () => (
  <svg className="w-6 h-6 transition-transform group-hover:rotate-12" fill="none" stroke="currentColor" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M19.428 15.428a2 2 0 00-1.022-.547l-2.387-.477a6 6 0 00-3.86.517l-.318.158a6 6 0 01-3.86.517L6.05 15.21a2 2 0 00-1.806.547M8 4h8l-1 1v5.172a2 2 0 00.586 1.414l5 5c1.26 1.26.367 3.414-1.415 3.414H4.828c-1.782 0-2.674-2.154-1.414-3.414l5-5A2 2 0 009 10.172V5L8 4z" />
  </svg>
);

const AssessmentIcon = () => (
  <svg className="w-6 h-6 transition-transform group-hover:translate-y-[-2px]" fill="none" stroke="currentColor" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />
  </svg>
);

const EscalationIcon = () => (
  <svg className="w-6 h-6 transition-transform group-hover:scale-125 text-ghi-critical" fill="none" stroke="currentColor" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
  </svg>
);

const DevCenterIcon = () => (
  <svg className="w-6 h-6 transition-transform group-hover:rotate-45" fill="none" stroke="currentColor" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
  </svg>
);

const AITrainIcon = () => (
  <svg className="w-6 h-6 transition-transform group-hover:scale-110" fill="none" stroke="currentColor" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
  </svg>
);

const LogoutIcon = () => (
  <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
  </svg>
);

function AppContent() {
  const navigate = useNavigate();
  const location = useLocation();
  const { signals } = useLiveSignals({ pollIntervalMs: 30000 });
  const { user, logout } = useAuth();
  const [aiActive, setAiActive] = useState(false);

  const criticalCount = useMemo(
    () => signals.filter((s) => (s.priority_score ?? 0) >= 85).length,
    [signals],
  );
  const pendingCount = useMemo(
    () => signals.filter((s) => s.triage_status === 'Pending Triage').length,
    [signals],
  );

  useEffect(() => {
    const checkAI = async () => {
      try {
        // Use the backend's health/ready endpoint which includes pandemiq status
        const healthUrl = import.meta.env.VITE_API_BASE_URL
          ? `${import.meta.env.VITE_API_BASE_URL}/api/v1/health/ready`
          : '/api/v1/health/ready';
        const res = await fetch(healthUrl);
        if (res.ok) {
          const data = await res.json();
          // Check if pandemiq service is healthy
          setAiActive(data?.checks?.pandemiq?.status === 'healthy');
        } else {
          setAiActive(false);
        }
      } catch {
        setAiActive(false);
      }
    };
    checkAI();
    const interval = setInterval(checkAI, 30000);
    return () => clearInterval(interval);
  }, []);

  const activeView = useMemo(() => {
    const path = location.pathname;
    if (path.startsWith('/triage')) return 'triage';
    if (path.startsWith('/assessments')) return 'assessments';
    if (path.startsWith('/escalations')) return 'escalations';
    if (path.startsWith('/ai-training')) return 'ai-training';
    if (path.startsWith('/ai-review')) return 'ai-review';
    if (path.startsWith('/dev-center')) return 'dev-center';
    return 'dashboard';
  }, [location.pathname]);

  const navItems = [
    { id: 'dashboard', label: 'DASHBOARD', icon: <DashboardIcon />, path: '/dashboard' },
    { id: 'triage', label: 'TRIAGE', icon: <TriageIcon />, path: '/triage' },
    { id: 'assessments', label: 'ASSESSMENTS', icon: <AssessmentIcon />, path: '/assessments' },
    { id: 'escalations', label: 'ESCALATIONS', icon: <EscalationIcon />, path: '/escalations' },
    { id: 'ai-review', label: 'AI REVIEW', icon: <AITrainIcon />, path: '/ai-review' },
    { id: 'ai-training', label: 'AI TRAINING', icon: <AITrainIcon />, path: '/ai-training' },
    { id: 'dev-center', label: 'DEV CENTER', icon: <DevCenterIcon />, path: '/dev-center' },
  ];

  return (
    <div className="flex h-screen w-screen bg-ghi-navy text-slate-100 overflow-hidden font-din">
      {/* Sidebar */}
      <aside className="w-64 glass-panel flex flex-col border-r border-ghi-blue/10">
        <div className="p-8 flex flex-col items-center gap-4 border-b border-ghi-blue/10">
          <GHICLogo />
          <div className="text-center mt-2">
            <h1 className="text-xs font-black tracking-[0.2em] text-ghi-teal uppercase">Global Health</h1>
            <h2 className="text-[10px] text-white font-black tracking-[0.4em] uppercase opacity-70">Intelligence</h2>
          </div>
        </div>

        <nav className="flex-1 mt-8 px-4 space-y-2">
          {navItems.map((item) => (
            <button
              key={item.id}
              onClick={() => navigate(item.path)}
              className={`group w-full flex items-center gap-4 px-4 py-3 rounded-xl transition-all duration-300 ${activeView === item.id
                ? 'sidebar-link-active neon-border'
                : 'text-slate-500 hover:text-ghi-teal hover:bg-ghi-teal/5'
                }`}
            >
              <div className={`${activeView === item.id ? 'text-ghi-teal' : 'text-slate-500 group-hover:text-ghi-teal'}`}>
                {item.icon}
              </div>
              <span className="text-[10px] font-bold tracking-widest">{item.label}</span>
            </button>
          ))}
        </nav>

        <div className="p-6 border-t border-ghi-blue/10 space-y-3">
          <div className="flex items-center gap-3 p-3 rounded-xl bg-ghi-teal/5 border border-ghi-teal/10">
            <div className="w-8 h-8 rounded-lg bg-ghi-teal/20 flex items-center justify-center text-ghi-teal font-bold text-xs">
              {user?.full_name.split(' ').map(n => n[0]).join('').substring(0, 2).toUpperCase() || 'U'}
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-[10px] font-bold text-white truncate" title={user?.full_name || 'User'}>{user?.full_name || 'User'}</p>
              <p className="text-[8px] text-slate-500 uppercase font-black truncate" title={user?.role || 'Analyst'}>{user?.role || 'Analyst'}</p>
            </div>
          </div>
          <button
            onClick={logout}
            className="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-white/[0.02] hover:bg-ghi-critical/10 border border-white/5 hover:border-ghi-critical/30 text-slate-500 hover:text-ghi-critical transition-all group"
          >
            <LogoutIcon />
            <span className="text-[9px] font-bold uppercase tracking-widest">Logout</span>
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto bg-ghi-navy p-8 relative">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_0%,_rgba(0,242,255,0.05)_0%,_transparent_50%)] pointer-events-none"></div>

        <header className="flex justify-between items-center mb-10 relative z-50">
          <div className="flex items-center gap-6">
            <h2 className="text-2xl font-black text-white tracking-widest uppercase">{activeView}</h2>
            <div className={`px-5 py-2.5 glass-panel rounded-xl flex items-center gap-3 transition-all cursor-pointer ${aiActive
              ? 'border-ghi-teal/20 hover:border-ghi-teal/50'
              : 'border-slate-700/20 hover:border-slate-700/50'
              }`}>
              <div className={`w-2 h-2 rounded-full ${aiActive
                ? 'bg-ghi-teal shadow-[0_0_10px_#00F2FF] animate-pulse'
                : 'bg-slate-600'
                }`}></div>
              <div>
                <p className="text-[10px] font-black text-white leading-none">AI {aiActive ? 'ACTIVE' : 'OFFLINE'}</p>
                <p className="text-[8px] text-slate-500 font-bold uppercase mt-1">Neural Link</p>
              </div>
            </div>
          </div>

          <div className="flex gap-6 items-center flex-wrap">
            <div className="px-5 py-2.5 glass-panel rounded-xl flex items-center gap-3 border-ghi-critical/20 group cursor-pointer hover:border-ghi-critical/50 transition-all">
              <div className="w-2 h-2 rounded-full bg-ghi-critical pulse-critical shadow-[0_0_10px_#FF3131]"></div>
              <div>
                <p className="text-[10px] font-black text-white leading-none">{criticalCount} CRITICAL</p>
                <p className="text-[8px] text-slate-500 font-bold uppercase mt-1">Signals Active</p>
              </div>
            </div>
            <div className="px-5 py-2.5 glass-panel rounded-xl flex items-center gap-3 border-ghi-teal/20 group cursor-pointer hover:border-ghi-teal/50 transition-all">
              <div className="w-2 h-2 rounded-full bg-ghi-teal shadow-[0_0_10px_#00F2FF]"></div>
              <div>
                <p className="text-[10px] font-black text-white leading-none">{pendingCount} PENDING</p>
                <p className="text-[8px] text-slate-500 font-bold uppercase mt-1">Triage Queue</p>
              </div>
            </div>
            <NotificationBell />
          </div>
        </header>

        {/* View Content */}
        <div className="relative z-10">
          <Routes>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/triage" element={<Triage />} />
            <Route path="/assessments" element={<AssessmentView />} />
            <Route path="/assessments/:signalId" element={<AssessmentView />} />
            <Route path="/escalations" element={<EscalationView />} />
            <Route path="/ai-training" element={<PreferenceView />} />
            <Route path="/ai-review" element={<AIReviewDashboard />} />
            <Route path="/dev-center" element={<DevCenter />} />
          </Routes>
        </div>
      </main>
    </div>
  );
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginView />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <Navigate to="/dashboard" replace />
              </ProtectedRoute>
            }
          />
          <Route
            path="/*"
            element={
              <ProtectedRoute>
                <AppContent />
              </ProtectedRoute>
            }
          />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
