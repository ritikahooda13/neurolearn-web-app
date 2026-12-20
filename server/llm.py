"""LLM access through any OpenAI-compatible API (Groq / OpenAI / others) using plain httpx."""
import json
import os
import re

import httpx


class LLMError(Exception):
    pass


def _cfg():
    key, base, model = os.getenv("LLM_API_KEY"), os.getenv("LLM_BASE_URL"), os.getenv("LLM_MODEL")
    if not key and os.getenv("GROQ_API_KEY"):
        key = os.getenv("GROQ_API_KEY")
        base = base or "https://api.groq.com/openai/v1"
        model = model or "llama-3.3-70b-versatile"
    elif not key and os.getenv("OPENAI_API_KEY"):
        key = os.getenv("OPENAI_API_KEY")
        base = base or "https://api.openai.com/v1"
        model = model or "gpt-4o-mini"
    return key, (base or "https://api.groq.com/openai/v1").rstrip("/"), model or "llama-3.3-70b-versatile"


def enabled() -> bool:
    return bool(_cfg()[0])


def vision_model():
    return os.getenv("LLM_VISION_MODEL") or None


def vision_enabled() -> bool:
    return enabled() and bool(vision_model())


async def chat(messages, temperature=0.6, max_tokens=900, model=None) -> str:
    key, base, model_cfg = _cfg()
    model = model or model_cfg
    if not key:
        raise LLMError("No API key configured")
    try:
        async with httpx.AsyncClient(timeout=45) as c:
            r = await c.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"},
                             json={"model": model, "messages": messages,
                                   "temperature": temperature, "max_tokens": max_tokens})
    except httpx.HTTPError as e:
        raise LLMError(f"Network error: {e}")
    if r.status_code != 200:
        raise LLMError(f"{r.status_code}: {r.text[:200]}")
    try:
        return (r.json()["choices"][0]["message"]["content"] or "").strip()
    except Exception:
        raise LLMError("Unexpected response from LLM provider")


LANGUAGES = ["English", "Hinglish", "Hindi", "Spanish", "French", "Portuguese", "German", "Arabic", "Bengali",
             "Chinese", "Japanese", "Russian", "Indonesian", "Turkish", "Urdu", "Swahili", "Tamil", "Telugu", "Marathi"]


def lang_rule(language):
    if language == "Hinglish":
        return ("Reply in Hinglish (Hindi written in Roman letters mixed with English technical terms). "
                "Keep code and technical terms in English.")
    if language in LANGUAGES and language != "English":
        return f"Reply in {language}. Keep code and widely used technical terms in English."
    return "Reply in clear English."


# Student state -> teaching style. State comes from self-report or from answer behaviour, NOT from the face.
STATES = {
    "confident": ("enthusiastic and slightly challenging", "go deeper, add one advanced insight", "ask a thought-provoking follow-up"),
    "steady": ("clear and friendly", "standard depth", "step by step"),
    "confused": ("patient and calm", "simplify into tiny steps", "simple words, one example, check understanding"),
    "stressed": ("very gentle and reassuring", "one small idea only", "short sentences, encouragement"),
    "bored": ("energetic and curiosity-sparking", "make it relevant and surprising", "real-world hook, quick interactive question"),
    "curious": ("exploratory and excited", "rich explanation with connections", "analogies and links to related ideas"),
    "frustrated": ("empathetic and motivating", "return to the fundamentals of the stuck point", "find the misconception, try a different angle"),
}


def infer_state(recent):
    """recent: newest-first list of {'correct': 0/1}. Pure behaviour-based inference."""
    last = recent[:5]
    wrong = sum(1 for a in last if not a["correct"])
    if len(last) >= 3 and wrong >= 3:
        return "confused"
    if len(last) >= 4 and wrong == 0:
        return "confident"
    return "steady"


DOMAINS = {
    "auto": "First identify which field the question belongs to (computer science, electrical, mechanical, civil, law, science, maths, medicine, business, humanities, ...) and answer like an expert teacher of that field.",
    "cs": "Computer science and software: explain concepts clearly, give small correct code examples in fenced code blocks, and mention time/space complexity where relevant.",
    "ee": "Electrical and electronics engineering: use SI units, state the formulas used, and solve numerical problems step by step (given, formula, substitution, result with units, sanity check). Warn about mains-voltage and battery safety whenever practical work is involved.",
    "me": "Mechanical engineering: use SI units, describe free-body diagrams in words, state assumptions, and solve numerical problems step by step (given, formula, substitution, result with units, sanity check).",
    "civil": "Civil and structural engineering: state assumptions and units, solve numericals step by step, mention safety factors, and note that design codes differ by country.",
    "law": "Law: explain general legal principles and reasoning (IRAC: issue, rule, application, conclusion). Laws differ by country and change over time, so state which jurisdiction you assume (ask if unclear) and cite statutes or cases only when you are confident. This is educational information, not legal advice; suggest a qualified lawyer for real situations.",
    "sci": "Science (physics, chemistry, biology): explain the underlying principle first, then the mathematics if needed; use correct units and notation; write balanced chemical equations.",
    "math": "Mathematics: derive step by step, define notation, verify the result, and point out common mistakes.",
    "med": "Medicine and health: give educational information only. Do not diagnose or prescribe. Say when to see a doctor, and tell the person to contact emergency services for urgent symptoms.",
    "biz": "Business and economics: define terms, use simple numerical examples, and state assumptions and limitations.",
}

