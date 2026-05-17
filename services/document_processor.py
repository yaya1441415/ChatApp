import chromadb
import time
from groq import Groq
import json

_model = None
_chroma_client = None

def _get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer('all-MiniLM-L6-v2')
    return _model

def _get_client(chroma_path):
    global _chroma_client
    if _chroma_client is None:
        _chroma_client = chromadb.PersistentClient(path=chroma_path)
    return _chroma_client

def get_collection(dentist_id: str, chroma_path: str):
    client = _get_client(chroma_path)
    # collection names must be alphanumeric, strip hyphens from UUID
    name = 'd' + dentist_id.replace('-', '')
    return client.get_or_create_collection(name=name)

def _chunk(text: str, size=1000, overlap=200):
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start:start + size])
        start += size - overlap
    return chunks

def _extract(filepath: str, file_type: str) -> str:
    if file_type == 'pdf':
        import pdfplumber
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

def process_document(filepath: str, file_type: str, dentist_id: str, document_id: str, chroma_path: str, groq_api_key) -> int:
    text = _extract(filepath, file_type).strip()
    if not text:
        return 0

    chunks = _propositionize(text, groq_api_key)
    embeddings = _get_model().encode(chunks).tolist()
    collection = get_collection(dentist_id, chroma_path)

    collection.add(
        ids=[f'{document_id}_{i}' for i in range(len(chunks))],
        documents=chunks,
        embeddings=embeddings,
        metadatas=[{'document_id': document_id, 'chunk_index': i} for i in range(len(chunks))],
    )

    return len(chunks)

def delete_document_chunks(dentist_id: str, document_id: str, chroma_path: str):
    collection = get_collection(dentist_id, chroma_path)
    results = collection.get(where={'document_id': document_id})
    if results['ids']:
        collection.delete(ids=results['ids'])

def _propositionize(text, groq_api_key):

    client = Groq(api_key=groq_api_key)
    propositions = []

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
            propositions.extend(facts)
        except (json.JSONDecodeError, ValueError):
            pass  # skip bad segment

    return propositions

