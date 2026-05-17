from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, jsonify
from flask_login import login_required, current_user
from extensions import db
from services.document_processor import process_document, delete_document_chunks
from models import Document, WidgetConfig, ChatLog
from collections import Counter
import secrets
from groq import Groq
import os
import uuid


admin_bp = Blueprint('admin', __name__, url_prefix='/admin')

@admin_bp.route('/dashboard', methods=['GET'])
@login_required
def get_dashboard():
    # get all docs that belong to this dentist only
    docs = Document.query.filter_by(dentist_id=current_user.id).all()
    
    # get their widget settings (could be None if they haven't set it up yet)
    widget = WidgetConfig.query.filter_by(dentist_id=current_user.id).first()
    
    # build the <script> tag they paste into their website
    embed_code = f'<script src="{request.host_url}static/widget.js" data-dentist-id="{current_user.id}"></script>'
    
    # hand everything to the template
    return render_template('admin/dashboard.html', docs=docs, widget=widget, embed_code=embed_code)


@admin_bp.route('/upload', methods=['POST'])
@login_required
def upload():
    file = request.files.get('file')

    if not file or not file.filename:
        flash('No File Uploaded')
        return redirect(url_for('admin.get_dashboard'))
    
    if '.' not in file.filename:
        flash('wrong File Type.')
        return redirect(url_for('admin.get_dashboard'))
   
    
    extension = file.filename.rsplit('.', 1)[1].lower()

    if extension not in current_app.config['ALLOWED_EXTENSIONS']:
        flash('Type of File is not Supported')
        return redirect(url_for('admin.get_dashboard'))
    
    doc_id = str(uuid.uuid4())
    safe_filename = f"{doc_id}.{extension}"

    that_path = os.path.join(current_app.config['UPLOAD_FOLDER'], safe_filename)
    file.save(that_path)

    doc = Document(id=doc_id, dentist_id=current_user.id, filename=safe_filename,
            original_filename=file.filename, file_type=extension, processed=False)
    
    db.session.add(doc)
    db.session.commit()

    length = process_document(that_path, extension, current_user.id, doc.id, current_app.config['CHROMA_DB_PATH'], os.environ['GROQ_API_KEY'])
    doc.processed = True
    doc.chunk_count = length
    db.session.commit()


    flash('File uploaded successfully')
    return redirect(url_for('admin.get_dashboard'))
    

@admin_bp.route('/document/<doc_id>/delete', methods=['POST'])
@login_required
def delete(doc_id):
    doc = Document.query.filter_by(id=doc_id, dentist_id=current_user.id).first_or_404()
    
    path = os.path.join(current_app.config['UPLOAD_FOLDER'], doc.filename)
    if os.path.exists(path):
        os.remove(path)

    delete_document_chunks(current_user.id, doc_id, current_app.config['CHROMA_DB_PATH'])

    db.session.delete(doc)
    db.session.commit()

    flash('Success!! File Deleted')
    return redirect(url_for('admin.get_dashboard'))


@admin_bp.route('/widget', methods= ["GET", "POST"])
@login_required
def getWidget():
    widget = WidgetConfig.query.filter_by(dentist_id=current_user.id).first()

    if not widget:
        widget = WidgetConfig(
            dentist_id=current_user.id,
            api_key=secrets.token_urlsafe(32)    
        )
        db.session.add(widget)
        db.session.commit()

    if request.method == "POST":
        widget.bot_name = request.form['bot_name']
        widget.primary_color = request.form['primary_color']
        widget.welcome_message = request.form['welcome_message']
        widget.top_k = max(1, min(20, int(request.form.get('top_k', 5))))
        db.session.commit()
        flash('Widget saved')
        return redirect(url_for('admin.get_dashboard'))

    return render_template('admin/widget.html', widget=widget)
        
@admin_bp.route('/analytics')
@login_required
def analytics():
    logs = ChatLog.query.filter_by(dentist_id=current_user.id).all()
    total = len(logs)

    counter = Counter(log.question.lower().strip() for log in logs)
    top_questions = counter.most_common(20)
    

    # calculate percentage for each
    questions_with_pct=[
        {'question': q, 'count': c, 'pct': round(c / total * 100, 1)}
        for q, c in top_questions
    ] if total > 0 else []

    return render_template('admin/analytics.html',
                           questions=questions_with_pct,
                           total=total)


@admin_bp.route('/analyze', methods=['POST'])
@login_required
def analyze():
    logs = ChatLog.query.filter_by(dentist_id=current_user.id).all()
    if not logs:
        return jsonify({'analysis': 'No questions recorded yet.'})

    total = len(logs)

    # return cached result if no new questions since last analysis
    widget = WidgetConfig.query.filter_by(dentist_id=current_user.id).first()
    if widget and widget.cached_analysis and widget.cached_analysis_count == total:
        return jsonify({'analysis': widget.cached_analysis, 'cached': True})

    counter = Counter(log.question.lower().strip() for log in logs)
    top_questions = counter.most_common(20)
    questions_text = '\n'.join(f'- "{q}" (asked {c} times)' for q, c in top_questions)

    prompt = f"""Here are the most common questions patients ask this dental clinic chatbot:

{questions_text}

Analyze these and tell me:
1. What information are patients looking for most?
2. What content gaps exist — what should the dentist upload?
3. Why might patients NOT be booking appointments based on these questions?
4. What 3 actions should the dentist take to improve conversions?

Be specific and concise."""

    client = Groq(api_key=os.environ['GROQ_API_KEY'])
    response = client.chat.completions.create(
        model='llama-3.3-70b-versatile',
        messages=[{'role': 'user', 'content': prompt}],
        max_tokens=1024,
        stream=False
    )

    analysis = response.choices[0].message.content

    # save to cache
    if widget:
        widget.cached_analysis = analysis
        widget.cached_analysis_count = total
        db.session.commit()

    return jsonify({'analysis': analysis, 'cached': False})

