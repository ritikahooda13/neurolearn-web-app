"""NeuroLearn Web - FastAPI backend. Run: uvicorn server.main:app --reload"""
import hashlib
import json
import secrets
import math
import os
import random
import re
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()  # must run before the modules below read environment variables

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, PlainTextResponse, Response, StreamingResponse  # noqa: E402
from starlette.middleware.gzip import GZipMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from . import auth, bkt, db, llm, mailer, rag  # noqa: E402
from .curriculum import BANK, SUBJECTS, concepts_of  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LANGUAGES = tuple(llm.LANGUAGES)
AI_DAILY_LIMIT = int(os.getenv("AI_DAILY_LIMIT", "150"))
TRUST_PROXY = os.getenv("TRUST_PROXY") == "1"
APP_URL = os.getenv("APP_URL", "http://localhost:8000").rstrip("/")
CACHE_HIT = float(os.getenv("QUESTION_CACHE_HIT", "0.6"))
COMMON_PASSWORDS = {"password", "password1", "password123", "12345678", "123456789", "1234567890", "qwerty123", "qwertyuiop", "iloveyou",
                    "11111111", "00000000", "abc12345", "1q2w3e4r", "admin123", "welcome1", "letmein1", "passw0rd", "p@ssw0rd", "football1", "princess1"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@asynccontextmanager
async def lifespan(app):
    db.init()
    auth._secret()  # fail fast in production when NEURO_SECRET is missing
    yield


app = FastAPI(title="NeuroLearn", version="4.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; worker-src 'self' blob:")
    resp.headers["Permissions-Policy"] = "camera=(self), microphone=(self)"
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return resp


# ----------------------------------------------------------------- models
class RegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    name: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=8, max_length=128)
    language: str = "English"
    role: str = "student"
    accept: bool = False


class LoginIn(BaseModel):
    email: str
    password: str


class ProfileIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    language: Optional[str] = None
    show_on_leaderboard: Optional[bool] = None
    role: Optional[str] = None
    daily_goal: Optional[int] = Field(default=None, ge=1, le=200)


class QuizNextIn(BaseModel):
    subject: str = "cs"
    concept: Optional[str] = None


class QuizAnswerIn(BaseModel):
    quiz_id: str
    choice: int = Field(ge=0, le=3)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    mood: str = "auto"
    concept: Optional[str] = None
    use_docs: bool = True
    domain: str = "auto"
    image: Optional[str] = None


class ForgotIn(BaseModel):
    email: str = Field(min_length=3, max_length=120)


class ResetIn(BaseModel):
    token: str
    password: str = Field(min_length=8, max_length=128)


class TopicIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)


class RoadmapIn(BaseModel):
    goal: str = Field(min_length=3, max_length=120)


class VerifyIn(BaseModel):
    token: str


class ReportIn(BaseModel):
    qkey: str = Field(min_length=4, max_length=24)


class ClassIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)


class JoinIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class ExamStartIn(BaseModel):
    subject: str = "cs"
    n: int = Field(default=10, ge=3, le=30)
    minutes: int = Field(default=15, ge=3, le=90)


class ExamSubmitIn(BaseModel):
    answers: list


class AffectIn(BaseModel):
    state: str


class PlanIn(BaseModel):
    subject: str = "cs"
    days: int = Field(default=7, ge=1, le=14)


# ----------------------------------------------------------------- helpers
_hits = defaultdict(deque)


_daily = {}
_auth_hits = defaultdict(deque)


def llm_allowed(uid: int, limit: int = 20, window: int = 60) -> bool:
    """Per-minute burst limit + per-day quota (protects the operator's API bill)."""
    now = time.time()
    d = _hits[uid]
    while d and now - d[0] > window:
        d.popleft()
    day = bkt.today()
    cnt_day, cnt = _daily.get(uid, (day, 0))
    if cnt_day != day:
        cnt = 0
    if len(d) >= limit or cnt >= AI_DAILY_LIMIT:
        return False
    d.append(now)
    _daily[uid] = (day, cnt + 1)
    return True


def client_ip(request: Request) -> str:
    if TRUST_PROXY and request.headers.get("x-forwarded-for"):
        return request.headers["x-forwarded-for"].split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def auth_guard(request: Request, action: str, limit: int = 10, window: int = 300):
    """Brute-force protection: limited tries per 5 minutes per IP, counted separately for each action."""
    now = time.time()
    d = _auth_hits[(client_ip(request), action)]
    while d and now - d[0] > window:
        d.popleft()
    if len(d) >= limit:
        raise HTTPException(429, "Too many attempts. Please wait a few minutes and try again.")
    d.append(now)


def verify_gate() -> bool:
    """AI is limited to verified emails only when the server can actually send verification emails."""
    return mailer.configured() and os.getenv("REQUIRE_VERIFIED", "1") == "1"


def ai_ok(u) -> bool:
    return llm.enabled() and (bool(u["email_verified"]) or not verify_gate())


def check_password(pw: str, email: str):
    if pw.lower() in COMMON_PASSWORDS or len(set(pw)) < 4 or pw.lower() == email.split("@")[0]:
        raise HTTPException(400, "This password is too common or too simple. Please choose a stronger one.")


async def send_verification(u):
    link = f"{APP_URL}/#verify={auth.make_verify_token(u)}"
    if mailer.configured():
        try:
            await mailer.send(u["email"], "Verify your NeuroLearn email",
                              f"Hi {u['name']},\n\nPlease confirm your email address (link valid for 3 days):\n{link}\n")
        except Exception as e:
            print(f"[mail] verification email failed: {e}")
    else:
        print(f"[dev] verification link for {u['email']}: {link}")


def cached_question(uid: int, concept: str, lang: str, label: str):
    recent = {r["qkey"] for r in db.rows("SELECT qkey FROM attempts WHERE user_id=? ORDER BY id DESC LIMIT 40", (uid,))}
    cands = [r for r in db.rows("SELECT id, qkey, payload FROM qcache WHERE concept=? AND lang=? AND label=? AND reports<2 "
                                "ORDER BY uses ASC LIMIT 25", (concept, lang, label)) if r["qkey"] not in recent]
    if not cands:
        return None
    r = random.choice(cands[:8])
    db.run("UPDATE qcache SET uses=uses+1 WHERE id=?", (r["id"],))
    return shuffled(json.loads(r["payload"]))


def store_question(subject: str, concept: str, lang: str, label: str, q: dict):
    k = qkey(q["question"])
    if not db.one("SELECT id FROM qcache WHERE qkey=? AND lang=?", (k, lang)):
        payload = {x: q[x] for x in ("question", "options", "answer_idx", "explanation")}
        db.run("INSERT INTO qcache(subject,concept,lang,label,qkey,payload,uses,reports,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
               (subject, concept, lang, label, k, json.dumps(payload), 0, 0, bkt.now_iso()))


IMG_RE = re.compile(r"^data:image/(png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+$")


