# 🏢 Office Management API

A production-ready Flask REST API for managing employees, attendance, leaves, departments, and payroll.

## 🧰 Tech Stack

| Layer | Technology |
|---|---|
| Framework | Flask 3 + Gunicorn |
| Database | PostgreSQL 16 + SQLAlchemy |
| Auth | JWT + Flask-Session + Google OAuth + RBAC |
| Cache | Redis |
| Async Tasks | Celery + Celery Beat |
| API Docs | Swagger (Flasgger) |
| Reverse Proxy | Nginx |
| Observability | OpenTelemetry + OTLP Collector |
| Rate Limiting | Flask-Limiter (Redis-backed) |
| CI/CD | GitHub Actions |
| Containers | Docker + Docker Compose |

---

## 📁 Project Structure

```
office-management/
├── app/
│   ├── __init__.py          # App factory, extensions, blueprints
│   ├── config.py            # Dev / Prod / Test configs
│   ├── models/
│   │   └── __init__.py      # SQLAlchemy models (Employee, Dept, Leave, etc.)
│   ├── routes/
│   │   ├── auth.py          # Register, Login, Refresh, Logout, OAuth
│   │   ├── employees.py     # CRUD employees
│   │   ├── departments.py   # Departments + manager assignment
│   │   ├── attendance.py    # Check-in/out, records, reports
│   │   ├── leaves.py        # Apply, review, cancel leaves
│   │   └── payroll.py       # Payroll CRUD + mark paid + bulk process
│   ├── middleware/
│   │   └── rbac.py          # roles_required, min_role_required, self_or_roles
│   ├── services/
│   │   └── cache.py         # Redis cache helpers + @cached decorator
│   └── tasks/
│       └── __init__.py      # Celery tasks (payroll, notifications, auto-absent)
├── nginx/
│   ├── nginx.conf           # Main Nginx config
│   └── conf.d/default.conf  # Server block + rate limiting
├── scripts/
│   └── seed.py              # DB seed (departments + super admin)
├── tests/
│   └── test_api.py          # Pytest test suite
├── .github/workflows/
│   └── ci-cd.yml            # GitHub Actions CI/CD pipeline
├── otel-config.yaml         # OpenTelemetry collector config
├── docker-compose.yml
├── Dockerfile
├── Makefile
├── requirements.txt
└── run.py                   # Entry point + Celery beat schedule
```

---

## 🚀 Quick Start

### 1. Clone & configure
```bash
git clone <repo>
cd office-management
cp .env.example .env
# Edit .env with your values
```

### 2. Start everything
```bash
make build
make up
make migrate
make seed
```

### 3. Access
| Service | URL |
|---|---|
| API | http://localhost/api/v1 |
| Swagger Docs | http://localhost/docs |
| Flower (Celery) | http://localhost:5555 |

### Default Super Admin
```
Email:    admin@office.com
Password: Admin@1234
```

---

## 🔐 Authentication

### JWT Flow
```
POST /api/v1/auth/register   → get access + refresh tokens
POST /api/v1/auth/login      → get access + refresh tokens
POST /api/v1/auth/refresh    → new access token (send refresh token)
POST /api/v1/auth/logout     → revoke current token
GET  /api/v1/auth/me         → current user profile
```

### Google OAuth Flow
```
1. Redirect user → GET /api/v1/auth/oauth/google
2. Google redirects back → GET /api/v1/auth/oauth/google/callback?code=...
3. Returns JWT tokens
```

### Send JWT in requests
```
Authorization: Bearer <access_token>
```

---

## 👥 RBAC Roles

```
super_admin  → Full access
admin        → Manage employees, departments, payroll
hr           → View all staff, manage leaves & attendance
manager      → Review leaves, view team attendance
employee     → Own profile, check-in/out, apply leaves
```

---

## 📋 API Endpoints

### Auth
| Method | Endpoint | Access |
|---|---|---|
| POST | /auth/register | Public |
| POST | /auth/login | Public |
| POST | /auth/refresh | JWT (refresh) |
| POST | /auth/logout | JWT |
| GET | /auth/me | JWT |
| GET | /auth/oauth/google | Public |

### Employees
| Method | Endpoint | Access |
|---|---|---|
| GET | /employees/ | HR+ |
| GET | /employees/:id | Self or HR+ |
| POST | /employees/ | HR+ |
| PUT | /employees/:id | Self or HR+ |
| DELETE | /employees/:id | Admin+ |

### Departments
| Method | Endpoint | Access |
|---|---|---|
| GET | /departments/ | Any JWT |
| GET | /departments/:id | Any JWT |
| POST | /departments/ | Admin+ |
| PUT | /departments/:id | Admin+ |
| DELETE | /departments/:id | Super Admin |

### Attendance
| Method | Endpoint | Access |
|---|---|---|
| POST | /attendance/check-in | Any JWT |
| POST | /attendance/check-out | Any JWT |
| GET | /attendance/my | Any JWT |
| GET | /attendance/ | HR+ |
| PUT | /attendance/:id | HR+ |
| POST | /attendance/report | Any JWT (async) |

### Leaves
| Method | Endpoint | Access |
|---|---|---|
| POST | /leaves/apply | Any JWT |
| GET | /leaves/my | Any JWT |
| GET | /leaves/ | Manager+ |
| PUT | /leaves/:id/review | Manager+ |
| PUT | /leaves/:id/cancel | Self or HR+ |

### Payroll
| Method | Endpoint | Access |
|---|---|---|
| GET | /payroll/ | HR+ |
| GET | /payroll/my | Any JWT |
| GET | /payroll/:id | Self or HR+ |
| POST | /payroll/ | HR+ |
| PUT | /payroll/:id | HR+ |
| PUT | /payroll/:id/mark-paid | Admin+ |
| POST | /payroll/process-bulk | Admin+ (Celery) |
| DELETE | /payroll/:id | Super Admin |

---

## ⚙️ Celery Tasks

| Task | Trigger | Description |
|---|---|---|
| `process_monthly_payroll` | Manual / Admin API | Bulk-generate payroll for all employees |
| `send_leave_notification` | Auto on leave events | Notify employee of leave status change |
| `auto_mark_absent` | Cron — daily 11 PM | Mark employees absent if no check-in |
| `generate_attendance_report` | Manual API | Async monthly attendance summary |

---

## 🧪 Running Tests
```bash
make test
# or
pytest tests/ -v
```

---

## 🐳 Docker Services

| Container | Purpose | Port |
|---|---|---|
| office_api | Flask + Gunicorn | (internal) |
| office_nginx | Reverse proxy | 80, 443 |
| office_postgres | PostgreSQL | (internal) |
| office_redis | Cache + broker | (internal) |
| office_celery_worker | Task worker | — |
| office_celery_beat | Task scheduler | — |
| office_flower | Celery monitor | 5555 |
| office_otel | OTLP collector | 4317, 4318 |

---

## 🔄 CI/CD Pipeline (GitHub Actions)

```
Push to main
  │
  ├─► Test (pytest + lint)
  │
  ├─► Build Docker image → push to GHCR
  │
  └─► Deploy via SSH → docker compose up -d + flask db upgrade
```

Required GitHub Secrets:
- `PROD_HOST`, `PROD_USER`, `PROD_SSH_KEY`
