from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, login_required
from extensions import db
from models import User, Organization, Membership, Invite
from datetime import datetime
import re

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')

def _slugify(text):
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_]+', '-', text)
    return text


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        org_name = request.form['org_name'].strip()
        password = request.form['password']

        if not email or not org_name or not password:
            flash('All fields are required')  
            return render_template('auth/register.html')
        
        exist = User.query.filter_by(email=email).first()
        if exist:
            flash("email already Exist")
            return render_template('auth/register.html')
        
        slug = _slugify(org_name)
        if Organization.query.filter_by(slug=slug).first():
            flash('Organization name already taken')
            return render_template('auth/register.html')

        user = User(email=email)
        user.set_password(password)
        db.session.add(user)

        org = Organization(name=org_name, slug=slug)
        db.session.add(org)
        db.session.flush()  # get user.id and org.id before commit

        membership = Membership(user_id=user.id, org_id=org.id, role='admin')
        db.session.add(membership)
        db.session.commit()

        login_user(user)
        return redirect(url_for('admin.get_dashboard'))

    return render_template('auth/register.html')

@auth_bp.route('/login', methods = ['GET','POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            flash('Invalid email or password')  # vague on purpose, don't hint which is wrong
            return redirect(url_for('auth.login'))
        
        login_user(user)
        return redirect(url_for('admin.get_dashboard'))
        
    return render_template('auth/login.html')
    
@auth_bp.route('/join/<token>', methods=['GET', 'POST'])
def join(token):
    if request.method == 'GET':
        invite = Invite.query.filter_by(token=token).first()
        now = datetime.now()
        if not invite or invite.expires_at < now:
            flash('Invite doesn\'t exist anymore')  # vague on purpose, don't hint which is wrong
            return redirect(url_for('auth.login'))
        return render_template('auth/join.html', invite=invite, token=token)
    
    if request.method == 'POST':
        invite = Invite.query.filter_by(token=token).first()
        now = datetime.now()
        if not invite or invite.expires_at < now:
            flash('Invite doesn\'t exist anymore')  # vague on purpose, don't hint which is wrong
            return redirect(url_for('auth.login'))

        password = request.form.get('password', '')
        if not password:
            flash('Password is required')
            return render_template('auth/join.html', invite=invite, token=token)

        user = User(email=invite.email)
        user.set_password(password)

        db.session.add(user)
        db.session.flush()

        membership = Membership(user_id=user.id, org_id=invite.org_id, role='member')
        db.session.add(membership)

        db.session.delete(invite)
        db.session.commit()

        login_user(user)
        return redirect(url_for('admin.get_dashboard'))


@auth_bp.route('/logout') 
@login_required 
def logout():
    logout_user()
    return redirect(url_for('auth.login'))

    