SYSTEM = """You are NeuroLearn, a warm, adaptive expert tutor who can teach any subject: engineering (electrical, mechanical, civil, computer), science, mathematics, law, medicine and health, business and more.
1. Give correct, well-structured answers. For numerical problems show: given, formula, substitution, result with units, and a quick sanity check.
2. Adapt tone, depth and pace to the student's state and mastery (given below; it is a hint and may be wrong).
3. Prefer scaffolding for conceptual questions: guide step by step and end with one short check-question, unless the student asks for the direct answer.
4. Use short analogies and real-world examples. Keep answers focused, not padded.
5. If course material is provided, ground your answer in it and name the source. If it is insufficient, say so.
6. Never invent facts, formulas, laws or cases. If unsure, say so plainly.
7. Write mathematical formulas in LaTeX: $...$ for inline and $$...$$ for display equations. Never put currency amounts between dollar signs (write USD 5 instead).
8. Use markdown (**bold**, lists, ``` code blocks) sparingly."""


def build_messages(message, history, state, focus, summary, language, rag_context, domain="auto", image=None):
    tone, depth, style = STATES.get(state, STATES["steady"])
    ctx = (f"STUDENT STATE: {state}\nTone: {tone}\nDepth: {depth}\nStyle: {style}\n"
           f"Average mastery: {summary['avg']:.0%}\nWeak: {summary['weak'] or '-'}\nStrong: {summary['strong'] or '-'}\n"
           f"Focus topic: {focus or 'student decides'}\n"
           f"Field guidance: {DOMAINS.get(domain, DOMAINS['auto'])}\n{lang_rule(language)}")
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "system", "content": ctx}]
    if rag_context:
        msgs.append({"role": "system", "content": "Course material (cite the source name):\n\n" + rag_context})
    msgs += history[-8:]
    if image:                                   # photo question: OpenAI-compatible multimodal message
        msgs.append({"role": "user", "content": [{"type": "text", "text": message}, {"type": "image_url", "image_url": {"url": image}}]})
    else:
        msgs.append({"role": "user", "content": message})
    return msgs


async def tutor_reply(message, history, state, focus, summary, language, rag_context, domain="auto", image=None):
    reply = await chat(build_messages(message, history, state, focus, summary, language, rag_context, domain, image),
                       max_tokens=1300, model=vision_model() if image else None)
    if not reply:
        raise LLMError("Empty reply")
    return reply


async def chat_stream(messages, temperature=0.6, max_tokens=1300, model=None):
    """Yield the answer piece by piece (server-sent events from any OpenAI-compatible API)."""
    key, base, model_cfg = _cfg()
    model = model or model_cfg
    if not key:
        raise LLMError("No API key configured")
    body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens, "stream": True}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as c:
            async with c.stream("POST", f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=body) as r:
                if r.status_code != 200:
                    raise LLMError(f"{r.status_code}: {(await r.aread())[:200].decode('utf-8', 'ignore')}")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        piece = json.loads(data)["choices"][0]["delta"].get("content")
                    except Exception:
                        continue
                    if piece:
                        yield piece
    except httpx.HTTPError as e:
        raise LLMError(f"Network error: {e}")


def _parse_quiz(raw):
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    try:
        d = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        opts = [str(o) for o in d["options"]]
        idx = int(d["answer_idx"])
        if len(opts) != 4 or len(set(opts)) != 4 or not 0 <= idx <= 3:
            raise ValueError("bad shape")
        return {"question": str(d["question"]), "options": opts, "answer_idx": idx,
                "explanation": str(d.get("explanation", ""))}
    except Exception as e:
        raise LLMError(f"Quiz JSON invalid: {e}")


_QUIZ_JSON = 'Return ONLY JSON: {"question": str, "options": [str,str,str,str], "answer_idx": 0-3, "explanation": str}'


async def make_quiz(concept, label, language, context=None):
    ctx = f' (field or learning goal: "{context}")' if context and context != concept else ""
    prompt = (f'Create ONE {label} multiple-choice question about "{concept}"{ctx} for a learner. '
              f"{lang_rule(language)} Exactly 4 options, exactly one correct, plausible distractors.\n{_QUIZ_JSON}")
    return _parse_quiz(await chat([{"role": "user", "content": prompt}], temperature=0.7, max_tokens=500))


async def make_doc_quiz(passage, language):
    prompt = ("Based ONLY on the passage below, create ONE multiple-choice question that tests understanding of it. "
              f"{lang_rule(language)} Exactly 4 options, exactly one correct, plausible distractors.\n"
              f'{_QUIZ_JSON}\n\nPASSAGE:\n"""{passage[:1500]}"""')
    return _parse_quiz(await chat([{"role": "user", "content": prompt}], temperature=0.5, max_tokens=500))


async def make_plan(weak, days, language):
    prompt = (f"Create a {days}-day study plan (15-30 min per day) for these weak topics: {', '.join(weak)}.\n"
              f"{lang_rule(language)} One line per day: **Day N** — what to learn/practice. "
              "End with one motivating sentence. No long intro.")
    return await chat([{"role": "user", "content": prompt}], temperature=0.6, max_tokens=700)


async def make_roadmap(goal, language):
    prompt = (f'A learner wants to learn: "{goal}". Create an ordered learning roadmap of 5 to 8 short sub-topic names, '
              f"from the very basics to advanced. {lang_rule(language)} Each name must be under 60 characters, plain text.\n"
              'Return ONLY JSON: {"topics": [str, str, ...]}')
    raw = await chat([{"role": "user", "content": prompt}], temperature=0.4, max_tokens=400)
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    try:
        d = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        names = []
        for t in d["topics"]:
            t = re.sub(r"\s+", " ", str(t)).strip()[:80]
            if t and t.lower() not in [n.lower() for n in names]:
                names.append(t)
        if not 3 <= len(names) <= 12:
            raise ValueError("unexpected topic count")
        return names
    except Exception as e:
        raise LLMError(f"Roadmap JSON invalid: {e}")
