# GHI Beacon - Architecture Review & Development Plan

**Prepared:** January 31, 2026  
**Author:** Development Team  
**Purpose:** Technical assessment and roadmap for production deployment

---

## Executive Summary

This document provides a comprehensive review of the GHI Beacon codebase and outlines a practical 5-week plan to prepare the system for production deployment. The architecture is solid overall, but there are some critical gaps (particularly around testing) that need to be addressed before we can confidently ship to production.

**Bottom line:** The core architecture is well-designed. We just need to add the safety nets and production infrastructure around it.

---

## Current Architecture

GHI Beacon is a microservices-based disease surveillance platform that pulls outbreak data from multiple sources (WHO, ECDC, ProMED, CDC) and provides structured workflows for triage, risk assessment, and escalation.

### High-Level Architecture

```
External Data Sources (WHO, ECDC, ProMED, CDC)
    ↓
Backend Service (FastAPI)
    - Data collectors (scheduled polling)
    - REST API (authentication, CRUD operations)
    - ML integration layer
    ↓
Data Layer (PostgreSQL + Redis)
    ↓
AI Service (PandemIQ - separate container)
    - Inference (Llama 3.1-8B)
    - RLHF training (Reward model + PPO)
    ↓
Frontend (React + TypeScript)
    - Dashboard, Triage, Assessment, Escalation views
```

### Project Structure

The codebase is organized into three main areas:

**Backend** (`backend/app/`)
- `main.py` - FastAPI application and collector orchestration
- `api/v1/` - REST endpoints (8 modules covering auth, signals, assessments, etc.)
- `services/` - Business logic (11 modules including collectors and integrations)
- `ml/` - Machine learning components (training queue, reward model, PPO trainer)
- `models/` - Database models (SQLAlchemy ORM + Pydantic schemas)

**Frontend** (`frontend/src/`)
- `App.tsx` - Main application with routing
- `components/` - Reusable UI components (6 modules)
- `views/` - Page-level components (7 modules)
- `hooks/` - Custom React hooks (4 modules)
- `api/` - API client layer

**AI Service** (`services/pandemiq-service/`)
- Separate microservice for GPU-intensive ML workloads
- Handles inference and RLHF training
- Keeps heavy dependencies isolated from main backend

---

## What's Working Well

### Clean Architecture
The codebase follows good separation of concerns. API routes are thin and delegate to service layer. Business logic is isolated from data access. The ML workload is properly separated into its own service.

### Async-First Design
All data collectors use async/await properly. Background tasks are isolated correctly. CPU-bound ML operations use ThreadPoolExecutor to avoid blocking the event loop.

### Security Foundations
JWT authentication is implemented correctly. Passwords are hashed with bcrypt. Role-based access control is in place. No secrets are hardcoded.

### Scalability Ready
The design is stateless (JWT tokens). Database connection pooling is configured. Redis is ready for caching and queues. The Docker Compose setup provides a clear path to Kubernetes if needed.

---

## Gaps That Need Addressing

### 1. No Test Suite (Critical)

The `backend/tests/` directory exists but is completely empty. There's no test infrastructure at all for the frontend either.

**Why this matters:** Without tests, we have no safety net for refactoring or deployments. Any code change is risky. We can't confidently deploy to production.

**Priority:** Highest

### 2. No Database Migration System

The code currently uses `Base.metadata.create_all()` which isn't production-safe. There's no version control for schema changes and no rollback capability.

**Why this matters:** Schema changes in production are risky without proper migration tooling. We need Alembic.

**Priority:** High

### 3. Large API Modules

Some API modules are getting large (500+ lines). This makes them harder to maintain and test.

**Why this matters:** Code organization affects long-term maintainability.

**Priority:** Medium

### 4. Inconsistent Error Handling

Some endpoints use `HTTPException`, others use bare `raise` statements. There's no centralized error handler.

**Why this matters:** Inconsistent error responses make the API harder to consume.

**Priority:** Medium

### 5. Basic Frontend State Management

The frontend uses React Context, which works but has limitations. Some components have prop drilling issues.

**Why this matters:** As the app grows, state management will become more complex.

**Priority:** Low

---

## 5-Week Development Plan

### Week 1-2: Testing Foundation (Critical Priority)

This is the most important phase. We need comprehensive test coverage before production deployment.

**Backend Testing Setup:**

Create a proper test structure:
```
backend/tests/
├── conftest.py              # Pytest fixtures
├── fixtures/                # Shared test data
├── unit/                    # Unit tests for services, models
├── integration/             # API endpoint tests
└── e2e/                     # End-to-end workflow tests
```

Install testing dependencies:
```
pytest
pytest-asyncio
pytest-cov
httpx (for TestClient)
faker (test data generation)
```

Set up basic fixtures for database and authentication, then write tests for:
- Authentication flows (login, token validation, RBAC)
- Data collectors (parsing logic, error handling)
- RLHF training queue
- All API endpoints

