from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, jsonify
from flask_login import login_required, current_user
from extensions import db
from services.document_processor import process_document, delete_document_chunks, process_document_task
from models import Document, Invite, WidgetConfig, ChatLog, EvalLog, Membership, Organization, User
from services.rag_service_test import _retreive, _rerank
from services.evaluator import score_faithfulness, score_relevancy, score_precision_at_k
from collections import Counter
from datetime import datetime, timedelta
from celery.result import AsyncResult
import json
import secrets
from groq import Groq
import os
import uuid


admin_bp = Blueprint('admin', __name__, url_prefix='/admin')

@admin_bp.route('/dashboard', methods=['GET'])
@login_required
def get_dashboard():
    org = get_current_org()
    if not org:
        flash('No organization found')
        return redirect(url_for('auth.logout'))
    docs = Document.query.filter_by(dentist_id=org.id).all()
    widget = WidgetConfig.query.filter_by(dentist_id=org.id).first()
    embed_code = f'<script src="{request.host_url}static/widget.js" data-dentist-id="{org.id}"></script>'
    membership = Membership.query.filter_by(user_id=current_user.id, org_id=org.id).first()
    role = membership.role if membership else 'member'
    return render_template('admin/dashboard.html', docs=docs, widget=widget, embed_code=embed_code, role=role)

@admin_bp.route('/upload', methods=['POST'])
@login_required
def upload():
    file = request.files.get('file')
    org = get_current_org()
    if not org:
        flash('No organization found')
        return redirect(url_for('auth.logout'))
    membership = Membership.query.filter_by(user_id=current_user.id, org_id=org.id).first()
    if not membership or membership.role != 'admin':
        flash('Not authorized')
        return redirect(url_for('admin.get_dashboard'))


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

    doc = Document(id=doc_id, dentist_id=org.id, filename=safe_filename,
            original_filename=file.filename, file_type=extension, processed=False)

    db.session.add(doc)
    db.session.commit()

    task = process_document_task.delay(that_path, extension, org.id, doc.id, os.environ['GROQ_API_KEY'])
    doc.job_id = task.id
    db.session.commit()


    flash('File uploaded successfully')
    return redirect(url_for('admin.get_dashboard'))
    
@admin_bp.route('/document/<doc_id>/delete', methods=['POST'])
@login_required
def delete(doc_id):
    org = get_current_org()
    if not org:
        flash('No organization found')
        return redirect(url_for('auth.logout'))
    membership = Membership.query.filter_by(user_id=current_user.id, org_id=org.id).first()
    if not membership or membership.role != 'admin':
        flash('Not authorized')
        return redirect(url_for('admin.get_dashboard'))
    doc = Document.query.filter_by(id=doc_id, dentist_id=org.id).first_or_404()

    path = os.path.join(current_app.config['UPLOAD_FOLDER'], doc.filename)
    if os.path.exists(path):
        os.remove(path)

    delete_document_chunks(org.id, doc_id)

    db.session.delete(doc)
    db.session.commit()

    flash('Success!! File Deleted')
    return redirect(url_for('admin.get_dashboard'))

@admin_bp.route('/widget', methods= ["GET", "POST"])
@login_required
def getWidget():
    org = get_current_org()
    if not org:
        flash('No organization found')
        return redirect(url_for('auth.logout'))
    widget = WidgetConfig.query.filter_by(dentist_id=org.id).first()

    if not widget:
        widget = WidgetConfig(
            dentist_id=org.id,
            api_key=secrets.token_urlsafe(32)
        )
        db.session.add(widget)
        db.session.commit()
    
    if request.method == "POST":
        widget.bot_name = request.form['bot_name']
        widget.primary_color = request.form['primary_color']
        widget.welcome_message = request.form['welcome_message']
        widget.top_k = max(1, min(20, int(request.form.get('top_k', 5))))
        widget.retrieval_threshold = max(0.1, min(0.6, float(request.form.get('retrieval_threshold', 0.3))))
        db.session.commit()
        flash('Widget saved')
        return redirect(url_for('admin.get_dashboard'))

    return render_template('admin/widget.html', widget=widget)
        
