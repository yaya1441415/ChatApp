from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_limiter import Limiter
from celery import Celery
from flask_limiter.util import get_remote_address


db = SQLAlchemy()
login_manager = LoginManager()
celery = Celery(__name__, broker='redis://localhost:6379/0', backend='redis://localhost:6379/0')



#tells who is making the requestsby their IP
limiter = Limiter(key_func=get_remote_address)#key_func=get_remote_address means rate limiting is per IP address. Show me when done.

