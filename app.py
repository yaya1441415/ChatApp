import os
from flask import Flask
from config import Config
from flask_migrate import Migrate
from extensions import db, login_manager, limiter, celery
from prometheus_flask_exporter import PrometheusMetrics


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    PrometheusMetrics(app)
    db.init_app(app)
    celery.conf.update(app.config)
    celery.config_from_object(app.config, namespace='CELERY')
    limiter.init_app(app)
    Migrate(app, db)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message_category = 'error'

    from routes.auth import auth_bp
    from routes.admin import admin_bp
    from routes.chat import chat_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(chat_bp)

    @app.context_processor
    def inject_role():
        from flask_login import current_user
        if current_user.is_authenticated:
            from models import Membership, Organization
            membership = Membership.query.filter_by(user_id=current_user.id).first()
            org = Organization.query.get(membership.org_id) if membership else None
            return {'role': membership.role if membership else 'member', 'org': org}
        return {'role': None, 'org': None}

    with app.app_context():
        db.create_all()
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

        # warm up reranker at startup so first user request isn't slow
        from services.rag_service_test import _get_reranker, _get_model
        _get_model()
        _get_reranker()

    return app


import services.document_processor  # noqa: F401 — registers celery tasks

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True, use_reloader=False)
