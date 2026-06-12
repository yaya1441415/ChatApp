import uuid
from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db, login_manager

class Document(db.Model):
    __tablename__ = 'document'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dentist_id = db.Column(db.String(36), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    file_type = db.Column(db.String(20), nullable=False)
    processed = db.Column(db.Boolean, default=False)
    chunk_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    job_id = db.Column(db.String(64))

class WidgetConfig(db.Model):
    __tablename__ = 'widget_configs'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dentist_id = db.Column(db.String(36), nullable=False, index=True)
    bot_name = db.Column(db.String(100), default='RAG Assistant')
    primary_color = db.Column(db.String(7), default='#2563eb')
    welcome_message = db.Column(db.Text, default='Hello! How can I help you today?')
    top_k = db.Column(db.Integer, default=5)
    retrieval_threshold = db.Column(db.Float, default=0.3)
    cached_analysis = db.Column(db.Text, nullable=True)
    cached_analysis_count = db.Column(db.Integer, default=0)
    api_key = db.Column(db.String(64), unique=True, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class Embedding(db.Model):
    __tablename__ = 'embeddings'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dentist_id = db.Column(db.String(36), nullable=False, index=True)
    document_id = db.Column(db.String(36), db.ForeignKey('document.id'), nullable=False, index=True)
    chunk_text = db.Column(db.Text, nullable=False)
    embedding_json = db.Column(db.Text, nullable=False)
    parent_id = db.Column(db.String(36), db.ForeignKey('parent_chunks.id'), nullable=True)

class ChatLog(db.Model):
    __tablename__ = 'chat_logs'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dentist_id = db.Column(db.String(36), nullable=False, index=True)
    question = db.Column(db.Text, nullable=False)
    answered = db.Column(db.Boolean, default=True)
    asked_at = db.Column(db.DateTime, default=datetime.utcnow)

class EvalLog(db.Model):
    __tablename__ = 'eval_logs'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dentist_id = db.Column(db.String(36), nullable=False)
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)
    relevancy_score = db.Column(db.Float, nullable=True)
    relevancy_reason = db.Column(db.Text, nullable=True)
    chunks_used = db.Column(db.Text, nullable=True)
    faithfulness_score = db.Column(db.Float, nullable=True)
    faithfulness_reason = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ParentChunk(db.Model):
    __tablename__ = 'parent_chunks'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dentist_id = db.Column(db.String(36), nullable=False, index=True)
    document_id = db.Column(db.String(36), db.ForeignKey('document.id'), nullable=False)
    text = db.Column(db.Text, nullable=False)
 
class Organization(db.Model):
    __tablename__ = 'organizations'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(200), nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def get_id(self):
        return str(self.id)

# Why a separate Membership table?
# Because one user can belong to multiple organizations. 
# A consultant might be admin in 3 different companies. 
# You can't store that in the User row itself.
class Membership(db.Model):
    __tablename__ = 'memberships'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False, index=True)
    org_id = db.Column(db.String(36), db.ForeignKey('organizations.id'), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False, default='viewer')
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)

class Invite(db.Model):
    __tablename__ = 'Invite'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email = db.Column(db.String(120), unique=False, nullable=False, index=True)
    org_id = db.Column(db.String(36), db.ForeignKey('organizations.id'), nullable=False, index=True)
    token = db.Column(db.String(36), nullable= False, index= True)
    expires_at = db.Column(db.DateTime, nullable=False)


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(user_id)


