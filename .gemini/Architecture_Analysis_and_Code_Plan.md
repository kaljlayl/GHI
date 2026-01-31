# 🏗️ GHI Beacon - Architecture Analysis & Strategic Code Plan
**Date:** January 31, 2026  
**Analysis Type:** Structural Review & Development Roadmap

---

## 📐 Current Architecture Overview

### **System Type:** Microservices-Based Health Surveillance Platform

```
┌─────────────────────────────────────────────────────────────────┐
│                    EXTERNAL DATA SOURCES                         │
│  WHO Beacon │ ProMED │ WHO DON │ ECDC │ CDC NNDSS               │
└──────────────────────┬──────────────────────────────────────────┘
                       │ (Async Polling)
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│                  BACKEND SERVICE (FastAPI)                       │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────┐    │
│  │  Collectors  │  │  API Layer   │  │  ML Integration    │    │
│  │  (Services)  │  │  (v1 Routes) │  │  (Training Queue)  │    │
│  └──────────────┘  └──────────────┘  └────────────────────┘    │
│         │                  │                    │                │
│         └──────────────────┼────────────────────┘                │
│                            ▼                                     │
│                   ┌─────────────────┐                            │
│                   │  Auth & RBAC    │                            │
│                   └─────────────────┘                            │
└─────────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│                  DATA LAYER (PostgreSQL + Redis)                 │
│  signals │ assessments │ escalations │ users │ preferences      │
└─────────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│              AI SERVICE (PandemIQ - Separate Container)          │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────┐    │
│  │  Inference   │  │  RLHF Trainer│  │  Model Loader      │    │
│  │  (Llama 3.1) │  │  (Reward/PPO)│  │  (LoRA Adapters)   │    │
│  └──────────────┘  └──────────────┘  └────────────────────┘    │
└─────────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│                  FRONTEND (React + TypeScript)                   │
│  Dashboard │ Triage │ Assessment │ Escalation │ Preferences     │
└─────────────────────────────────────────────────────────────────┘
```

---

## 📂 Directory Structure Analysis

### **Root Level**
```
ghi-pha/
├── backend/              # FastAPI application (Python 3.11)
├── frontend/             # React 18 + TypeScript + Vite
├── services/
│   └── pandemiq-service/ # AI inference + RLHF training (separate microservice)
├── Plan/                 # Architecture documentation
├── .gemini/              # AI assistant workspace (skills, reviews)
├── docker-compose.yml    # Multi-container orchestration
└── DOCUMENTATION.md      # Technical reference
```

### **Backend Structure** (`backend/app/`)
```
app/
├── main.py              # FastAPI app + collector orchestration
├── database.py          # SQLAlchemy engine + session management
├── auth.py              # JWT authentication + RBAC
├── api/
│   └── v1/              # API endpoints (8 modules)
│       ├── auth.py      # Login, logout, /me
│       ├── signals.py   # Signal CRUD + triage
│       ├── assessments.py # Risk assessments
│       ├── escalations.py # Director review
│       ├── preferences.py # RLHF preferences
│       ├── rlhf.py      # Training job management
│       ├── notifications.py # User notifications
│       └── devtools.py  # Logs, health checks
├── services/            # Business logic layer (11 modules)
│   ├── base_collector.py      # Abstract collector pattern
│   ├── beacon_collector.py    # WHO Beacon scraper
│   ├── promed_collector.py    # ProMED scraper
│   ├── who_don_collector.py   # WHO DON scraper
│   ├── ecdc_collector.py      # ECDC scraper
│   ├── cdc_nndss_collector.py # CDC scraper
│   ├── ai_client.py           # PandemIQ integration
│   ├── geocoding_service.py   # Location enrichment
│   ├── notification_service.py # Email/SMS
│   └── data_standards.py      # Data normalization
├── ml/                  # Machine learning layer (6 modules)
│   ├── training_queue.py      # Background job queue
│   ├── reward_model.py        # Reward model training
│   ├── ppo_trainer.py         # PPO fine-tuning
│   ├── model_loader.py        # Model management
│   └── preference_db.py       # Preference storage
├── models/              # Database models
│   ├── schema.py        # SQLAlchemy ORM models
│   └── schemas_api.py   # Pydantic request/response models
└── workers/             # Background task workers
```

