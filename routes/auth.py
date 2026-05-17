from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, login_required
from extensions import db
from models import Dentist

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form['email']
        clinic_name = request.form['clinic_name']
        doctor_name = request.form['doctor_name']
        password = request.form['password']

        if not email or not clinic_name or not doctor_name or not password:
            flash('All fields are required')  
            return render_template('auth/register.html')
        
        email = email.strip().lower()
        exist = Dentist.query.filter_by(email=email).first()
        if exist:
            flash("email already Exist")
            return render_template('auth/register.html')

        registered_dentist = Dentist(email=email, clinic_name=clinic_name, doctor_name=doctor_name)
        registered_dentist.set_password(password)#set_password hashes the password

        db.session.add(registered_dentist) #puts obj in the cart 
        db.session.commit()#atually writes to the DB

        login_user(registered_dentist)
        return redirect(url_for('admin.get_dashboard'))

    return render_template('auth/register.html')

@auth_bp.route('/login', methods = ['GET','POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        dentist = Dentist.query.filter_by(email=email).first()

        if not dentist or not dentist.check_password(password):
            flash('Invalid email or password')  # vague on purpose, don't hint which is wrong
            return redirect(url_for('auth.login'))
        
        login_user(dentist)
        return redirect(url_for('admin.get_dashboard'))
    
    return render_template('auth/login.html')
    

@auth_bp.route('/logout') 
@login_required 
def logout():
    logout_user()
    return redirect(url_for('auth.login'))

    



