from services.document_processor import get_collection, _get_model
import anthropic


def _retreive(query, dentist_id, chroma_path, top_k=5):
    model = _get_model()
    embedding = model.encode([query]).tolist()[0]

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


def stream_chat(query, dentist_id, conversation_history, widget_config, chroma_path, api_key, doc_name_map=None):
    top_k = widget_config.get('top_k', 5)
    chunks, doc_ids = _retreive(query, dentist_id, chroma_path, top_k)

    joined_chunks = '\n\n'.join(chunks)
    messages = conversation_history[-10:] + [{'role': 'user', 'content': query}]
    bot_name = widget_config.get('bot_name', 'Dental Assistant')

    system_prompt = f"""You are {bot_name}, a helpful assistant for a dental clinic.
Use this clinic information to answer patient questions:
{joined_chunks if chunks else 'No clinic information available.'}
If the answer is not in the context, give general dental guidance.
Always respond in the same language the patient uses."""

    client = anthropic.Anthropic(api_key=api_key)

    with client.messages.stream(
        model='claude-haiku-4-5-20251001',
        max_tokens=1024,
        system=system_prompt,
        messages=messages
    ) as stream:
        for text in stream.text_stream:
            yield ('text', text)

    # deduplicate and resolve doc IDs to filenames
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


def score_precision_at_k(all_scores, threshhold=0.3):
    """
        Of the top-k chunks retrieved, what fraction passed the relevance threshold?
        Returns a float 0.0-1.0
    """
    if not all_scores:
        return 0.0
    relevant = [s for s in all_scores if s > threshhold]
    return round(len(relevant)/len(all_scores), 3)