### **Frontend Structure** (`frontend/src/`)
```
src/
├── App.tsx              # Main application + routing
├── main.tsx             # Entry point
├── types.ts             # TypeScript interfaces
├── api/                 # API client layer
│   ├── client.ts        # Axios configuration
│   └── endpoints.ts     # API endpoint definitions
├── components/          # Reusable UI components (6 modules)
│   ├── SignalCard.tsx
│   ├── AssessmentForm.tsx
│   ├── EscalationCard.tsx
│   ├── MapView.tsx
│   ├── Navbar.tsx
│   └── ProtectedRoute.tsx
├── views/               # Page-level components (7 modules)
│   ├── DashboardView.tsx
│   ├── TriageView.tsx
│   ├── AssessmentView.tsx
│   ├── EscalationView.tsx
│   ├── LoginView.tsx
│   ├── PreferenceView.tsx  # RLHF training UI
│   └── MapView.tsx
├── contexts/            # React Context providers
│   └── AuthContext.tsx  # Authentication state
└── hooks/               # Custom React hooks (4 modules)
    ├── useAuth.ts
    ├── useSignals.ts
    ├── useAssessments.ts
    └── useEscalations.ts
```

### **AI Service Structure** (`services/pandemiq-service/`)
```
pandemiq-service/
├── server.py            # FastAPI server for AI
├── app/                 # AI application logic
│   ├── model.py         # PandemIQ inference
│   ├── rlhf_trainer.py  # RLHF training orchestration
│   ├── reward_trainer.py # Reward model training
│   ├── ppo_trainer.py   # PPO fine-tuning
│   └── model_loader.py  # Model/adapter management
├── pandemiq-core/       # Core inference library
└── requirements.txt     # PyTorch, transformers, TRL, PEFT
```

---

## 🎯 Architectural Patterns Identified

### **1. Microservices Architecture**
- ✅ **Backend** (FastAPI) - Lightweight orchestration + API
- ✅ **PandemIQ Service** (FastAPI) - Heavy ML workloads (GPU)
- ✅ **Clear separation** prevents ML dependencies from bloating backend

### **2. Collector Pattern (Data Ingestion)**
- ✅ **Base class abstraction** (`BaseCollector`)
- ✅ **Polymorphic implementations** (WHO, ECDC, ProMED, CDC)
- ✅ **Async polling** with jittered intervals
- ✅ **Batch processing** to avoid N+1 queries

### **3. Layered Architecture (Backend)**
```
API Layer (api/v1/)
    ↓
Service Layer (services/)
    ↓
Data Layer (models/schema.py)
    ↓
Database (PostgreSQL)
```

### **4. RLHF Pipeline (Distributed)**
```
Frontend (Preferences UI)
    ↓
Backend (Preference Storage + Job Queue)
    ↓
PandemIQ Service (Reward Training + PPO)
    ↓
Model Registry (LoRA Adapters)
```

### **5. Role-Based Access Control (RBAC)**
- Admin → Full access
- Director → Escalation review
- Senior Analyst → Create assessments/escalations
- Analyst → Triage + complete assessments

---

## 🔍 Strengths of Current Structure

### **1. Clean Separation of Concerns**
- ✅ API routes are thin (delegate to services)
- ✅ Services contain business logic
- ✅ Models separate ORM from API schemas
- ✅ ML workloads isolated in separate service

### **2. Async-First Design**
- ✅ All collectors use `async/await`
- ✅ Background tasks properly isolated
- ✅ ThreadPoolExecutor for CPU-bound ML

### **3. Scalability Foundations**
- ✅ Stateless API design (JWT tokens)
- ✅ Connection pooling configured
- ✅ Redis ready for caching/queues
- ✅ Docker Compose → Kubernetes migration path

### **4. Security Posture**
- ✅ JWT authentication
- ✅ Bcrypt password hashing
- ✅ RBAC implemented
- ✅ No secrets in code

---

## ⚠️ Structural Weaknesses & Gaps

### **1. Missing Test Infrastructure** ❌ **CRITICAL**
```
backend/tests/          # EXISTS but EMPTY
frontend/src/__tests__/ # DOES NOT EXIST
```
**Impact:** No safety net for refactoring or deployments

### **2. No Database Migration System** ⚠️
```python
# backend/app/main.py:22
Base.metadata.create_all(bind=engine)  # Not production-safe
```
**Impact:** Schema changes are risky, no rollback capability

