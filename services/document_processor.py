from sentence_transformers import SentenceTransformer
from groq import Groq
from app import create_app
from extensions import db
from models import ParentChunk
from models import Embedding
from extensions import celery
from models import Document
import uuid
import time
import pdfplumber
import json

_model = None

def _get_model():
    global _model
    if _model is None:
        _model = SentenceTransformer('all-MiniLM-L6-v2')
    return _model

def _extract(filepath: str, file_type: str) -> str:
    if file_type == 'pdf':
        with pdfplumber.open(filepath) as pdf:
            return '\n'.join(page.extract_text() or '' for page in pdf.pages)

    if file_type in ('docx', 'doc'):
        from docx import Document
        return '\n'.join(p.text for p in Document(filepath).paragraphs)

    if file_type == 'txt':
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            return f.read()

    if file_type == 'pptx':
        from pptx import Presentation
        texts = []
        for slide in Presentation(filepath).slides:
            for shape in slide.shapes:
                if hasattr(shape, 'text'):
                    texts.append(shape.text)
        return '\n'.join(texts)

    if file_type == 'csv':
        import csv
        rows = []
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            for row in csv.reader(f):
                rows.append(', '.join(row))
        return '\n'.join(rows)

    return ''

def delete_document_chunks(dentist_id: str, document_id: str):
    from models import ParentChunk
    Embedding.query.filter_by(dentist_id=dentist_id, document_id=document_id).delete()
    ParentChunk.query.filter_by(dentist_id=dentist_id, document_id=document_id).delete()
    db.session.commit()

def _propositionize(text, groq_api_key):
    client = Groq(api_key=groq_api_key)
    results  = [] #list of (propositions, parent_segmets)

    # process in segments of 2000 chars so we don't exceed context limits
    segments = [text[i:i+2000] for i in range(0, len(text), 2000)]

    for segment in segments:
        time.sleep(6)  # stay under Groq's 12k TPM free tier limit
        response = client.chat.completions.create(
            model='llama-3.3-70b-versatile',
            messages=[{'role': 'user', 'content': f'Split into atomic facts. Return ONLY a JSON array of strings.\n\nText: {segment}'}],
            max_tokens=2048,
            stream=False
        )

        content = response.choices[0].message.content
        try:
            facts = json.loads(content)
            for fact in facts:
                results.append((fact, segment))
        except (json.JSONDecodeError, ValueError):
            pass  # skip bad segment

    return results

def process_document(filepath, file_type, dentist_id, document_id, groq_api_key):
    text = _extract(filepath, file_type).strip()
    if not text:
        return 0

    results = _propositionize(text, groq_api_key)
    if not results:
        return 0

    embeddings = _get_model().encode([r[0] for r in results]).tolist()
    parent_cache = {}

    for (proposition, segment), emb in zip(results, embeddings):
        if segment not in parent_cache:
            parent = ParentChunk(
                id=str(uuid.uuid4()),
                dentist_id=dentist_id,
                document_id=document_id,
                text=segment
            )
            db.session.add(parent)
            db.session.flush()  # get parent.id without full commit
            parent_cache[segment] = parent.id

        row = Embedding(
            id=str(uuid.uuid4()),
            dentist_id=dentist_id,
            document_id=document_id,
            chunk_text=proposition,
            embedding_json=json.dumps(emb),
            parent_id=parent_cache[segment]
        )
        db.session.add(row)

    db.session.commit()
    return len(results)

#celery task
@celery.task(bind=True)
def process_document_task(self, filepath, file_type, dentist_id, document_id, groq_api_key):
    app = create_app()
    with app.app_context():
        try:
            self.update_state(state='PROGRESS', meta={'status': 'processing'})
            count = process_document(filepath, file_type, dentist_id, document_id, groq_api_key)
            doc = Document.query.get(document_id)
            if doc:
                doc.processed = True
                doc.chunk_count = count
                db.session.commit()
            
            return {'status':'done', 'chunks':count}
        except Exception as e:
            self.update_state(state='FAILURE', meta={'status': 'failed', 'error': str(e)})
            raise