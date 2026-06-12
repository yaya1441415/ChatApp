import json
import os
from flask import Blueprint, request, jsonify, Response, stream_with_context
from flask import current_app
from services.rag_service_test import stream_chat_llama  # active model: Llama 3.3 70B via Groq
# from services.rag_service import stream_chat           # swap in to use Claude instead
from models import Organization, WidgetConfig, Document, ChatLog
from extensions import limiter
from extensions import db
import uuid


chat_bp = Blueprint('api', __name__, url_prefix='/api')

@chat_bp.route('/widget-config/<dentist_id>', methods = ['GET'])
def widget_info(dentist_id):
    org = Organization.query.get(dentist_id)
    if not org:
        return jsonify({'error': 'not found'}), 404
    
    widget = WidgetConfig.query.filter_by(dentist_id=dentist_id).first()
    if not widget:
        return jsonify({
            'bot_name': 'Dental Assistant',
            'primary_color': '#2563eb',
            'welcome_message': 'Hello! How can I help you today?',
            'top_k': 5,
            'api_key': ''
        })

    return jsonify({
        "bot_name": widget.bot_name,
        "primary_color": widget.primary_color,
        "welcome_message": widget.welcome_message,
        "top_k": widget.top_k,
        "api_key": widget.api_key or ''
    })


@limiter.limit("20 per minute")
@chat_bp.route('/chat/<dentist_id>', methods=['POST', 'OPTIONS'])
def chat(dentist_id):
    # handle browser preflight check
    if request.method == 'OPTIONS':
        return Response(headers={
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Headers': 'Content-Type',
            'Access-Control-Allow-Methods': 'POST, OPTIONS'
        })

    org = Organization.query.get(dentist_id)
    if not org:
        return jsonify({'error': 'not found'}), 404

    # parse the request body
    data = request.get_json(silent=True) or {}
    message = (data.get('message') or '').strip()
    history = data.get('history') or []

    if not message:
        return jsonify({'error': 'message required'}), 400
    
    if len(message) > 500:
        return jsonify({'error': 'message too long'}), 400

    # validate api key
    widget = WidgetConfig.query.filter_by(dentist_id=dentist_id).first()
    api_key_header = request.headers.get('X-API-Key')
    if widget and widget.api_key and widget.api_key != api_key_header:
        return jsonify({'error': 'invalid api key'}), 401

    bot_name = widget.bot_name if widget else 'RAG Assistant'
    top_k = widget.top_k if widget else 5
    retrieval_threshold = widget.retrieval_threshold if widget else 0.3

    # build {doc_id: original_filename} for source attribution
    docs = Document.query.filter_by(dentist_id=dentist_id).all()
    doc_name_map = {doc.id: doc.original_filename for doc in docs}

    log = ChatLog(id=str(uuid.uuid4()), dentist_id=dentist_id, question=message)
    db.session.add(log)
    db.session.commit()

    # generator that streams the response
    def generate():
        for event_type, payload in stream_chat_llama(
            query=message,
            dentist_id=dentist_id,
            conversation_history=history,
            widget_config={'bot_name': bot_name, 'top_k': top_k, 'retrieval_threshold': retrieval_threshold},
            groq_api_key=os.environ['GROQ_API_KEY'],
            doc_name_map=doc_name_map
        ):
            if event_type == 'text':
                yield f'data: {payload}\n\n'
            elif event_type == 'status':
                yield f'event: status\ndata: {payload}\n\n'
            elif event_type == 'sources':
                yield f'event: sources\ndata: {json.dumps({"sources": payload})}\n\n'
        yield 'data: [DONE]\n\n'


    # stream back with CORS headers
    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Access-Control-Allow-Origin': '*',
            'Cache-Control': 'no-cache',
        }
    )