### **3. Monolithic API Module** 🟡
```
api/v1/
├── signals.py       # 500+ lines
├── rlhf.py          # 500+ lines
├── assessments.py   # 200+ lines
```
**Impact:** Large files, harder to maintain

### **4. Inconsistent Error Handling** 🟡
- Some endpoints use `HTTPException`
- Others use bare `raise` statements
- No centralized error handler

### **5. No API Versioning Strategy** 🟡
- Only `v1` exists
- No deprecation plan for breaking changes

### **6. Frontend State Management** 🟡
- Uses React Context (simple but limited)
- No global state library (Zustand, Redux)
- Prop drilling in some components

---

## 🚀 Strategic Code Plan

### **Phase 1: Testing Foundation (Week 1-2)** 🔴 **HIGHEST PRIORITY**

#### **Backend Testing**
```bash
backend/tests/
├── conftest.py                    # Pytest fixtures
├── fixtures/
│   ├── database.py                # Test DB setup
│   ├── auth.py                    # Mock users/tokens
│   └── collectors.py              # Mock external APIs
├── unit/
│   ├── test_auth.py               # JWT, password hashing
│   ├── test_collectors.py         # Data parsing logic
│   ├── test_services.py           # Business logic
│   └── test_models.py             # ORM models
├── integration/
│   ├── test_api_auth.py           # Login flow
│   ├── test_api_signals.py        # Signal CRUD
│   ├── test_api_assessments.py    # Assessment workflow
│   └── test_api_rlhf.py           # RLHF endpoints
└── e2e/
    └── test_user_workflows.py     # End-to-end scenarios
```

**Implementation Steps:**
1. Add dependencies:
   ```txt
   pytest==7.4.3
   pytest-asyncio==0.21.1
   pytest-cov==4.1.0
   httpx==0.25.0  # For TestClient
   faker==20.0.0  # Test data generation
   ```

2. Create base fixtures:
   ```python
   # tests/conftest.py
   import pytest
   from fastapi.testclient import TestClient
   from sqlalchemy import create_engine
   from sqlalchemy.orm import sessionmaker
   from app.main import app
   from app.database import Base, get_db
   
   @pytest.fixture(scope="function")
   def test_db():
       engine = create_engine("sqlite:///:memory:")
       Base.metadata.create_all(bind=engine)
       TestingSessionLocal = sessionmaker(bind=engine)
       db = TestingSessionLocal()
       yield db
       db.close()
   
   @pytest.fixture
   def client(test_db):
       def override_get_db():
           yield test_db
       app.dependency_overrides[get_db] = override_get_db
       return TestClient(app)
   ```

3. **Target:** 80% coverage minimum

#### **Frontend Testing**
```bash
frontend/src/__tests__/
├── components/
│   ├── SignalCard.test.tsx
│   ├── AssessmentForm.test.tsx
│   └── MapView.test.tsx
├── views/
│   ├── DashboardView.test.tsx
│   └── TriageView.test.tsx
├── hooks/
│   └── useAuth.test.ts
└── integration/
    └── auth-flow.test.tsx
```

**Implementation Steps:**
1. Add dependencies:
   ```json
   {
     "devDependencies": {
       "@testing-library/react": "^14.0.0",
       "@testing-library/jest-dom": "^6.1.4",
       "@testing-library/user-event": "^14.5.1",
       "vitest": "^1.0.0",
       "@vitest/ui": "^1.0.0"
     }
   }
   ```

2. Configure Vitest:
   ```typescript
   // vite.config.ts
   import { defineConfig } from 'vite'
   import react from '@vitejs/plugin-react'
   
   export default defineConfig({
     plugins: [react()],
     test: {
       globals: true,
       environment: 'jsdom',
       setupFiles: './src/test/setup.ts',
       coverage: {
         provider: 'v8',
         reporter: ['text', 'json', 'html'],
       },
     },
   })
   ```

---

### **Phase 2: Database Migrations (Week 2)** 🟠

**Implement Alembic:**
```bash
backend/alembic/
├── versions/
│   ├── 001_initial_schema.py
│   ├── 002_add_rlhf_tables.py
│   └── 003_add_geocoding.py
├── env.py
└── alembic.ini
```

**Steps:**
1. Install: `pip install alembic`
2. Initialize: `alembic init alembic`
3. Configure `alembic.ini` with DATABASE_URL
4. Generate initial migration:
   ```bash
   alembic revision --autogenerate -m "Initial schema"
   ```