def check_image(img):
    if not img:
        return
    if not llm.vision_enabled():
        raise HTTPException(400, "Photo questions are not enabled on this server.")
    if len(img) > 5_600_000 or not IMG_RE.match(img):
        raise HTTPException(400, "Invalid or too large image (max 4 MB).")


def level_info(xp: int):
    lvl = int(math.sqrt(xp / 50)) + 1
    return lvl, (lvl - 1) ** 2 * 50, lvl ** 2 * 50


def public_user(u):
    lvl, lo, hi = level_info(u["xp"])
    return {"id": u["id"], "email": u["email"], "name": u["name"], "language": u["language"],
            "xp": u["xp"], "level": lvl, "level_floor": lo, "level_next": hi, "streak": u["streak"],
            "show_on_leaderboard": bool(u["show_on_leaderboard"]), "email_verified": bool(u["email_verified"]),
            "role": u.get("role") or "student", "daily_goal": u.get("daily_goal") or 10}


def award(u, xp_gain: int):
    t = bkt.today()
    if u["last_active"] == t:
        streak = u["streak"]
    elif u["last_active"] == bkt.yesterday():
        streak = u["streak"] + 1
    else:
        streak = 1
    xp = u["xp"] + xp_gain
    db.run("UPDATE users SET xp=?, streak=?, last_active=? WHERE id=?", (xp, streak, t, u["id"]))
    return xp, streak


def mastery_map(uid: int):
    return {r["concept"]: r for r in db.rows("SELECT * FROM mastery WHERE user_id=?", (uid,))}


def eff_of(row):
    return bkt.effective(row["p"], row["last_practiced"]) if row else bkt.P_INIT


def get_concepts(uid: int, subject: str):
    if subject == "mine":
        rows = db.rows("SELECT name, prereq FROM topics WHERE user_id=? ORDER BY id", (uid,))
        return [{"name": r["name"], "prereqs": [r["prereq"]] if r["prereq"] else []} for r in rows]
    return concepts_of(subject)


def check_subject(subject: str):
    if subject != "mine" and subject not in SUBJECTS:
        raise HTTPException(400, "Unknown subject")


def pick_concept(uid: int, subject: str, require_bank: bool):
    """Weakest-first, prerequisite-aware, due-for-review boosted, with a little randomness."""
    mm, cs = mastery_map(uid), get_concepts(uid, subject)
    eff = {c["name"]: eff_of(mm.get(c["name"])) for c in cs}
    scored = []
    for c in cs:
        n = c["name"]
        if require_bank and n not in BANK:
            continue
        if any(eff[p] < 0.4 for p in c["prereqs"] if p in eff):
            continue
        row = mm.get(n)
        due = bool(row and bkt.is_due(row["p"], eff[n], row["attempts"]))
        scored.append(((1 - eff[n]) + (0.3 if due else 0.0), n))
    if not scored:
        scored = [(1 - eff[c["name"]], c["name"]) for c in cs if not require_bank or c["name"] in BANK]
    if not scored:
        return None
    scored.sort(reverse=True)
    top = scored[:3]
    return random.choices([n for _, n in top], weights=[max(s, 0.05) for s, _ in top])[0]


def qkey(question: str) -> str:
    return hashlib.md5(question.encode()).hexdigest()[:10]


def shuffled(q):
    order = list(range(4))
    random.shuffle(order)
    return {**q, "options": [q["options"][i] for i in order], "answer_idx": order.index(q["answer_idx"])}


def offline_question(uid: int, concept: str, diff: float):
    bank = BANK.get(concept)
    if not bank:
        return None
    recent = {r["qkey"] for r in db.rows("SELECT qkey FROM attempts WHERE user_id=? ORDER BY id DESC LIMIT 6", (uid,))}
    cands = [b for b in bank if qkey(b[0]) not in recent] or bank
    q, opts, ans, expl, d = min(random.sample(cands, len(cands)), key=lambda x: abs(x[4] - diff))
    return {**shuffled({"question": q, "options": opts, "answer_idx": ans, "explanation": expl}), "difficulty": d}


def summary_for_prompt(uid: int):
    mm = mastery_map(uid)
    vals = sorted(((eff_of(r), c) for c, r in mm.items() if r["attempts"] > 0))
    fmt = lambda xs: ", ".join(f"{c} ({p:.0%})" for p, c in xs)  # noqa: E731
    return {"avg": sum(p for p, _ in vals) / len(vals) if vals else 0.0,
            "weak": fmt(vals[:3]), "strong": fmt(vals[::-1][:3])}


def offline_plan(weak, days):
    kinds = ["Learn the core idea of", "Practice 5 quiz questions on", "Review & fix mistakes in"]
    lines = [f"**Day {d + 1}** — {kinds[(d // len(weak)) % 3]} **{weak[d % len(weak)]}** (15-20 min)."
             for d in range(days)]
    return "\n\n".join(lines) + "\n\nSmall daily steps beat long cramming sessions. You've got this!"


def achievements(u):
    uid = u["id"]
    t = db.one("SELECT COUNT(*) n, CAST(COALESCE(SUM(correct),0) AS INTEGER) c FROM attempts WHERE user_id=?", (uid,))
    mm = mastery_map(uid)
    best = max([eff_of(r) for r in mm.values()] or [0])
    hit = set()
    for subj, v in SUBJECTS.items():
        names = {n for n, _ in v["concepts"]}
        if any(c in names and r["attempts"] > 0 for c, r in mm.items()):
            hit.add(subj)
    docs = db.one("SELECT COUNT(*) n FROM docs WHERE user_id=?", (uid,))["n"]
    msgs = db.one("SELECT COUNT(*) n FROM chats WHERE user_id=? AND role='user'", (uid,))["n"]
    lvl = level_info(u["xp"])[0]
    defs = [("first_step", "🎯", "First Step", "Pehla sawal hal kiya", t["n"] >= 1),
            ("sharp", "🧠", "Sharp Mind", "10 sahi jawab", t["c"] >= 10),
            ("centurion", "💯", "Centurion", "50 sawal hal kiye", t["n"] >= 50),
            ("streak3", "🔥", "On Fire", "3 din ka streak", u["streak"] >= 3),
            ("streak7", "⚡", "Unstoppable", "7 din ka streak", u["streak"] >= 7),
            ("level5", "⭐", "Rising Star", "Level 5 tak pahuncho", lvl >= 5),
            ("master", "🏅", "Concept Master", "Kisi topic me 90%+", best >= 0.9),
            ("explorer", "🌍", "Explorer", "Tried 3 different subjects", len(hit) >= 3),
            ("bookworm", "📚", "Bookworm", "Pehla document upload", docs >= 1),
            ("curious", "💬", "Curious Mind", "Tutor se 5 sawal", msgs >= 5)]
    return [{"id": a, "icon": b, "title": c, "desc": d, "earned": bool(e)} for a, b, c, d, e in defs]


