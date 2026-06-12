from groq import Groq
import json


def score_faithfulness(answer, chunks, groq_api_key):
    context = '\n\n'.join(chunks) #chunks is list of strings, we combine them
    prompt = f"""You are an evaluator assessing faithfulness of an answer.
        Faithfullness means: every claim in the answer can be found in the context
        if th eanswer adds facts not in th econtext, that is hallucination.

        context:
        {context}
        Answer:
        {answer}
        Return ONLY valid JSON: {{"score": 0.85, "reason": "one sentence"}}
        Score: 0.0 = fully hallucinated, 1.0 = fully faithful.
    """


    client = Groq(api_key=groq_api_key)
    response = client.chat.completions.create(
        model='llama-3.3-70b-versatile',
        messages=[{'role':'user', 'content':prompt}],
        max_tokens=200,# maximum length of the model's response.
        stream=False#whether the response is returned all at once or token-by-token as it's generated.
    )

    content = response.choices[0].message.content.strip()

    #LLMs often respond with ````Json...
    if '```' in content:
        parts = content.split('```')
        content =  parts[1]
        if content.startswith('json'):
            content = content[4:]
        content = content.strip()#removes leading and trailing whitespace from a string.
    try:
        result = json.loads(content)
        return float(result.get('score', 0.0)), result.get('reason', '')
    except (json.JSONDecodeError, ValueError):
        return 0.0, 'Could not parse score'
        

def score_relevancy(question, answer, groq_api_key):
    prompt = f"""You are an evaluator assessing answer relevancy.

Relevancy means: the answer directly addresses what the question is asking.
A high score means the patient got a useful response to their specific question.
A low score means the answer is off-topic or ignores the question.

Question: {question}
Answer: {answer}

Return ONLY valid JSON: {{"score": 0.85, "reason": "one sentence"}}
Score must be between 0.0 and 1.0"""
    
    client = Groq(api_key=groq_api_key)
    response = client.chat.completions.create(
        model='llama-3.3-70b-versatile',
        messages=[{'role': 'user', 'content': prompt}],
        max_tokens=200,
        stream=False
    )

    content = response.choices[0].message.content.strip()
    if '```' in content:
        parts = content.split('```')
        content = parts[1]
        if content.startswith('json'):
            content = content[4:]
        content = content.strip()

    try:
        result = json.loads(content)
        return float(result.get('score', 0.0)), result.get('reason', '')
    except (json.JSONDecodeError, ValueError):
        return 0.0, 'Could not parse score'


def score_precision_at_k(top_scores, threshhold = 0.3):
    if not top_scores:
        return 0.0
    relevant = [s for s in top_scores if s > threshhold]
    return round(len(relevant)/len(top_scores), 3)


