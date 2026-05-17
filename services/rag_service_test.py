from services.document_processor import get_collection, _get_model
from groq import Groq
from sentence_transformers import CrossEncoder


#_retreive() → returns top 10 chunks → reranker scores each → top 3 sent to Llama

_reranker = None


def _retreive(query, dentist_id, chroma_path, top_k=10):
    model = _get_model()
    embedding = model.encode([query]).tolist()[0]#convert text into a list of numbers

    collection = get_collection(dentist_id, chroma_path)

    if collection.count() == 0:
        return [], []

    n = min(top_k, collection.count())
    results = collection.query(
        query_embeddings=[embedding],
        n_results=n,
        include=['documents', 'distances', 'metadatas']
    )

    chunks = results['documents'][0]
    distances = results['distances'][0]
    metadatas = results['metadatas'][0]

    filtered_chunks, filtered_doc_ids = [], []
    for chunk, dist, meta in zip(chunks, distances, metadatas):
        if dist < 2.0:
            filtered_chunks.append(chunk)
            filtered_doc_ids.append(meta.get('document_id', ''))

    return filtered_chunks, filtered_doc_ids


def _get_reranker():
    global _reranker
    if _reranker is None:
        _reranker = CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')

    return _reranker

def _rerank(query, chunks, doc_ids, top_n=3):
    reranker = _get_reranker()
    pairs = [(query, chunk) for chunk in chunks]
    scores = reranker.predict(pairs)
    ranked = sorted(zip(scores, chunks, doc_ids), key = lambda x:x[0], reverse=True)
    top = ranked[:top_n]
    return [c for _, c, _ in top], [d for _, _, d in top]

    

def stream_chat_llama(query, dentist_id, conversation_history, widget_config, chroma_path, groq_api_key, doc_name_map=None):
    top_k = widget_config.get('top_k', 5)
    chunks, doc_ids = _retreive(query, dentist_id, chroma_path, top_k)
    
    if chunks:
        chunks, doc_ids = _rerank(query, chunks, doc_ids, 3)


    joined_chunks = '\n\n'.join(chunks)
    bot_name = widget_config.get('bot_name', 'Dental Assistant')

    system_prompt = f"""You are {bot_name}, a helpful assistant for a dental clinic.
Use this clinic information to answer patient questions:
{joined_chunks if chunks else 'No clinic information available.'}
If the answer is not in the context, give general dental guidance.
Always respond in the same language the patient uses."""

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