# ----------------------------------------------------------------- auth + profile
@app.get("/api/health")
def health():
    try:
        db.one("SELECT 1 AS x")
        dbok = True
    except Exception:
        dbok = False
    return {"ok": dbok, "llm": llm.enabled(), "db": db.backend(), "version": app.version}


@app.post("/api/auth/register")
async def register(b: RegisterIn, request: Request):
    auth_guard(request, "register")
    email = b.email.strip().lower()
    if not b.accept:
        raise HTTPException(400, "Please confirm you are 16 or older (or have a guardian's permission) and accept the Terms and Privacy Policy.")
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Invalid email")
    check_password(b.password, email)
    if db.one("SELECT id FROM users WHERE email=?", (email,)):
        raise HTTPException(409, "Email already registered")
    lang = b.language if b.language in LANGUAGES else "English"
    role = b.role if b.role in ("student", "teacher") else "student"
    verified = 0 if mailer.configured() else 1          # without SMTP verification is impossible, so it is skipped
    now = bkt.now_iso()
    uid = db.run("INSERT INTO users(email,name,pw_hash,language,created_at,email_verified,role,consented_at) VALUES (?,?,?,?,?,?,?,?)",
                 (email, b.name.strip(), auth.hash_pw(b.password), lang, now, verified, role, now))
    user = db.one("SELECT * FROM users WHERE id=?", (uid,))
    if not verified:
        await send_verification(user)
    return {"token": auth.make_token(uid), "user": public_user(user)}


@app.post("/api/auth/verify")
def verify_email(b: VerifyIn, request: Request):
    auth_guard(request, "verify", limit=20)
    u = auth.user_from_verify_token(b.token)
    if not u:
        raise HTTPException(400, "This verification link is invalid or has expired.")
    db.run("UPDATE users SET email_verified=1 WHERE id=?", (u["id"],))
    return {"ok": True}


@app.post("/api/auth/resend-verification")
async def resend_verification(request: Request, u=Depends(auth.current_user)):
    auth_guard(request, "resend", limit=3)
    if not u["email_verified"]:
        await send_verification(u)
    return {"ok": True, "email_configured": mailer.configured()}


@app.post("/api/auth/login")
def login(b: LoginIn, request: Request):
    auth_guard(request, "login", limit=15)
    u = db.one("SELECT * FROM users WHERE email=?", (b.email.strip().lower(),))
    if not u or not auth.verify_pw(b.password, u["pw_hash"]):
        raise HTTPException(401, "Wrong email or password")
    return {"token": auth.make_token(u["id"]), "user": public_user(u)}


@app.get("/api/config")
def config():
    return {"llm": llm.enabled(), "languages": list(LANGUAGES), "domains": list(llm.DOMAINS), "vision": llm.vision_enabled(), "email": mailer.configured(), "version": app.version}


@app.post("/api/auth/forgot")
async def forgot(b: ForgotIn, request: Request):
    auth_guard(request, "forgot", limit=5)
    u = db.one("SELECT * FROM users WHERE email=?", (b.email.strip().lower(),))
    dev_link = None
    if u:
        link = f"{APP_URL}/#reset={auth.make_reset_token(u)}"
        if not mailer.configured() and os.getenv("NEURO_ENV") != "production" and client_ip(request) in ("127.0.0.1", "::1"):
            dev_link = link                      # local development without an email server: show the link on screen
        if mailer.configured():
            try:
                await mailer.send(u["email"], "Reset your NeuroLearn password",
                                  f"Hi {u['name']},\n\nOpen this link within 30 minutes to choose a new password:\n{link}\n\n"
                                  "If you did not ask for this, you can ignore this email.")
            except Exception as e:  # never reveal delivery problems to the requester
                print(f"[mail] reset email failed: {e}")
        else:
            print(f"[dev] password reset link for {u['email']}: {link}")
    return {"ok": True, "email_configured": mailer.configured(), "dev_link": dev_link}


@app.post("/api/auth/reset")
def reset_password(b: ResetIn, request: Request):
    auth_guard(request, "reset", limit=10)
    u = auth.user_from_reset_token(b.token)
    if not u:
        raise HTTPException(400, "This reset link is invalid or has expired.")
    db.run("UPDATE users SET pw_hash=? WHERE id=?", (auth.hash_pw(b.password), u["id"]))
    u = db.one("SELECT * FROM users WHERE id=?", (u["id"],))
    return {"token": auth.make_token(u["id"]), "user": public_user(u)}


@app.get("/api/topics")
def list_topics(u=Depends(auth.current_user)):
    return db.rows("SELECT id, goal, name, prereq FROM topics WHERE user_id=? ORDER BY id", (u["id"],))


@app.post("/api/topics")
def add_topic(b: TopicIn, u=Depends(auth.current_user)):
    name = re.sub(r"\s+", " ", b.name).strip()
    have = db.rows("SELECT name FROM topics WHERE user_id=?", (u["id"],))
    if len(have) >= 40:
        raise HTTPException(400, "Topic limit reached (40). Delete one first.")
    if name.lower() in [h["name"].lower() for h in have]:
        raise HTTPException(409, "You already have this topic.")
    tid = db.run("INSERT INTO topics(user_id,goal,name,prereq,created_at) VALUES (?,?,?,?,?)",
                 (u["id"], name, name, None, bkt.now_iso()))
    return {"id": tid, "name": name}


@app.post("/api/topics/roadmap")
async def build_roadmap(b: RoadmapIn, u=Depends(auth.current_user)):
    if llm.enabled() and not ai_ok(u):
        raise HTTPException(403, "Please verify your email to use AI features.")
    if not llm.enabled():
        raise HTTPException(503, "Roadmaps need the AI service (API key not configured).")
    if not llm_allowed(u["id"]):
        raise HTTPException(429, "Too many AI requests (per-minute or daily limit). Please try again a bit later.")
    goal = re.sub(r"\s+", " ", b.goal).strip()
    try:
        names = await llm.make_roadmap(goal, u["language"])
    except llm.LLMError as e:
        raise HTTPException(502, f"The AI could not build a roadmap: {e}")
    have = {h["name"].lower() for h in db.rows("SELECT name FROM topics WHERE user_id=?", (u["id"],))}
    names = [n for n in names if n.lower() not in have][: max(0, 40 - len(have))]
    prev, added = None, []
    for n in names:
        db.run("INSERT INTO topics(user_id,goal,name,prereq,created_at) VALUES (?,?,?,?,?)", (u["id"], goal, n, prev, bkt.now_iso()))
        prev = n
        added.append(n)
    return {"goal": goal, "added": added}


@app.delete("/api/topics/{topic_id}")
def delete_topic(topic_id: int, u=Depends(auth.current_user)):
    t = db.one("SELECT * FROM topics WHERE id=? AND user_id=?", (topic_id, u["id"]))
    if not t:
        raise HTTPException(404, "Not found")
    db.run("DELETE FROM topics WHERE id=?", (topic_id,))
    db.run("UPDATE topics SET prereq=? WHERE user_id=? AND prereq=?", (t["prereq"], u["id"], t["name"]))
    db.run("DELETE FROM mastery WHERE user_id=? AND concept=?", (u["id"], t["name"]))
    return {"ok": True}


