import os
from flask import Flask
from config import Config
from flask_migrate import Migrate
from extensions import db, login_manager, limiter


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    db.init_app(app)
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

    with app.app_context():
        db.create_all()
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        os.makedirs(app.config['CHROMA_DB_PATH'], exist_ok=True)

        # warm up reranker at startup so first user request isn't slow
        from services.rag_service_test import _get_reranker
        _get_reranker()

    return app


if __name__ == '__main__':
    app = create_app()
    app.run(debug=True, use_reloader=False)
