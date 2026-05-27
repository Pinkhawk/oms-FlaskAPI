import os
import redis
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_jwt_extended import JWTManager
from flask_session import Session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_cors import CORS
from flasgger import Swagger
from celery import Celery
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.flask import FlaskInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

from app.config import config

# Extensions
db = SQLAlchemy()
migrate = Migrate()
jwt = JWTManager()
sess = Session()
limiter = Limiter(key_func=get_remote_address)
celery = Celery()


def create_app(config_name=None):
    if config_name is None:
        config_name = os.getenv("FLASK_ENV", "default")

    app = Flask(__name__)
    app.config.from_object(config[config_name])

    # ── Extensions ────────────────────────────────────────────────────────────
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    CORS(app, supports_credentials=True)
    limiter.init_app(app)

    # Redis session store
    app.config["SESSION_REDIS"] = redis.from_url(app.config["REDIS_URL"])
    sess.init_app(app)

    # ── Celery ────────────────────────────────────────────────────────────────
    celery.conf.update(
        broker_url=app.config["CELERY_BROKER_URL"],
        result_backend=app.config["CELERY_RESULT_BACKEND"],
        task_serializer=app.config["CELERY_TASK_SERIALIZER"],
        result_serializer=app.config["CELERY_RESULT_SERIALIZER"],
        accept_content=app.config["CELERY_ACCEPT_CONTENT"],
        timezone=app.config["CELERY_TIMEZONE"],
    )

    class ContextTask(celery.Task):
        def __call__(self, *args, **kwargs):
            with app.app_context():
                return self.run(*args, **kwargs)

    celery.Task = ContextTask

    # ── OpenTelemetry ─────────────────────────────────────────────────────────
    provider = TracerProvider()
    try:
        exporter = OTLPSpanExporter(endpoint=app.config["OTEL_EXPORTER_OTLP_ENDPOINT"])
        provider.add_span_processor(BatchSpanProcessor(exporter))
    except Exception:
        pass  # Silently skip if collector not available in dev
    trace.set_tracer_provider(provider)
    FlaskInstrumentor().instrument_app(app)
    SQLAlchemyInstrumentor().instrument()

    # ── Swagger ───────────────────────────────────────────────────────────────
    swagger_config = {
        "headers": [],
        "specs": [{"endpoint": "apispec", "route": "/apispec.json", "rule_filter": lambda rule: True, "model_filter": lambda tag: True}],
        "static_url_path": "/flasgger_static",
        "swagger_ui": True,
        "specs_route": "/docs/",
    }
    swagger_template = {
        "swagger": "2.0",
        "info": {"title": "Office Management API", "description": "REST API for Office Management System", "version": "1.0.0"},
        "securityDefinitions": {
            "BearerAuth": {"type": "apiKey", "name": "Authorization", "in": "header", "description": "JWT token: Bearer <token>"}
        },
        "security": [{"BearerAuth": []}],
        "consumes": ["application/json"],
        "produces": ["application/json"],
    }
    Swagger(app, config=swagger_config, template=swagger_template)

    # ── JWT Error Handlers ────────────────────────────────────────────────────
    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        return {"error": "Token has expired", "code": "TOKEN_EXPIRED"}, 401

    @jwt.invalid_token_loader
    def invalid_token_callback(error):
        return {"error": "Invalid token", "code": "INVALID_TOKEN"}, 401

    @jwt.unauthorized_loader
    def missing_token_callback(error):
        return {"error": "Authorization token required", "code": "MISSING_TOKEN"}, 401

    # ── Blueprints ────────────────────────────────────────────────────────────
    from app.routes.auth import auth_bp
    from app.routes.employees import employees_bp
    from app.routes.departments import departments_bp
    from app.routes.attendance import attendance_bp
    from app.routes.leaves import leaves_bp
    from app.routes.payroll import payroll_bp

    prefix = "/api/v1"
    app.register_blueprint(auth_bp,        url_prefix=f"{prefix}/auth")
    app.register_blueprint(employees_bp,   url_prefix=f"{prefix}/employees")
    app.register_blueprint(departments_bp, url_prefix=f"{prefix}/departments")
    app.register_blueprint(attendance_bp,  url_prefix=f"{prefix}/attendance")
    app.register_blueprint(leaves_bp,      url_prefix=f"{prefix}/leaves")
    app.register_blueprint(payroll_bp,     url_prefix=f"{prefix}/payroll")

    # ── Health Check ──────────────────────────────────────────────────────────
    @app.get("/health")
    def health():
        return {"status": "ok", "service": "office-management-api"}

    return app