@app.get("/api/me")
def me(u=Depends(auth.current_user)):
    return {"user": public_user(u), "llm": llm.enabled()}


@app.patch("/api/me")
def update_me(b: ProfileIn, u=Depends(auth.current_user)):
    if b.name is not None:
        db.run("UPDATE users SET name=? WHERE id=?", (b.name.strip(), u["id"]))
    if b.language is not None:
        if b.language not in LANGUAGES:
            raise HTTPException(400, "Unsupported language")
        db.run("UPDATE users SET language=? WHERE id=?", (b.language, u["id"]))
    if b.show_on_leaderboard is not None:
        db.run("UPDATE users SET show_on_leaderboard=? WHERE id=?", (int(b.show_on_leaderboard), u["id"]))
    if b.daily_goal is not None:
        db.run("UPDATE users SET daily_goal=? WHERE id=?", (b.daily_goal, u["id"]))
    if b.role is not None:
        if b.role not in ("student", "teacher"):
            raise HTTPException(400, "Unknown role")
        db.run("UPDATE users SET role=? WHERE id=?", (b.role, u["id"]))
    return {"user": public_user(db.one("SELECT * FROM users WHERE id=?", (u["id"],)))}


@app.get("/api/me/export")
def export_me(u=Depends(auth.current_user)):
    uid = u["id"]
    return {"profile": {k: v for k, v in u.items() if k != "pw_hash"},
            "mastery": db.rows("SELECT * FROM mastery WHERE user_id=?", (uid,)),
            "attempts": db.rows("SELECT * FROM attempts WHERE user_id=?", (uid,)),
            "chats": db.rows("SELECT role,content,ts FROM chats WHERE user_id=?", (uid,)),
            "documents": db.rows("SELECT id,name,created_at FROM docs WHERE user_id=?", (uid,)),
            "affect": db.rows("SELECT state,ts FROM affect WHERE user_id=?", (uid,)),
            "topics": db.rows("SELECT goal,name,prereq FROM topics WHERE user_id=?", (uid,)),
            "classes_joined": db.rows("SELECT c.name, cm.joined_at FROM class_members cm JOIN classes c ON c.id=cm.class_id WHERE cm.user_id=?", (uid,))}


@app.delete("/api/me")
def delete_me(u=Depends(auth.current_user)):
    uid = u["id"]
    for t in ("mastery", "attempts", "chats", "docs", "chunks", "quizzes", "affect", "topics", "class_members", "qreports"):
        db.run(f"DELETE FROM {t} WHERE user_id=?", (uid,))
    for c in db.rows("SELECT id FROM classes WHERE teacher_id=?", (uid,)):
        db.run("DELETE FROM class_members WHERE class_id=?", (c["id"],))
    db.run("DELETE FROM classes WHERE teacher_id=?", (uid,))
    db.run("DELETE FROM users WHERE id=?", (uid,))
    return {"deleted": True}


# ----------------------------------------------------------------- learning
@app.get("/api/subjects")
def subjects():
    return [{"id": k, "title": v["title"], "count": len(v["concepts"])} for k, v in SUBJECTS.items()]


@app.get("/api/dashboard")
def dashboard(subject: str = "cs", u=Depends(auth.current_user)):
    check_subject(subject)
    uid = u["id"]
    mm = mastery_map(uid)
    cs = get_concepts(uid, subject)
    eff = {c["name"]: eff_of(mm.get(c["name"])) for c in cs}
    items, due = [], []
    for c in cs:
        n, row = c["name"], mm.get(c["name"])
        is_due = bool(row and bkt.is_due(row["p"], eff[n], row["attempts"]))
        locked = any(eff[p] < 0.4 for p in c["prereqs"] if p in eff)
        if is_due:
            due.append(n)
        items.append({"name": n, "mastery": round(eff[n], 3), "attempts": row["attempts"] if row else 0,
                      "correct": row["correct"] if row else 0, "due": is_due, "locked": locked,
                      "prereqs": c["prereqs"]})
    tot = db.one("SELECT COUNT(*) n, COALESCE(SUM(correct),0) c FROM attempts WHERE user_id=?", (uid,))
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 13 * 86400))
    act = {r["d"]: r["n"] for r in db.rows(
        "SELECT substr(ts,1,10) d, COUNT(*) n FROM attempts WHERE user_id=? AND ts>=? GROUP BY d", (uid, since))}
    days = [time.strftime("%Y-%m-%d", time.gmtime(time.time() - i * 86400)) for i in range(13, -1, -1)]
    recent = db.rows("SELECT concept,correct,mastery_after,ts FROM attempts WHERE user_id=? ORDER BY id DESC LIMIT 8", (uid,))
    tr = db.rows("SELECT substr(ts,1,10) d, COUNT(*) n, SUM(correct) c FROM attempts WHERE user_id=? AND ts>=? "
                 "GROUP BY d ORDER BY d", (uid, since))
    since7 = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 7 * 86400))
    aff = {r["state"]: r["n"] for r in db.rows(
        "SELECT state, COUNT(*) n FROM affect WHERE user_id=? AND ts>=? GROUP BY state", (uid, since7))}
    done_today = db.one("SELECT COUNT(*) n FROM attempts WHERE user_id=? AND ts>=?", (uid, bkt.today()))["n"]
    return {"user": public_user(u), "llm": llm.enabled(),
            "goal": {"target": u.get("daily_goal") or 10, "done": done_today},
            "trend": [{"day": r["d"], "accuracy": round(r["c"] / r["n"], 3), "n": r["n"]} for r in tr],
            "affect": {"total": sum(aff.values()), "states": aff},
            "achievements": achievements(u),
            "overall": {"avg_mastery": round(sum(eff.values()) / len(eff), 3) if eff else 0, "attempts": tot["n"],
                        "accuracy": round(tot["c"] / tot["n"], 3) if tot["n"] else 0},
            "concepts": items, "due": due, "recent": recent,
            "activity": [{"day": d, "count": act.get(d, 0)} for d in days],
            "state": llm.infer_state(recent)}


