import uuid
from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db, login_manager

class Dentist(UserMixin, db.Model):
    __tablename__ = 'dentists'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    clinic_name = db.Column(db.String(200), nullable = False)
    doctor_name = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    documents = db.relationship('Document', backref='dentist', lazy='dynamic', cascade='all, delete-orphan')
    widget_config = db.relationship('WidgetConfig', backref='dentist', uselist=False, cascade='all, delete-orphan')


    def set_password(self, password):
        self.password_hash =  generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def get_id(self):
        return str(self.id)
    
class Document(db.Model):
    __tablename__ = 'document'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dentist_id =  db.Column(db.String(36), db.ForeignKey('dentists.id'), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    file_type = db.Column(db.String(20), nullable=False)
    processed = db.Column(db.Boolean, default=False)
    chunk_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class WidgetConfig(db.Model):
    __tablename__ = 'widget_configs'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dentist_id = db.Column(db.String(36), db.ForeignKey('dentists.id'), unique=True, nullable=False)
    bot_name = db.Column(db.String(100), default='Dental Assistant')
    primary_color = db.Column(db.String(7), default='#2563eb')
    welcome_message = db.Column(db.Text, default='Hello! How can I help you today?')
    top_k = db.Column(db.Integer, default=5)
    cached_analysis = db.Column(db.Text, nullable=True)
    cached_analysis_count = db.Column(db.Integer, default=0)
    api_key = db.Column(db.String(64), unique=True, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class ChatLog(db.Model):
    __tablename__ = 'chat_logs'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dentist_id = db.Column(db.String(36), db.ForeignKey('dentists.id'), nullable=False, index=True)
    question = db.Column(db.Text, nullable=False)
    answered = db.Column(db.Boolean, default=True)
    asked_at = db.Column(db.DateTime, default=datetime.utcnow)

@login_manager.user_loader
def load_user(user_id):
    return Dentist.query.get(user_id)