**Target:** 80% code coverage minimum

**Frontend Testing Setup:**

Add Vitest and React Testing Library:
```
@testing-library/react
@testing-library/jest-dom
@testing-library/user-event
vitest
```

Write tests for:
- Key components (SignalCard, AssessmentForm, MapView)
- Main views (Dashboard, Triage)
- Custom hooks (useAuth, useSignals)
- Integration flows (authentication, signal triage)

**Target:** 70% code coverage minimum

### Week 2: Database Migrations

Set up Alembic for database version control.

**Steps:**
1. Install Alembic
2. Initialize with `alembic init alembic`
3. Configure connection to database
4. Generate initial migration from current schema
5. Remove `create_all()` from main.py
6. Add migration check on application startup

This gives us proper schema version control and rollback capability.

### Week 3: Production Hardening

Add the infrastructure needed for production deployment.

**Environment Validation**

Use Pydantic Settings to validate all required environment variables on startup. This prevents silent fallbacks (like accidentally running on SQLite in production).

Create a `config.py` with strict validation for:
- Database URL (must be PostgreSQL)
- Redis URL
- JWT secret key
- PandemIQ service URL
- CORS origins

The app will fail fast on startup if any required variable is missing.

**Structured Logging**

Implement JSON logging for better observability:
- Structured format for log aggregation
- Configurable log levels
- Suppress noisy library logs

**JWT Token Blacklist**

Implement Redis-based token blacklist so logout actually invalidates tokens. Currently tokens remain valid until expiration even after logout.

**Rate Limiting (Optional)**

Since our endpoints primarily pull data from external sources rather than serve data publicly, rate limiting is less critical than for a typical public API. However, we should still protect a few specific endpoints:

1. `/auth/login` - Prevent brute force attacks (5 requests/minute)
2. Manual collector triggers - Prevent abuse (10 requests/hour)
3. AI batch operations - Protect GPU resources (20 requests/hour)

Background collector tasks don't need rate limiting since they already have interval controls.

**Comprehensive Health Checks**

Add a `/health/ready` endpoint that actually checks dependencies:
- Database connectivity
- Redis connectivity
- PandemIQ service availability

Return 503 if any dependency is unhealthy. This is critical for Kubernetes readiness probes.

### Week 4: Code Organization

Refactor large modules for better maintainability.

**Split Large API Modules**

Break up the 500+ line modules into smaller, focused files:
```
api/v1/signals/
├── routes.py       # Endpoint definitions
├── schemas.py      # Pydantic models
├── service.py      # Business logic
└── dependencies.py # Shared dependencies
```

**Centralized Error Handling**

Create custom exception classes and a centralized error handler. This ensures consistent error responses across all endpoints.

**Frontend State Management**

Consider migrating from React Context to Zustand for better state management. This is optional but will help as the app grows.

### Week 5: CI/CD Pipeline

Set up automated testing and deployment.

**GitHub Actions Workflow:**
- Run backend tests on every PR
- Run frontend tests on every PR
- Check code coverage
- Build Docker images
- Deploy to staging on merge to main

This ensures all code is tested before deployment and provides automated deployment to staging.

---

## Implementation Priority

| Phase | Priority | Effort | Impact | Timeline |
|-------|----------|--------|--------|----------|
| Testing Foundation | Critical | High | Very High | Week 1-2 |
| Database Migrations | High | Medium | High | Week 2 |
| Production Hardening | Medium | Medium | High | Week 3 |
| Code Refactoring | Low | High | Medium | Week 4 |
| CI/CD Pipeline | Low | Medium | High | Week 5 |

---

## Success Criteria

**After Testing Phase:**
- Backend coverage ≥ 80%
- Frontend coverage ≥ 70%
- All critical paths tested
- Tests running in CI

**After Migrations Phase:**
- Alembic configured and working
- All schema changes versioned
- Rollback tested

**After Hardening Phase:**
- Environment validation working
- JSON logging implemented
- Token blacklist functional
- Health checks comprehensive

**After Refactoring Phase:**
- No files over 300 lines
- Centralized error handling
- Improved state management

**After CI/CD Phase:**
- Automated testing on all PRs
- Automated deployment to staging
- Code coverage tracking

---

## Conclusion

The GHI Beacon codebase has a solid architectural foundation. The microservices design is clean, the async patterns are correct, and the security basics are in place. The main gap is the complete absence of automated testing, which is critical for production deployment.

Following this 5-week plan will add the necessary safety nets and production infrastructure to make this a production-grade system.

**Recommended Next Steps:**
1. Review and approve this plan
2. Start Phase 1 (Testing) immediately
3. Set up weekly check-ins to track progress
4. Adjust timeline based on available resources

**Estimated Effort:** 5-6 weeks with one full-time developer

---

**Questions or concerns?** This plan is flexible and can be adjusted based on priorities and constraints.