@app.post("/api/quiz/next")
async def quiz_next(b: QuizNextIn, u=Depends(auth.current_user)):
    check_subject(b.subject)
    uid = u["id"]
    use_llm = ai_ok(u)
    names = [c["name"] for c in get_concepts(uid, b.subject)]
    if b.subject == "mine" and not use_llm:
        raise HTTPException(503, "Custom topics need the AI service. Ask the site owner to set an API key.")
    if b.subject == "mine" and not names:
        raise HTTPException(400, "Add a topic or build a roadmap first.")
    if b.concept:
        if b.concept not in names:
            raise HTTPException(400, "Unknown concept")
        concept = b.concept
        if not use_llm and concept not in BANK:
            raise HTTPException(503, "This topic needs an AI key (see .env). Try another topic.")
    else:
        concept = pick_concept(uid, b.subject, require_bank=not use_llm)
        if concept is None:
            raise HTTPException(503, "This subject needs an AI key (see .env).")
    eff = eff_of(mastery_map(uid).get(concept))
    label, diff = bkt.difficulty_for(eff)
    q, source = None, "bank"
    cacheable = use_llm and b.subject != "mine"          # custom topics are personal: never shared between users
    if cacheable and random.random() < CACHE_HIT:         # reuse a vetted question: faster and costs no API call
        q = cached_question(uid, concept, u["language"], label)
        if q:
            q["difficulty"], source = diff, "ai"
    if q is None and use_llm and llm_allowed(uid):
        try:
            goal = SUBJECTS[b.subject]["title"] if b.subject in SUBJECTS else None
            if b.subject == "mine":
                tr = db.one("SELECT goal FROM topics WHERE user_id=? AND name=?", (uid, concept))
                goal = tr["goal"] if tr else None
            fresh = await llm.make_quiz(concept, label, u["language"], goal)
            if cacheable:
                store_question(b.subject, concept, u["language"], label, fresh)
            q = {**shuffled(fresh), "difficulty": diff}
            source = "ai"
        except llm.LLMError:
            q = None
    if q is None:
        q = offline_question(uid, concept, diff)
    if q is None:
        raise HTTPException(503, "No question available for this topic right now.")
    qid = uuid.uuid4().hex
    payload = {"concept": concept, "question": q["question"], "options": q["options"],
               "answer_idx": q["answer_idx"], "explanation": q["explanation"],
               "difficulty": q["difficulty"], "qkey": qkey(q["question"])}
    db.run("DELETE FROM quizzes WHERE issued<?", (time.time() - 86400,))
    db.run("INSERT INTO quizzes(id,user_id,payload,issued) VALUES (?,?,?,?)", (qid, uid, json.dumps(payload), time.time()))
    return {"quiz_id": qid, "concept": concept, "difficulty": label, "source": source,
            "question": q["question"], "options": q["options"], "mastery": round(eff, 3)}


@app.post("/api/quiz/answer")
def quiz_answer(b: QuizAnswerIn, u=Depends(auth.current_user)):
    r = db.one("SELECT * FROM quizzes WHERE id=? AND user_id=?", (b.quiz_id, u["id"]))
    if not r:
        raise HTTPException(404, "Quiz expired or already answered")
    db.run("DELETE FROM quizzes WHERE id=?", (b.quiz_id,))
    q = json.loads(r["payload"])
    seconds = round(min(time.time() - r["issued"], 600), 1)
    correct = b.choice == q["answer_idx"]
    concept = q["concept"]
    track = q.get("track", True)
    ts = bkt.now_iso()
    before = after = None
    if track:
        row = db.one("SELECT * FROM mastery WHERE user_id=? AND concept=?", (u["id"], concept))
        before = eff_of(row)
        after = bkt.update(before, correct, q["difficulty"])
        if row:
            db.run("UPDATE mastery SET p=?, attempts=attempts+1, correct=correct+?, last_practiced=? WHERE user_id=? AND concept=?",
                   (after, int(correct), ts, u["id"], concept))
        else:
            db.run("INSERT INTO mastery(user_id,concept,p,attempts,correct,last_practiced) VALUES (?,?,?,?,?,?)",
                   (u["id"], concept, after, 1, int(correct), ts))
    db.run("INSERT INTO attempts(user_id,concept,correct,difficulty,seconds,mastery_after,qkey,ts) VALUES (?,?,?,?,?,?,?,?)",
           (u["id"], concept, int(correct), q["difficulty"], seconds, after, q["qkey"], ts))
    gain = round(10 * (0.5 + q["difficulty"])) if correct else 2
    xp, streak = award(u, gain)
    lvl, lo, hi = level_info(xp)
    return {"correct": correct, "correct_index": q["answer_idx"], "explanation": q["explanation"],
            "concept": concept, "tracked": track, "qkey": q["qkey"],
            "mastery_before": None if before is None else round(before, 3),
            "mastery_after": None if after is None else round(after, 3),
            "seconds": seconds, "xp_gained": gain, "xp": xp, "level": lvl, "level_floor": lo,
            "level_next": hi, "streak": streak}


@app.post("/api/quiz/from-docs")
async def quiz_from_docs(u=Depends(auth.current_user)):
    if llm.enabled() and not ai_ok(u):
        raise HTTPException(403, "Please verify your email to use AI features.")
    if not llm.enabled():
        raise HTTPException(503, "Quizzes from your notes need the AI service (API key not configured).")
    chunks = db.rows("SELECT c.text AS text, d.name AS name FROM chunks c JOIN docs d ON d.id=c.doc_id WHERE c.user_id=?", (u["id"],))
    chunks = [c for c in chunks if len(c["text"]) > 120]
    if not chunks:
        raise HTTPException(400, "Upload a document first (Documents tab).")
    if not llm_allowed(u["id"]):
        raise HTTPException(429, "Too many AI requests (per-minute or daily limit). Please try again a bit later.")
    ch = random.choice(chunks)
    try:
        q = shuffled(await llm.make_doc_quiz(ch["text"], u["language"]))
    except llm.LLMError as e:
        raise HTTPException(502, f"AI se question nahi bana: {e}")
    qid = uuid.uuid4().hex
    payload = {"concept": ch["name"], "question": q["question"], "options": q["options"],
               "answer_idx": q["answer_idx"], "explanation": q["explanation"], "difficulty": 0.5,
               "qkey": qkey(q["question"]), "track": False}
    db.run("INSERT INTO quizzes(id,user_id,payload,issued) VALUES (?,?,?,?)", (qid, u["id"], json.dumps(payload), time.time()))
    return {"quiz_id": qid, "concept": ch["name"], "difficulty": "Medium", "source": "doc",
            "question": q["question"], "options": q["options"], "mastery": None}


_last_affect = {}


@app.delete("/api/affect")
def clear_affect(u=Depends(auth.current_user)):
    db.run("DELETE FROM affect WHERE user_id=?", (u["id"],))
    return {"ok": True}


@app.post("/api/affect")
def log_affect(b: AffectIn, u=Depends(auth.current_user)):
    """Stores only a coarse text label (never video/images). Max one entry per 20 s per user."""
    if b.state not in llm.STATES:
        raise HTTPException(400, "Unknown state")
    now = time.time()
    if now - _last_affect.get(u["id"], 0) < 20:
        return {"saved": False}
    _last_affect[u["id"]] = now
    db.run("INSERT INTO affect(user_id,state,ts) VALUES (?,?,?)", (u["id"], b.state, bkt.now_iso()))
    return {"saved": True}