@admin_bp.route('/analytics')
@login_required
def analytics():
    org = get_current_org()
    if not org:
        flash('No organization found')
        return redirect(url_for('auth.logout'))
    logs = ChatLog.query.filter_by(dentist_id=org.id).all()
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
    org = get_current_org()
    if not org:
        return jsonify({'analysis': 'No organization found.'})
    logs = ChatLog.query.filter_by(dentist_id=org.id).all()
    if not logs:
        return jsonify({'analysis': 'No questions recorded yet.'})

    total = len(logs)

    widget = WidgetConfig.query.filter_by(dentist_id=org.id).first()
    if widget and widget.cached_analysis and widget.cached_analysis_count == total:
        return jsonify({'analysis': widget.cached_analysis, 'cached': True})

    counter = Counter(log.question.lower().strip() for log in logs)
    top_questions = counter.most_common(20)
    questions_text = '\n'.join(f'- "{q}" (asked {c} times)' for q, c in top_questions)

    prompt = f"""Here are the most common questions users ask this RAG assistant:

{questions_text}

Analyze these and tell me:
1. What information are users looking for most?
2. What content gaps exist — what documents should be uploaded?
3. What 3 actions should the admin take to improve the knowledge base?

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

@admin_bp.route('/widget/regenerate-key', methods=['POST'])
@login_required
def regenerate_key():
    org = get_current_org()
    if not org:
        flash('No organization found')
        return redirect(url_for('auth.logout'))

    widget = WidgetConfig.query.filter_by(dentist_id=org.id).first_or_404()
    widget.api_key = secrets.token_urlsafe(32)
    db.session.commit()
    flash('API key regenerated')
    return redirect(url_for('admin.getWidget'))

@admin_bp.route('/eval', methods=['GET', 'POST'])
@login_required
def eval_rag():
    org = get_current_org()
    if not org:
        flash('No organization found')
        return redirect(url_for('auth.logout'))

    if request.method == 'POST':
        data = request.get_json(silent=True)
        question = (data or {}).get('question', '').strip()


        if not question:
            return jsonify({'error':'No question provided'})
        
        #step 1 - retreive chunks from DB using cosine similarity.
        widget = WidgetConfig.query.filter_by(dentist_id=org.id).first()
        top_k = widget.top_k if widget else 5
        threshold = widget.retrieval_threshold if widget else 0.3
        chunks, doc_ids, top_scores = _retreive(question, org.id, top_k, threshold)

        precision = score_precision_at_k(top_scores)
        if chunks:
            chunks, doc_ids = _rerank(question, chunks, doc_ids, 3)

        if not chunks:
            return jsonify({'error': 'No chunks found'})
        
        #step2 - generate answer 
        joined = '\n\n'.join(chunks)
        system_prompt = f"""You are a helpful assistant. Use the following context to answer the question:
{joined}
If the answer is not in the context, say you don't know."""
        
        client = Groq(api_key=os.environ['GROQ_API_KEY'])
        response = client.chat.completions.create(
            model = 'llama-3.3-70b-versatile',
            messages=[
                {'role':'system', 'content':system_prompt},
                {'role': 'user', 'content': question}
            ],
            max_tokens=512,
            stream=False
        )
        answer =  response.choices[0].message.content

        # step 3 score faithfulness
        score, reason = score_faithfulness(answer, chunks, os.environ['GROQ_API_KEY'])
        relevancy_score, relevancy_reason = score_relevancy(question, answer, os.environ['GROQ_API_KEY'])


        log = EvalLog(
            dentist_id=org.id,
            question=question,
            answer=answer,
            chunks_used=json.dumps(chunks),
            faithfulness_score=score,
            faithfulness_reason=reason,
            relevancy_score = relevancy_score,
            relevancy_reason = relevancy_reason
        )

        db.session.add(log)
        db.session.commit()

        return jsonify({
            'answer': answer,
            'chunks': chunks,
            'score': score,
            'reason': reason,
            'relevancy_score': relevancy_score,
            'relevancy_reason': relevancy_reason,
            'precision': precision
        })

    logs = EvalLog.query.filter_by(dentist_id=org.id)\
        .order_by(EvalLog.created_at.desc()).limit(10).all()
    return render_template('admin/eval.html', logs=logs)

@admin_bp.route('/jobs/<job_id>')
@login_required
def job_status(job_id):
    result = AsyncResult(job_id)
    return jsonify({
        'state': result.state,#PENDING, PROGRESS, SUCCESS, FAILURE
        'meta': result.result if result.state == "SUCCESS" else result.info
    })

def get_current_org():
    membership = Membership.query.filter_by(user_id=current_user.id).first()
    if not membership:
        return None
    return Organization.query.get(membership.org_id)


@admin_bp.route('/invite', methods=['Post'])
@login_required
def invite():

    membership = Membership.query.filter_by(user_id=current_user.id, org_id=org.id).first()
    if not membership or membership.role != 'admin':
        return jsonify({'error': 'Not authorized'}), 403

    org = get_current_org()
    email = request.form['email']

    exist = User.query.filter_by(email = email).first()
    if exist:
        return jsonify({'error': 'This email already has an account'}), 400
    
    token = secrets.token_urlsafe(32)   # 32 bytes of randomness → ~43 char string
    expires = datetime.now() + timedelta(hours=24)

    invite = Invite(email = email, org_id=org.id, token=token, expires_at = expires)
    db.session.add(invite)
    db.session.commit()
    
    invite_link = url_for('auth.join', token=token, _external=True)
    return jsonify({'link': invite_link})