5. Update `main.py` to remove `create_all()`
6. Add migration check on startup

---

### **Phase 3: Production Hardening (Week 3)** 🟡

#### **3.1 Environment Validation**
```python
# backend/app/config.py
from pydantic_settings import BaseSettings
from pydantic import Field, PostgresDsn

class Settings(BaseSettings):
    # Database
    database_url: PostgresDsn = Field(..., env="DATABASE_URL")
    
    # Redis
    redis_url: str = Field(..., env="REDIS_URL")
    
    # Authentication
    jwt_secret_key: str = Field(..., env="JWT_SECRET_KEY")
    jwt_expiration_minutes: int = Field(1440, env="JWT_EXPIRATION_MINUTES")
    
    # AI Service
    pandemiq_url: str = Field(..., env="PANDEMIQ_URL")
    enable_ai_analysis: bool = Field(True, env="ENABLE_AI_ANALYSIS")
    
    # CORS
    cors_origins: list[str] = Field(
        default=["http://localhost:3000"],
        env="CORS_ORIGINS"
    )
    
    class Config:
        env_file = ".env"
        case_sensitive = False

settings = Settings()  # Fails fast if required vars missing
```

#### **3.2 Structured Logging**
```python
# backend/app/logging_config.py
import logging
import sys
from pythonjsonlogger import jsonlogger

def setup_logging():
    handler = logging.StreamHandler(sys.stdout)
    formatter = jsonlogger.JsonFormatter(
        '%(timestamp)s %(level)s %(name)s %(message)s %(pathname)s %(lineno)d',
        timestamp=True
    )
    handler.setFormatter(formatter)
    
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(os.getenv("LOG_LEVEL", "INFO"))
```

#### **3.3 JWT Token Blacklist**
```python
# backend/app/auth.py
import redis
from datetime import timedelta

redis_client = redis.Redis.from_url(settings.redis_url)

async def blacklist_token(token: str, expires_in: int):
    redis_client.setex(f"blacklist:{token}", timedelta(seconds=expires_in), "1")

async def is_token_blacklisted(token: str) -> bool:
    return redis_client.exists(f"blacklist:{token}") > 0
```

#### **3.4 API Rate Limiting**
```python
# backend/app/main.py
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Apply to routes
@router.get("/signals")
@limiter.limit("100/minute")
async def get_signals(request: Request):
    ...
```

#### **3.5 Comprehensive Health Checks**
```python
@app.get("/health/ready")
async def readiness_check():
    checks = {}
    
    # Database
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "healthy"
    except Exception as e:
        checks["database"] = f"unhealthy: {str(e)}"
    
    # Redis
    try:
        redis_client.ping()
        checks["redis"] = "healthy"
    except Exception as e:
        checks["redis"] = f"unhealthy: {str(e)}"
    
    # PandemIQ
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{settings.pandemiq_url}/health", timeout=5)
            checks["pandemiq"] = "healthy" if resp.status_code == 200 else "unhealthy"
    except Exception as e:
        checks["pandemiq"] = f"unhealthy: {str(e)}"
    
    all_healthy = all("healthy" in v for v in checks.values())
    return JSONResponse(
        status_code=200 if all_healthy else 503,
        content={"status": "ready" if all_healthy else "not_ready", "checks": checks}
    )
```

---

### **Phase 4: Code Organization Refactoring (Week 4)** 🔵

#### **4.1 Split Large API Modules**
```
api/v1/signals/
├── __init__.py
├── routes.py          # Endpoint definitions
├── schemas.py         # Pydantic models
├── dependencies.py    # Shared dependencies
└── service.py         # Business logic

api/v1/rlhf/
├── __init__.py
├── routes.py
├── schemas.py
└── service.py
```

#### **4.2 Centralized Error Handling**
```python
# backend/app/exceptions.py
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

class GHIException(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail

class ResourceNotFound(GHIException):
    def __init__(self, resource: str, id: str):
        super().__init__(404, f"{resource} with id {id} not found")

class UnauthorizedError(GHIException):
    def __init__(self, detail: str = "Unauthorized"):
        super().__init__(401, detail)

# Register handler
@app.exception_handler(GHIException)
async def ghi_exception_handler(request: Request, exc: GHIException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail}
    )
```