def _prep_chat(b: ChatIn, u):
    uid = u["id"]
    recent = db.rows("SELECT correct FROM attempts WHERE user_id=? ORDER BY id DESC LIMIT 5", (uid,))
    state = b.mood if b.mood in llm.STATES else llm.infer_state(recent)
    ctx, sources = "", []
    if b.use_docs:
        chunks = db.rows("SELECT c.text AS text, d.name AS name FROM chunks c JOIN docs d ON d.id=c.doc_id WHERE c.user_id=?", (uid,))
        hits = rag.search(b.message, chunks, 4)
        ctx = "\n\n".join(f"[Source: {h['name']}]\n{h['text']}" for h in hits)
        sources = sorted({h["name"] for h in hits})
    history = [{"role": r["role"], "content": r["content"]} for r in reversed(db.rows(
        "SELECT role,content FROM chats WHERE user_id=? ORDER BY id DESC LIMIT 8", (uid,)))]
    return state, ctx, sources, history


@app.post("/api/chat")
async def chat(b: ChatIn, u=Depends(auth.current_user)):
    uid = u["id"]
    check_image(b.image)
    state, ctx, sources, history = _prep_chat(b, u)
    db.run("INSERT INTO chats(user_id,role,content,ts) VALUES (?,?,?,?)", (uid, "user", ("📷 " if b.image else "") + b.message, bkt.now_iso()))
    mode = "ai"
    if not llm.enabled():
        mode = "offline"
        reply = ("🔌 **The AI tutor is offline** — no API key is configured on this server.\n\n"
                 "Quizzes in the Practice tab still work.")
        if ctx:
            reply += "\n\n**Most relevant part of your documents:**\n\n" + ctx[:1200]
    elif not ai_ok(u):
        mode, reply = "unverified", "📧 Please verify your email address to use the AI tutor. Check your inbox (or resend the link from the banner at the top)."
    elif not llm_allowed(uid):
        raise HTTPException(429, "Too many AI requests (per-minute or daily limit). Please try again a bit later.")
    else:
        try:
            reply = await llm.tutor_reply(b.message, history, state, b.concept, summary_for_prompt(uid), u["language"], ctx,
                                          b.domain if b.domain in llm.DOMAINS else "auto", b.image)
        except llm.LLMError as e:
            mode, reply = "error", f"⚠️ The AI request failed: `{e}`\n\nPlease try again in a moment."
    db.run("INSERT INTO chats(user_id,role,content,ts) VALUES (?,?,?,?)", (uid, "assistant", reply, bkt.now_iso()))
    award(u, 1)
    return {"reply": reply, "state": state, "sources": sources, "mode": mode}


@app.post("/api/chat/stream")
async def chat_stream(b: ChatIn, u=Depends(auth.current_user)):
    """Same as /api/chat, but the answer arrives word by word (server-sent events)."""
    check_image(b.image)
    if not ai_ok(u):
        return await chat(b, u)                            # plain JSON: offline / unverified message
    uid = u["id"]
    if not llm_allowed(uid):
        raise HTTPException(429, "Too many AI requests (per-minute or daily limit). Please try again a bit later.")
    state, ctx, sources, history = _prep_chat(b, u)
    db.run("INSERT INTO chats(user_id,role,content,ts) VALUES (?,?,?,?)", (uid, "user", ("📷 " if b.image else "") + b.message, bkt.now_iso()))
    msgs = llm.build_messages(b.message, history, state, b.concept, summary_for_prompt(uid), u["language"], ctx,
                              b.domain if b.domain in llm.DOMAINS else "auto", b.image)

    async def events():
        parts, mode = [], "ai"
        try:
            async for piece in (llm.chat_stream(msgs, model=llm.vision_model()) if b.image else llm.chat_stream(msgs)):
                parts.append(piece)
                yield "data: " + json.dumps({"delta": piece}) + "\n\n"
            reply = "".join(parts).strip()
            if not reply:
                raise llm.LLMError("Empty reply")
        except llm.LLMError as e:
            mode, reply = "error", f"⚠️ The AI request failed: `{e}`\n\nPlease try again in a moment."
        db.run("INSERT INTO chats(user_id,role,content,ts) VALUES (?,?,?,?)", (uid, "assistant", reply, bkt.now_iso()))
        award(u, 1)
        yield "data: " + json.dumps({"done": True, "reply": reply, "state": state, "sources": sources, "mode": mode}) + "\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Content-Encoding": "identity"})


@app.get("/api/chat/history")
def chat_history(u=Depends(auth.current_user)):
    return list(reversed(db.rows("SELECT role,content,ts FROM chats WHERE user_id=? ORDER BY id DESC LIMIT 50", (u["id"],))))


@app.delete("/api/chat/history")
def clear_history(u=Depends(auth.current_user)):
    db.run("DELETE FROM chats WHERE user_id=?", (u["id"],))
    return {"ok": True}


@app.post("/api/plan")
async def plan(b: PlanIn, u=Depends(auth.current_user)):
    check_subject(b.subject)
    mm = mastery_map(u["id"])
    ranked = sorted(get_concepts(u["id"], b.subject), key=lambda c: eff_of(mm.get(c["name"])))
    if not ranked:
        raise HTTPException(400, "Add some topics first (Dashboard → My topics).")
    weak = [c["name"] for c in ranked[:5]]
    if ai_ok(u) and llm_allowed(u["id"]):
        try:
            return {"plan": await llm.make_plan(weak, b.days, u["language"]), "weak": weak, "source": "ai"}
        except llm.LLMError:
            pass
    return {"plan": offline_plan(weak, b.days), "weak": weak, "source": "template"}


# ----------------------------------------------------------------- documents (RAG)
@app.post("/api/docs")
async def upload_doc(file: UploadFile = File(...), u=Depends(auth.current_user)):
    name = (file.filename or "notes.txt")[:120]
    if not name.lower().endswith((".pdf", ".txt", ".md")):
        raise HTTPException(400, "Only PDF, TXT or MD files are supported")
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "File too large (max 5 MB)")
    try:
        parts = rag.chunk(rag.extract(name, data))
    except Exception:
        raise HTTPException(400, "Could not read this file")
    if not parts:
        raise HTTPException(400, "No readable text found (scanned PDFs are not supported)")
    have = db.one("SELECT COUNT(*) n FROM chunks WHERE user_id=?", (u["id"],))["n"]
    if have + len(parts) > 3000:
        raise HTTPException(400, "Document limit reached. Delete an old document first.")
    did = db.run("INSERT INTO docs(user_id,name,created_at) VALUES (?,?,?)", (u["id"], name, bkt.now_iso()))
    with db.conn() as c:
        c.executemany("INSERT INTO chunks(doc_id,user_id,text) VALUES (?,?,?)", [(did, u["id"], p) for p in parts])
    return {"id": did, "name": name, "chunks": len(parts)}


@app.get("/api/docs")
def list_docs(u=Depends(auth.current_user)):
    return db.rows("SELECT d.id, d.name, d.created_at, (SELECT COUNT(*) FROM chunks c WHERE c.doc_id=d.id) chunks "
                   "FROM docs d WHERE d.user_id=? ORDER BY d.id DESC", (u["id"],))


