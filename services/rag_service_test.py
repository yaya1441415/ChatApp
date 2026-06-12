from services.document_processor import  _get_model
from groq import Groq
from rank_bm25 import BM25Okapi
import numpy as np
from models import Embedding
from sentence_transformers import CrossEncoder, SentenceTransformer
import json


#_retreive() → returns top 10 chunks → reranker scores each → top 3 sent to Llama

_reranker = None
_model = None

def _get_model():
    global _model
    if _model is None:
        _model = SentenceTransformer('all-MiniLM-L6-v2')
    return _model

def _get_reranker():
    global _reranker
    if _reranker is None:
        _reranker = CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')# scores how relevant the document is.
    return _reranker

#cosine similarity measures the angle netween two vectors. 
#Score of 1 = identical meaning, 0 = unrelated. your 0.3 threshhold 
#filters out noise.
def _retreive(query, dentist_id, top_k=10, threshhold = 0.3):
    rows = Embedding.query.filter_by(dentist_id=dentist_id).all()
    if not rows:
        return [], [], []

    # dense retreival - semantic meaning.
    query_emb = _get_model().encode([query])[0]
    embs = np.array([json.loads(r.embedding_json) for r in rows])
    # cosine similarity
    query_norm = query_emb / np.linalg.norm(query_emb)
    embs_norm = embs / np.linalg.norm(embs, axis=1, keepdims=True)
    dense_scores = embs_norm @ query_norm

    # BM25 retrieval — exact keyword matching
    tokenized_corpus = [r.chunk_text.lower().split() for r in rows]
    bm25 = BM25Okapi(tokenized_corpus)
    bm25_scores = np.array(bm25.get_scores(query.lower().split()))
    
    #normalize the scale to 0-1 so it s on th esame scale as cosine
    if bm25_scores.max() > 0:
        bm25_scores = bm25_scores / bm25_scores.max()

    #combine - equal weight
    dense_scores_clipped = np.clip(dense_scores, 0, 1) #less than 0, put it to 
    hybrid_scores = 0.5 * dense_scores_clipped+0.5*bm25_scores

    
    top_indices = np.argsort(hybrid_scores)[::-1][:top_k]
    chunks, doc_ids, top_scores = [], [], []
    seen_parents = set()


    for i in top_indices:
        top_scores.append(float(hybrid_scores[i]))
        if dense_scores[i] > threshhold:
            row = rows[i]
            if row.parent_id and row.parent_id not in seen_parents:
                from models import ParentChunk
                parent = ParentChunk.query.get(row.parent_id)
                if parent:
                    chunks.append(parent.text)
                    doc_ids.append(row.document_id)
                    seen_parents.add(row.parent_id)
            elif not row.parent_id:
                chunks.append(row.chunk_text)
                doc_ids.append(row.document_id)

    return chunks, doc_ids, top_scores

def _rerank(query, chunks, doc_ids, top_n=3):
    reranker = _get_reranker()
    pairs = [(query, chunk) for chunk in chunks]
    scores = reranker.predict(pairs)
    ranked = sorted(zip(scores, chunks, doc_ids), key = lambda x:x[0], reverse=True)
    top = ranked[:top_n]
    return [c for _, c, _ in top], [d for _, _, d in top]

def stream_chat_llama(query, dentist_id, conversation_history, widget_config, groq_api_key, doc_name_map=None):
    top_k = widget_config.get('top_k', 5)
    threshold = widget_config.get('retrieval_threshold', 0.3)
    yield ('status', 'Retrieving...')
    chunks, doc_ids, _ = _retreive(query, dentist_id, top_k, threshold)
    
    if chunks:
        yield ('status', 'Reranking...')
        chunks, doc_ids = _rerank(query, chunks, doc_ids, 3)

    yield ('status', 'Generating...')

    joined_chunks = '\n\n'.join(chunks)
    bot_name = widget_config.get('bot_name', 'Dental Assistant')

    system_prompt = f"""You are {bot_name}, a helpful assistant. Use the following retrieved context to answer the question:
{joined_chunks if chunks else 'No context available.'}
If the answer is not in the context, say you don't know — do not make up information.
Always respond in the same language the user uses."""

    messages = [{'role': 'system', 'content': system_prompt}]
    messages += conversation_history[-10:]
    messages.append({'role': 'user', 'content': query})

    client = Groq(api_key=groq_api_key)

    stream = client.chat.completions.create(
        model='llama-3.3-70b-versatile',
        messages=messages,
        max_tokens=1024,
        stream=True
    )

    for chunk in stream:
        text = chunk.choices[0].delta.content
        if text:
            yield ('text', text)

    # source attribution
    if doc_name_map and doc_ids:
        seen = set()
        source_names = []
        for doc_id in doc_ids:
            if doc_id and doc_id not in seen:
                seen.add(doc_id)
                name = doc_name_map.get(doc_id)
                if name:
                    source_names.append(name)
        if source_names:
            yield ('sources', source_names)