#### **4.3 Frontend State Management**
```typescript
// frontend/src/store/
├── index.ts           # Zustand store setup
├── authStore.ts       # Authentication state
├── signalStore.ts     # Signal data
└── uiStore.ts         # UI state (modals, loading)

// Example with Zustand
import create from 'zustand'

interface AuthStore {
  user: User | null
  token: string | null
  login: (username: string, password: string) => Promise<void>
  logout: () => void
}

export const useAuthStore = create<AuthStore>((set) => ({
  user: null,
  token: localStorage.getItem('token'),
  login: async (username, password) => {
    const response = await api.post('/auth/login', { username, password })
    set({ user: response.data.user, token: response.data.access_token })
    localStorage.setItem('token', response.data.access_token)
  },
  logout: () => {
    set({ user: null, token: null })
    localStorage.removeItem('token')
  },
}))
```

---

### **Phase 5: CI/CD Pipeline (Week 5)** 🟢

#### **GitHub Actions Workflow**
```yaml
# .github/workflows/ci.yml
name: CI/CD Pipeline

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]

jobs:
  backend-tests:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_PASSWORD: postgres
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5
    
    steps:
      - uses: actions/checkout@v3
      - uses: actions/setup-python@v4
        with:
          python-version: '3.11'
      
      - name: Install dependencies
        run: |
          cd backend
          pip install -r requirements.txt
          pip install pytest pytest-cov
      
      - name: Run tests
        env:
          DATABASE_URL: postgresql://postgres:postgres@localhost:5432/test
        run: |
          cd backend
          pytest --cov=app --cov-report=xml
      
      - name: Upload coverage
        uses: codecov/codecov-action@v3
  
  frontend-tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - uses: actions/setup-node@v3
        with:
          node-version: '18'
      
      - name: Install dependencies
        run: |
          cd frontend
          npm ci
      
      - name: Run tests
        run: |
          cd frontend
          npm run test:coverage
      
      - name: Build
        run: |
          cd frontend
          npm run build
  
  docker-build:
    runs-on: ubuntu-latest
    needs: [backend-tests, frontend-tests]
    if: github.ref == 'refs/heads/main'
    
    steps:
      - uses: actions/checkout@v3
      
      - name: Build and push Docker images
        run: |
          docker-compose build
          # Push to registry (add credentials)
```

---

## 📊 Implementation Priority Matrix

| Phase | Priority | Effort | Impact | Timeline |
|-------|----------|--------|--------|----------|
| **Testing Foundation** | 🔴 Critical | High | Very High | Week 1-2 |
| **Database Migrations** | 🟠 High | Medium | High | Week 2 |
| **Production Hardening** | 🟡 Medium | Medium | High | Week 3 |
| **Code Refactoring** | 🔵 Low | High | Medium | Week 4 |
| **CI/CD Pipeline** | 🟢 Low | Medium | High | Week 5 |

---

## 🎯 Success Metrics

### **After Phase 1 (Testing)**
- ✅ Backend test coverage ≥ 80%
- ✅ Frontend test coverage ≥ 70%
- ✅ All critical paths tested
- ✅ CI pipeline running tests

### **After Phase 2 (Migrations)**
- ✅ Alembic configured
- ✅ All schema changes versioned
- ✅ Rollback capability tested

### **After Phase 3 (Hardening)**
- ✅ Environment validation on startup
- ✅ Structured JSON logging
- ✅ Token blacklist working
- ✅ Rate limiting active
- ✅ Health checks comprehensive

### **After Phase 4 (Refactoring)**
- ✅ No files > 300 lines
- ✅ Centralized error handling
- ✅ Frontend state management improved

### **After Phase 5 (CI/CD)**
- ✅ Automated testing on PR
- ✅ Automated deployment to staging
- ✅ Code coverage tracking

---

## 🏁 Conclusion

Your GHI Beacon architecture is **well-designed** with clean separation of concerns, proper async patterns, and a solid microservices foundation. The primary gaps are:

1. **Missing test infrastructure** (highest priority)
2. **Production hardening** (environment validation, logging, monitoring)
3. **Database migration system** (schema evolution)

Following this 5-week plan will transform the codebase from "development-ready" to **"production-grade enterprise quality"**.

---

**Next Steps:**
1. Review and approve this plan
2. Start with Phase 1 (Testing) immediately
3. Set up weekly checkpoints to track progress
4. Adjust timeline based on team capacity

**Estimated Total Effort:** 5-6 weeks (1 developer full-time)
