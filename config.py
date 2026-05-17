import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


DATA_DIR = os.environ.get('DATA_DIR', BASE_DIR)


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-change-in-production')
    # Railway injects DATABASE_URL for PostgreSQL; fall back to SQLite locally
    _db_url = os.environ.get('DATABASE_URL', '')
    if _db_url.startswith('postgres://'):
        _db_url = _db_url.replace('postgres://', 'postgresql://', 1)
    SQLALCHEMY_DATABASE_URI = _db_url or f"sqlite:///{os.path.join(BASE_DIR, 'dentist_chatbot.db')}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    ANTHROPIC_API_KEY = os.environ.get('ANTHROPIC_API_KEY', '')
    UPLOAD_FOLDER = os.path.join(DATA_DIR, 'uploads')
    CHROMA_DB_PATH = os.path.join(DATA_DIR, 'chroma_db')
    MAX_CONTENT_LENGTH = 50 * 1024 * 1024  # 50 MB
    ALLOWED_EXTENSIONS = {'pdf', 'docx', 'doc', 'txt', 'pptx', 'csv'}
    RATELIMIT_STORAGE_URI = 'memory://'