@app.delete("/api/docs/{doc_id}")
def delete_doc(doc_id: int, u=Depends(auth.current_user)):
    if not db.one("SELECT id FROM docs WHERE id=? AND user_id=?", (doc_id, u["id"])):
        raise HTTPException(404, "Not found")
    db.run("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
    db.run("DELETE FROM docs WHERE id=?", (doc_id,))
    return {"ok": True}


@app.get("/api/leaderboard")
def leaderboard(u=Depends(auth.current_user)):
    top = db.rows("SELECT name, xp FROM users WHERE show_on_leaderboard=1 ORDER BY xp DESC LIMIT 20")
    return [{"name": r["name"], "xp": r["xp"], "level": level_info(r["xp"])[0]} for r in top]


# ----------------------------------------------------------------- frontend
# ----------------------------------------------------------------- timed mock exams
@app.post("/api/exam/start")
def exam_start(b: ExamStartIn, u=Depends(auth.current_user)):
    check_subject(b.subject)
    if b.subject == "mine":
        raise HTTPException(400, "Mock exams are available for the built-in subjects.")
    pool = [(c["name"], q) for c in concepts_of(b.subject) for q in BANK.get(c["name"], [])]
    if len(pool) < 3:
        raise HTTPException(400, "Not enough questions in this subject for an exam yet.")
    random.shuffle(pool)
    qs = []
    for concept, (text, opts, ans, expl, diff) in pool[: min(b.n, len(pool))]:
        sh = shuffled({"question": text, "options": opts, "answer_idx": ans, "explanation": expl})
        qs.append({**sh, "concept": concept, "difficulty": diff, "qkey": qkey(text)})
    eid = uuid.uuid4().hex
    db.run("DELETE FROM exams WHERE started<?", (time.time() - 3 * 86400,))
    db.run("INSERT INTO exams(id,user_id,subject,payload,started,minutes,finished) VALUES (?,?,?,?,?,?,?)",
           (eid, u["id"], b.subject, json.dumps(qs), time.time(), b.minutes, 0))
    return {"exam_id": eid, "minutes": b.minutes, "n": len(qs),
            "questions": [{"question": q["question"], "options": q["options"]} for q in qs]}


@app.post("/api/exam/{eid}/submit")
def exam_submit(eid: str, b: ExamSubmitIn, u=Depends(auth.current_user)):
    r = db.one("SELECT * FROM exams WHERE id=? AND user_id=?", (eid, u["id"]))
    if not r or r["finished"]:
        raise HTTPException(404, "Exam not found or already submitted")
    db.run("UPDATE exams SET finished=1 WHERE id=?", (eid,))
    if time.time() > r["started"] + r["minutes"] * 60 + 60:
        raise HTTPException(400, "This exam has expired.")
    qs = json.loads(r["payload"])
    answers = (list(b.answers) + [None] * len(qs))[: len(qs)]
    per, review, gained, right = {}, [], 0, 0
    for q, a in zip(qs, answers):
        ok_ = type(a) is int and a == q["answer_idx"]
        right += int(ok_)
        t = per.setdefault(q["concept"], {"concept": q["concept"], "correct": 0, "total": 0})
        t["total"] += 1
        t["correct"] += int(ok_)
        row = db.one("SELECT * FROM mastery WHERE user_id=? AND concept=?", (u["id"], q["concept"]))
        before = eff_of(row)
        after = bkt.update(before, ok_, q["difficulty"])
        ts = bkt.now_iso()
        if row:
            db.run("UPDATE mastery SET p=?, attempts=attempts+1, correct=correct+?, last_practiced=? WHERE user_id=? AND concept=?",
                   (after, int(ok_), ts, u["id"], q["concept"]))
        else:
            db.run("INSERT INTO mastery(user_id,concept,p,attempts,correct,last_practiced) VALUES (?,?,?,?,?,?)",
                   (u["id"], q["concept"], after, 1, int(ok_), ts))
        db.run("INSERT INTO attempts(user_id,concept,correct,difficulty,seconds,mastery_after,qkey,ts) VALUES (?,?,?,?,?,?,?,?)",
               (u["id"], q["concept"], int(ok_), q["difficulty"], 0, after, q["qkey"], ts))
        gained += round(10 * (0.5 + q["difficulty"])) if ok_ else 2
        review.append({"question": q["question"], "options": q["options"], "chosen": a if type(a) is int else None,
                       "correct_index": q["answer_idx"], "explanation": q["explanation"], "concept": q["concept"], "correct": ok_})
    xp, streak = award(u, gained)
    by_topic = sorted(per.values(), key=lambda t: t["correct"] / t["total"])
    return {"score": right, "total": len(qs), "percent": round(100 * right / max(1, len(qs))), "by_topic": by_topic,
            "weakest": by_topic[0]["concept"] if by_topic and by_topic[0]["correct"] < by_topic[0]["total"] else None,
            "xp_gained": gained, "xp": xp, "streak": streak, "review": review}


@app.post("/api/quiz/report")
def report_question(b: ReportIn, u=Depends(auth.current_user)):
    """Users flag bad AI questions; a cached question reported twice is never served again."""
    if db.one("SELECT user_id FROM qreports WHERE user_id=? AND qkey=?", (u["id"], b.qkey)):
        return {"ok": True, "duplicate": True}
    db.run("INSERT INTO qreports(user_id,qkey,ts) VALUES (?,?,?)", (u["id"], b.qkey, bkt.now_iso()))
    db.run("UPDATE qcache SET reports=reports+1 WHERE qkey=?", (b.qkey,))
    return {"ok": True}


# ----------------------------------------------------------------- classes (teachers / schools)
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def require_teacher(u):
    if (u.get("role") or "student") != "teacher":
        raise HTTPException(403, "Only teacher accounts can do this. Switch your role in Settings.")


def own_class(cid: int, u):
    c = db.one("SELECT * FROM classes WHERE id=? AND teacher_id=?", (cid, u["id"]))
    if not c:
        raise HTTPException(404, "Class not found")
    return c


@app.post("/api/classes")
def create_class(b: ClassIn, u=Depends(auth.current_user)):
    require_teacher(u)
    if db.one("SELECT COUNT(*) n FROM classes WHERE teacher_id=?", (u["id"],))["n"] >= 20:
        raise HTTPException(400, "Class limit reached (20).")
    for _ in range(10):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not db.one("SELECT id FROM classes WHERE code=?", (code,)):
            break
    cid = db.run("INSERT INTO classes(teacher_id,name,code,created_at) VALUES (?,?,?,?)", (u["id"], b.name.strip(), code, bkt.now_iso()))
    return {"id": cid, "name": b.name.strip(), "code": code}


@app.get("/api/classes")
def list_classes(u=Depends(auth.current_user)):
    teaching = db.rows("SELECT c.id, c.name, c.code, (SELECT COUNT(*) FROM class_members m WHERE m.class_id=c.id) AS students "
                       "FROM classes c WHERE c.teacher_id=? ORDER BY c.id", (u["id"],))
    joined = db.rows("SELECT c.id, c.name, t.name AS teacher FROM class_members cm JOIN classes c ON c.id=cm.class_id "
                     "JOIN users t ON t.id=c.teacher_id WHERE cm.user_id=? ORDER BY c.id", (u["id"],))
    return {"teaching": teaching, "joined": joined}


@app.post("/api/classes/join")
def join_class(b: JoinIn, request: Request, u=Depends(auth.current_user)):
    auth_guard(request, "join", limit=20)
    c = db.one("SELECT * FROM classes WHERE code=?", (b.code.strip().upper(),))
    if not c:
        raise HTTPException(404, "No class with this code.")
    if c["teacher_id"] == u["id"]:
        raise HTTPException(400, "You are the teacher of this class.")
    if db.one("SELECT COUNT(*) n FROM class_members WHERE class_id=?", (c["id"],))["n"] >= 500:
        raise HTTPException(400, "This class is full.")
    if not db.one("SELECT user_id FROM class_members WHERE class_id=? AND user_id=?", (c["id"], u["id"])):
        db.run("INSERT INTO class_members(class_id,user_id,joined_at) VALUES (?,?,?)", (c["id"], u["id"], bkt.now_iso()))
    return {"id": c["id"], "name": c["name"]}


@app.delete("/api/classes/{cid}/leave")
def leave_class(cid: int, u=Depends(auth.current_user)):
    db.run("DELETE FROM class_members WHERE class_id=? AND user_id=?", (cid, u["id"]))
    return {"ok": True}


@app.delete("/api/classes/{cid}/members/{uid}")
def remove_member(cid: int, uid: int, u=Depends(auth.current_user)):
    own_class(cid, u)
    db.run("DELETE FROM class_members WHERE class_id=? AND user_id=?", (cid, uid))
    return {"ok": True}


@app.delete("/api/classes/{cid}")
def delete_class(cid: int, u=Depends(auth.current_user)):
    own_class(cid, u)
    db.run("DELETE FROM class_members WHERE class_id=?", (cid,))
    db.run("DELETE FROM classes WHERE id=?", (cid,))
    return {"ok": True}


@app.get("/api/classes/{cid}/students")
def class_students(cid: int, u=Depends(auth.current_user)):
    """Teachers see PROGRESS only (mastery, accuracy, activity). Never chats, documents, camera or mood data."""
    c = own_class(cid, u)
    members = db.rows("SELECT u.id, u.name, u.streak, u.last_active FROM class_members cm JOIN users u ON u.id=cm.user_id "
                      "WHERE cm.class_id=? ORDER BY u.name", (cid,))
    ids = [m["id"] for m in members]
    by_mastery, by_att, per_concept = {}, {}, {}
    if ids:
        ph = ",".join("?" * len(ids))
        for r in db.rows(f"SELECT user_id, concept, p, attempts, last_practiced FROM mastery WHERE user_id IN ({ph}) AND attempts>0", tuple(ids)):
            by_mastery.setdefault(r["user_id"], []).append(r)
        for r in db.rows(f"SELECT user_id, COUNT(*) AS n, CAST(COALESCE(SUM(correct),0) AS INTEGER) AS c FROM attempts "
                         f"WHERE user_id IN ({ph}) GROUP BY user_id", tuple(ids)):
            by_att[r["user_id"]] = r
    out = []
    for m in members:
        rs = by_mastery.get(m["id"], [])
        effs = [(bkt.effective(r["p"], r["last_practiced"]), r) for r in rs]
        for e, r in effs:
            per_concept.setdefault(r["concept"], []).append(e)
        a = by_att.get(m["id"], {"n": 0, "c": 0})
        weakest = min(effs, key=lambda x: x[0]) if effs else None
        out.append({"id": m["id"], "name": m["name"], "streak": m["streak"], "last_active": m["last_active"],
                    "attempts": a["n"], "accuracy": round(a["c"] / a["n"], 3) if a["n"] else None,
                    "avg_mastery": round(sum(e for e, _ in effs) / len(effs), 3) if effs else None,
                    "weakest": weakest[1]["concept"] if weakest else None,
                    "due": sum(1 for e, r in effs if bkt.is_due(r["p"], e, r["attempts"]))})
    weak = sorted(({"concept": k, "avg": round(sum(v) / len(v), 3), "students": len(v)} for k, v in per_concept.items()), key=lambda x: x["avg"])[:5]
    return {"class": {"id": c["id"], "name": c["name"], "code": c["code"]}, "students": out, "weak_topics": weak}


# ----------------------------------------------------------------- operations
@app.get("/api/admin/stats")
def admin_stats(u=Depends(auth.current_user)):
    admins = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
    if u["email"] not in admins or not u["email_verified"]:
        raise HTTPException(403, "Not allowed")
    since_ts = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 7 * 86400))
    since_day = since_ts[:10]
    n = lambda sql, a=(): db.one(sql, a)["n"]  # noqa: E731
    return {"users": n("SELECT COUNT(*) n FROM users"), "new_7d": n("SELECT COUNT(*) n FROM users WHERE created_at>=?", (since_ts,)),
            "active_7d": n("SELECT COUNT(*) n FROM users WHERE last_active>=?", (since_day,)),
            "teachers": n("SELECT COUNT(*) n FROM users WHERE role='teacher'"), "classes": n("SELECT COUNT(*) n FROM classes"),
            "attempts": n("SELECT COUNT(*) n FROM attempts"), "chats": n("SELECT COUNT(*) n FROM chats WHERE role='user'"),
            "documents": n("SELECT COUNT(*) n FROM docs"),
            "question_cache": {"questions": n("SELECT COUNT(*) n FROM qcache"), "served_from_cache": n("SELECT CAST(COALESCE(SUM(uses),0) AS INTEGER) n FROM qcache"),
                               "blocked_by_reports": n("SELECT COUNT(*) n FROM qcache WHERE reports>=2")},
            "backend": db.backend(), "llm": llm.enabled(), "ai_daily_limit": AI_DAILY_LIMIT}


@app.get("/privacy")
def privacy_page():
    return FileResponse(ROOT / "static" / "legal" / "privacy.html")


@app.get("/terms")
def terms_page():
    return FileResponse(ROOT / "static" / "legal" / "terms.html")


@app.get("/robots.txt")
def robots():
    return PlainTextResponse(f"User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: {APP_URL}/sitemap.xml\n")


@app.get("/sitemap.xml")
def sitemap():
    urls = "".join(f"<url><loc>{APP_URL}{p}</loc></url>" for p in ("/", "/privacy", "/terms"))
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
                    media_type="application/xml")


@app.get("/sw.js")
def service_worker():
    return FileResponse(ROOT / "static" / "sw.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(ROOT / "static" / "manifest.webmanifest", media_type="application/manifest+json")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")
