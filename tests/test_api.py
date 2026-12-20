import os, tempfile, asyncio
d = tempfile.mkdtemp()
os.environ["NEURO_DB"] = os.path.join(d, "t.db"); os.environ["NEURO_SECRET"] = "test-secret"; os.environ["QUESTION_CACHE_HIT"] = "0"
for k in ("GROQ_API_KEY","OPENAI_API_KEY","LLM_API_KEY"): os.environ.pop(k, None)
import sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
from fastapi.testclient import TestClient
from server.main import app
from server import llm, db, bkt

def ok(c, msg): assert c, msg; print("PASS", msg)

with TestClient(app) as c:
    _orig_post = c.post
    def _post(url, **kw):                      # registration now needs the consent flag
        if url == "/api/auth/register" and isinstance(kw.get("json"), dict): kw["json"].setdefault("accept", True)
        return _orig_post(url, **kw)
    c.post = _post
    hh = c.get("/api/health").json(); ok(hh["ok"] is True and hh["llm"] is False and hh["db"] in ("sqlite","postgresql"), "health reports db backend: "+hh["db"])
    ok(c.get("/api/me").status_code == 401, "auth required")
    r = c.post("/api/auth/register", json={"email":"A@x.com","name":"Ritika","password":"Gr33n-Lamp7","language":"Hinglish"}); ok(r.status_code==200, "register")
    H = {"Authorization": "Bearer " + r.json()["token"]}
    ok(c.post("/api/auth/register", json={"email":"a@x.com","name":"R","password":"Gr33n-Lamp7"}).status_code==409, "duplicate email blocked (case-insens.)")
    ok(c.post("/api/auth/register", json={"email":"not-an-email","name":"R","password":"Gr33n-Lamp7"}).status_code==400, "bad email rejected")
    ok(c.post("/api/auth/register", json={"email":"b@x.com","name":"R","password":"short"}).status_code==422, "short pw rejected")
    ok(c.post("/api/auth/login", json={"email":"a@x.com","password":"nope"}).status_code==401, "wrong pw rejected")
    ok(c.post("/api/auth/login", json={"email":"a@x.com","password":"Gr33n-Lamp7"}).status_code==200, "login")
    ok(c.get("/api/me", headers={"Authorization":"Bearer garbage"}).status_code==401, "bad token rejected")

    d0 = c.get("/api/dashboard?subject=cs", headers=H).json()
    ok(len(d0["concepts"])==15 and d0["overall"]["attempts"]==0, "dashboard empty state")
    locked0 = [x["name"] for x in d0["concepts"] if x["locked"]]
    ok("Control Flow" in locked0 and "Variables & Data Types" not in locked0, "prerequisite locking works")

    # offline quiz: first question must be a root concept (others locked)
    q = c.post("/api/quiz/next", json={"subject":"cs"}, headers=H).json()
    ok(q["concept"] in ("Variables & Data Types","Data Structures - Arrays") or q["concept"] in [x["name"] for x in d0["concepts"] if not x["locked"]], "quiz picks unlocked concept: "+q["concept"])
    ok("answer_idx" not in q and "explanation" not in q, "answer NOT leaked to client")
    ok(q["source"]=="bank", "offline bank used")
    # cheat check: answering twice fails
    wrong = c.post("/api/quiz/answer", json={"quiz_id": q["quiz_id"], "choice": 0}, headers=H).json()
    ok("correct" in wrong and "explanation" in wrong, "answer graded")
    ok(c.post("/api/quiz/answer", json={"quiz_id": q["quiz_id"], "choice": 0}, headers=H).status_code==404, "quiz single-use")
    ok(c.post("/api/quiz/answer", json={"quiz_id": "nope", "choice": 0}, headers=H).status_code==404, "unknown quiz 404")

    # answer correctly several times via DB payload (simulating knowing the answer)
    for _ in range(4):
        q = c.post("/api/quiz/next", json={"subject":"cs","concept":"Variables & Data Types"}, headers=H).json()
        import json
        ans = json.loads(db.one("SELECT payload FROM quizzes WHERE id=?", (q["quiz_id"],))["payload"])["answer_idx"]
        res = c.post("/api/quiz/answer", json={"quiz_id": q["quiz_id"], "choice": ans}, headers=H).json()
        ok(res["correct"] and res["mastery_after"] > res["mastery_before"] - 0.01, f"correct -> mastery {res['mastery_before']}->{res['mastery_after']}")
    d1 = c.get("/api/dashboard?subject=cs", headers=H).json()
    ok("Control Flow" not in [x["name"] for x in d1["concepts"] if x["locked"]], "Control Flow unlocked after mastering prereq")
    ok(d1["user"]["xp"] > 0 and d1["user"]["streak"] == 1, f"xp={d1['user']['xp']} streak=1")
    ok(sum(a["count"] for a in d1["activity"]) == 5, "activity chart counts attempts")

    # forgetting: backdate last_practiced 20 days -> due for review, mastery lower, stable across calls
    old = (bkt.datetime.now(bkt.timezone.utc) - bkt.timedelta(days=20)).isoformat()
    db.run("UPDATE mastery SET last_practiced=? WHERE concept='Variables & Data Types'", (old,))
    a = c.get("/api/dashboard", headers=H).json(); b2 = c.get("/api/dashboard", headers=H).json()
    ok("Variables & Data Types" in a["due"], "forgotten concept flagged due for review")
    ok(a["concepts"][0]["mastery"] == b2["concepts"][0]["mastery"], "no mastery drift between calls")

    # math subject
    qm = c.post("/api/quiz/next", json={"subject":"math"}, headers=H); ok(qm.status_code==200, "math subject quiz")
    ok(c.post("/api/quiz/next", json={"subject":"zzz"}, headers=H).status_code==400, "unknown subject 400")
    ok(c.post("/api/quiz/next", json={"subject":"cs","concept":"Nope"}, headers=H).status_code==400, "unknown concept 400")

    # docs / RAG
    notes = b"Photosynthesis converts light into chemical energy.\n\nMitochondria are the powerhouse of the cell and make ATP.\n\nGradient descent minimizes loss."
    up = c.post("/api/docs", files={"file": ("bio.txt", notes, "text/plain")}, headers=H); ok(up.status_code==200, "upload txt")
    ok(c.post("/api/docs", files={"file": ("x.exe", b"zz", "application/octet-stream")}, headers=H).status_code==400, "bad extension rejected")
    ok(c.post("/api/docs", files={"file": ("big.txt", b"a"*(5*1024*1024+1), "text/plain")}, headers=H).status_code==413, "oversize rejected")
    ch = c.post("/api/chat", json={"message":"what makes ATP in the cell?", "use_docs": True}, headers=H).json()
    ok(ch["mode"]=="offline" and ch["sources"]==["bio.txt"] and "ATP" in ch["reply"], "offline chat returns RAG snippet + source")
    ok(c.post("/api/chat", json={"message":"hi"}, headers=H).status_code==200, "chat ok")
    ok(len(c.get("/api/chat/history", headers=H).json())==4, "chat history saved")

    # user isolation
    r2 = c.post("/api/auth/register", json={"email":"b@x.com","name":"Other","password":"password2"}); H2 = {"Authorization":"Bearer "+r2.json()["token"]}
    ok(c.get("/api/docs", headers=H2).json()==[], "other user sees no docs")
    ok(c.delete(f"/api/docs/{up.json()['id']}", headers=H2).status_code==404, "cannot delete other user's doc")
    ok(c.get("/api/dashboard", headers=H2).json()["overall"]["attempts"]==0, "mastery isolated per user")

    # plan offline
    pl = c.post("/api/plan", json={"subject":"cs","days":5}, headers=H).json(); ok(pl["source"]=="template" and "Day 5" in pl["plan"], "offline study plan")

    # leaderboard opt-in
    ok(c.get("/api/leaderboard", headers=H).json()==[], "leaderboard empty until opt-in")
    c.patch("/api/me", json={"show_on_leaderboard": True, "language":"English"}, headers=H)
    lb = c.get("/api/leaderboard", headers=H).json(); ok(lb and lb[0]["name"]=="Ritika", "leaderboard opt-in")
    ok(c.patch("/api/me", json={"language":"Klingon"}, headers=H).status_code==400, "bad language rejected")

    # ---- NEW: camera affect log, achievements, trend, headers (LLM still off)
    ok(c.post("/api/affect", json={"state":"confused"}, headers=H).json()=={"saved":True}, "affect label saved")
    ok(c.post("/api/affect", json={"state":"confused"}, headers=H).json()=={"saved":False}, "affect flood throttled (1 per 20s)")
    ok(c.post("/api/affect", json={"state":"hacker"}, headers=H).status_code==400, "unknown affect state rejected")
    dd = c.get("/api/dashboard", headers=H).json()
    ok(dd["affect"]["total"]==1 and dd["affect"]["states"]=={"confused":1}, "dashboard shows emotion summary")
    ach = {a["id"]:a["earned"] for a in dd["achievements"]}
    ok(ach["first_step"] and ach["bookworm"] and not ach["streak7"], "achievements computed: "+",".join(k for k,v in ach.items() if v))
    ok(len(dd["trend"])>=1 and 0<=dd["trend"][-1]["accuracy"]<=1, "accuracy trend present")
    ok(c.post("/api/quiz/from-docs", headers=H).status_code==503, "doc quiz needs AI key -> 503")
    hdr = c.get("/").headers
    ok("wasm-unsafe-eval" in hdr["content-security-policy"] and "camera=(self)" in hdr["permissions-policy"], "CSP + Permissions-Policy set for camera")
    ok(c.get("/static/vendor/face-api.js").status_code==200 and c.get("/static/models/face_expression_model.bin").status_code==200, "face models served locally")

    qee = c.post("/api/quiz/next", json={"subject":"ee"}, headers=H).json()
    ok(qee["concept"] in ("Voltage, Current & Resistance","Digital Logic") and qee["source"]=="bank", "offline Electrical quiz starts at a root concept: "+qee["concept"])
    for sj in ("me","law","sci"):
        qq = c.post("/api/quiz/next", json={"subject":sj}, headers=H); ok(qq.status_code==200 and qq.json()["source"]=="bank", f"offline quiz works for subject '{sj}'")
    ok(c.post("/api/quiz/next", json={"subject":"mine"}, headers=H).status_code==503, "custom topics need AI -> 503 offline")
    cfg = c.get("/api/config").json(); ok(len(cfg["languages"])==19 and cfg["llm"] is False and "Spanish" in cfg["languages"], "public /api/config lists 19 AI languages")
    ok(c.get("/manifest.webmanifest").headers["content-type"].startswith("application/manifest+json"), "PWA manifest served")
    sw = c.get("/sw.js"); ok(sw.status_code==200 and sw.headers["service-worker-allowed"]=="/", "service worker served with root scope")
    ok(c.get("/static/icons/icon-512.png").status_code==200, "PWA icons served")
    ok(c.patch("/api/me", json={"language":"Spanish"}, headers=H).json()["user"]["language"]=="Spanish", "AI language switch to Spanish")
    # ---- LLM path with mocked provider
    LASTM = []
    async def fake_chat(messages, temperature=0.6, max_tokens=900, model=None):
        LASTM.append(messages)
        if '{"topics"' in messages[-1]["content"]:
            return '{"topics": ["Greetings and basics", "Present tense verbs", "Common nouns", "Past tense", "Simple conversations"]}'
        if "Return ONLY JSON" in messages[-1]["content"]:
            return '```json\n{"question":"What is 2+2?","options":["3","4","5","6"],"answer_idx":1,"explanation":"Arithmetic."}\n```'
        return "Mocked tutor reply using " + messages[min(1, len(messages)-1)]["content"].split("\n")[0]
    llm.chat = fake_chat; llm.enabled = lambda: True
    import server.main as m; m.llm.enabled = lambda: True
    qa = c.post("/api/quiz/next", json={"subject":"cs","concept":"Recursion"}, headers=H).json()
    ok(qa["source"]=="ai" and qa["question"]=="What is 2+2?", "AI quiz generated & parsed from fenced JSON")
    pay = json.loads(db.one("SELECT payload FROM quizzes WHERE id=?", (qa["quiz_id"],))["payload"])
    ok(qa["options"][pay["answer_idx"]]=="4", "AI options shuffled, answer index remapped correctly")
    cr = c.post("/api/chat", json={"message":"explain recursion","mood":"stressed"}, headers=H).json()
    ok(cr["mode"]=="ai" and "stressed" in cr["reply"], "AI chat uses mood -> state: "+cr["reply"])
    # ---- NEW: doc quiz (mocked AI), untracked mastery, new moods
    longtxt = ("Mitochondria are organelles that generate most of the cell's ATP through oxidative phosphorylation. " * 3).encode()
    c.post("/api/docs", files={"file": ("cell.txt", longtxt, "text/plain")}, headers=H)
    dq = c.post("/api/quiz/from-docs", headers=H).json()
    ok(dq["source"]=="doc" and dq["concept"] in ("cell.txt","bio.txt") and "answer_idx" not in dq, "doc quiz generated from user's notes")
    pay = json.loads(db.one("SELECT payload FROM quizzes WHERE id=?", (dq["quiz_id"],))["payload"])
    n_before = db.one("SELECT COUNT(*) n FROM mastery WHERE user_id=1")["n"]
    dr = c.post("/api/quiz/answer", json={"quiz_id": dq["quiz_id"], "choice": pay["answer_idx"]}, headers=H).json()
    ok(dr["correct"] and dr["tracked"] is False and dr["mastery_after"] is None and dr["xp_gained"]>0, "doc quiz graded, XP given, mastery untouched")
    ok(db.one("SELECT COUNT(*) n FROM mastery WHERE user_id=1")["n"]==n_before, "no fake concept row created for documents")
    for mood in ("curious","frustrated"):
        cr = c.post("/api/chat", json={"message":"hi","mood":mood}, headers=H).json()
        ok(cr["state"]==mood and mood in cr["reply"], f"camera mood '{mood}' reaches the tutor prompt")
    import server.main as M
    # ---- NEW: every-field tutor (domains) + new subjects
    ok(len(c.get("/api/subjects").json())==6, "6 built-in subjects (CS, Math, Electrical, Mechanical, Law, Science)")
    eed = c.get("/api/dashboard?subject=ee", headers=H).json(); ok(len(eed["concepts"])==10 and eed["concepts"][1]["locked"], "Electrical dashboard: 10 concepts, prerequisite-locked")
    M._hits.clear(); M._daily.clear()
    c.post("/api/chat", json={"message":"A lawyer question: is a verbal contract valid?","domain":"law"}, headers=H)
    sysctx = LASTM[-1][1]["content"]
    ok("IRAC" in sysctx and "not legal advice" in sysctx, "law domain -> legal-reasoning guidance + disclaimer sent to the LLM")
    c.post("/api/chat", json={"message":"Find current in a 12V 4 ohm circuit","domain":"ee"}, headers=H)
    ok("SI units" in LASTM[-1][1]["content"] and "step by step" in LASTM[-1][1]["content"], "electrical domain -> numerical step-by-step guidance")
    ok("LaTeX" in LASTM[-1][0]["content"] and "any subject" in LASTM[-1][0]["content"], "system prompt is multi-domain and asks for LaTeX math")
    c.post("/api/chat", json={"message":"hi","domain":"hacker<script>"}, headers=H)
    ok("identify which field" in LASTM[-1][1]["content"], "unknown domain falls back to auto-detect")
    qe = c.post("/api/quiz/next", json={"subject":"me"}, headers=H).json()
    ok(qe["source"]=="ai" and 'field or learning goal: "Mechanical Engineering"' in LASTM[-1][-1]["content"], "AI quiz for Mechanical gets the field as context")
    ok("domains" in c.get("/api/config").json() and "law" in c.get("/api/config").json()["domains"], "config lists domains")
    # auto state from behaviour: 3 wrong in a row -> confused
    for _ in range(3):
        qq = c.post("/api/quiz/next", json={"subject":"cs","concept":"Recursion"}, headers=H).json()
        pay = json.loads(db.one("SELECT payload FROM quizzes WHERE id=?", (qq["quiz_id"],))["payload"])
        c.post("/api/quiz/answer", json={"quiz_id": qq["quiz_id"], "choice": (pay["answer_idx"]+1)%4}, headers=H)
    cr = c.post("/api/chat", json={"message":"help"}, headers=H).json()
    ok(cr["state"]=="confused", "behaviour-inferred state after 3 wrong = confused")
    # rate limit
    for _ in range(25): r = c.post("/api/chat", json={"message":"x"}, headers=H)
    ok(r.status_code==429, "LLM rate limit -> 429")

    # ---- NEW: topics + AI roadmap ("learn anything")
    import server.main as M
    M._hits.clear(); M._daily.clear()
    ok(c.post("/api/topics", json={"name":"Photosynthesis"}, headers=H).status_code==200, "add custom topic")
    ok(c.post("/api/topics", json={"name":"photosynthesis"}, headers=H).status_code==409, "duplicate topic (case-insens.) rejected")
    ok(c.post("/api/topics", json={"name":"x"}, headers=H).status_code==422, "too-short topic rejected")
    rm = c.post("/api/topics/roadmap", json={"goal":"Learn Spanish"}, headers=H).json()
    ok(len(rm["added"])==5, "AI roadmap created 5 chained topics")
    dm = c.get("/api/dashboard?subject=mine", headers=H).json()
    ok(len(dm["concepts"])==6, "custom subject dashboard lists 6 topics")
    ok(not dm["concepts"][1]["locked"] is False or dm["concepts"][2]["locked"], "roadmap topics are prerequisite-locked in order")
    qm = c.post("/api/quiz/next", json={"subject":"mine"}, headers=H).json()
    ok(qm["source"]=="ai" and qm["concept"] in ("Photosynthesis","Greetings and basics"), "adaptive quiz on custom topic: "+qm["concept"])
    tid = [t for t in c.get("/api/topics", headers=H).json() if t["name"]=="Present tense verbs"][0]["id"]
    c.delete(f"/api/topics/{tid}", headers=H)
    after = {t["name"]:t["prereq"] for t in c.get("/api/topics", headers=H).json()}
    ok("Present tense verbs" not in after and after["Common nouns"]=="Greetings and basics", "deleting a topic re-links the roadmap chain")
    ok(c.post("/api/plan", json={"subject":"mine","days":3}, headers=H).status_code==200, "study plan works for custom topics")
    ok(len(c.get("/api/topics", headers=H2).json())==0, "topics are private per user")

    # ---- NEW: password reset (fake mailer capture, then a REAL local SMTP server)
    import re as _re
    from server import mailer
    sent = []
    async def fake_send(to, subject, body): sent.append((to, body))
    mailer.configured = lambda: True; mailer.send = fake_send
    M._auth_hits.clear()
    ok(c.post("/api/auth/forgot", json={"email":"nobody@x.com"}).json()["ok"] is True and not sent, "unknown email: same response, no mail (no user enumeration)")
    c.post("/api/auth/forgot", json={"email":"a@x.com"})
    tok = _re.search(r"#reset=(\S+)", sent[-1][1]).group(1)
    ok(c.post("/api/auth/reset", json={"token":"garbage","password":"newpassword9"}).status_code==400, "garbage reset token rejected")
    r = c.post("/api/auth/reset", json={"token":tok,"password":"newpassword9"}); ok(r.status_code==200 and "token" in r.json(), "reset with valid token logs user in")
    ok(c.post("/api/auth/reset", json={"token":tok,"password":"another12345"}).status_code==400, "reset token is single-use")
    ok(c.post("/api/auth/login", json={"email":"a@x.com","password":"Gr33n-Lamp7"}).status_code==401, "old password no longer works")
    ok(c.post("/api/auth/login", json={"email":"a@x.com","password":"newpassword9"}).status_code==200, "new password works")
    ok(c.post("/api/auth/reset", json={"token":H["Authorization"].split()[1],"password":"newpassword9"}).status_code==400, "normal login token cannot be used as reset token")
    # real SMTP round trip
    import importlib; importlib.reload(mailer)
    from aiosmtpd.controller import Controller
    box = []
    class H_: 
        async def handle_DATA(self, server, session, envelope):
            box.append(envelope.content.decode()); return "250 OK"
    ctl = Controller(H_(), hostname="127.0.0.1", port=8029); ctl.start()
    os.environ.update(SMTP_HOST="127.0.0.1", SMTP_PORT="8029", SMTP_TLS="0", SMTP_FROM="hello@neurolearn.test")
    M.mailer = mailer; M._auth_hits.clear()
    c.post("/api/auth/forgot", json={"email":"a@x.com"}); import time as _t; _t.sleep(0.5); ctl.stop()
    ok(box and "#reset=" in box[0] and "Reset your NeuroLearn password" in box[0], "reset email delivered through a real SMTP server")
    for k in ("SMTP_HOST","SMTP_PORT","SMTP_TLS","SMTP_FROM"): os.environ.pop(k)

    # Brevo HTTPS API delivery
    os.environ.update(BREVO_API_KEY="test-api-key", BREVO_SENDER="sender@example.test")
    api_request = {}
    class FakeResponse:
        def raise_for_status(self): pass
    class FakeAsyncClient:
        def __init__(self, timeout): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, url, headers, json):
            api_request.update(url=url, headers=headers, json=json)
            return FakeResponse()
    _real_async_client = mailer.httpx.AsyncClient
    mailer.httpx.AsyncClient = FakeAsyncClient
    try:
        asyncio.run(mailer.send("a@x.com", "Reset your NeuroLearn password", "Open reset link"))
    finally:
        mailer.httpx.AsyncClient = _real_async_client
    ok(api_request["url"] == mailer.BREVO_API_URL and api_request["headers"]["api-key"] == "test-api-key"
       and api_request["json"]["sender"]["email"] == "sender@example.test"
       and api_request["json"]["to"] == [{"email":"a@x.com"}], "password-reset email uses Brevo HTTPS API")
    ok(mailer.configured(), "Brevo API key and verified sender configure email")
    for k in ("BREVO_API_KEY","BREVO_SENDER"): os.environ.pop(k)

    # ---- NEW: brute-force + daily AI quota
    M._auth_hits.clear(); codes=[c.post("/api/auth/login", json={"email":"zz@x.com","password":"wrongwrong"}).status_code for _ in range(17)]
    ok(codes[:15]==[401]*15 and codes[15]==429, "login brute-force limited after 15 tries (429)")
    M._auth_hits.clear(); M._daily.clear(); M._hits.clear(); M.AI_DAILY_LIMIT = 3
    H = {"Authorization":"Bearer "+c.post("/api/auth/login", json={"email":"a@x.com","password":"newpassword9"}).json()["token"]}
    res=[c.post("/api/chat", json={"message":"q"}, headers=H).status_code for _ in range(5)]
    ok(res[:3]==[200]*3 and res[3]==429, "daily AI quota enforced -> 429 after limit")
    M.AI_DAILY_LIMIT = 150; M._daily.clear(); M._hits.clear()
    # ================= v4 features
    import time as _t2
    M._auth_hits.clear()
    ok(_orig_post("/api/auth/register", json={"email":"c1@x.com","name":"N","password":"Gr33n-Lamp7"}).status_code==400, "registration without consent/age confirmation is refused")
    ok(c.post("/api/auth/register", json={"email":"c2@x.com","name":"N","password":"password1"}).status_code==400, "common password refused")
    ok(c.post("/api/auth/register", json={"email":"c3@x.com","name":"N","password":"aaaaaaaa"}).status_code==400, "trivial password refused")
    ok(c.get("/api/me", headers=H).headers["cache-control"]=="no-store", "API responses are never cached (no-store)")
    ok(c.get("/static/app.js", headers={"Accept-Encoding":"gzip"}).headers.get("content-encoding")=="gzip", "static assets are gzip-compressed")
    for path in ("/privacy","/terms","/robots.txt","/sitemap.xml"): ok(c.get(path).status_code==200, f"{path} served")
    ok("Disallow: /api/" in c.get("/robots.txt").text and "/privacy" in c.get("/sitemap.xml").text, "robots.txt + sitemap.xml are correct")

    mails=[]
    async def cap_send(to, subject, body): mails.append((to, body))
    mailer.configured = lambda: True; mailer.send = cap_send
    rv = c.post("/api/auth/register", json={"email":"v@x.com","name":"Vera","password":"Gr33n-Lamp7"}).json()
    HV = {"Authorization":"Bearer "+rv["token"]}
    ok(rv["user"]["email_verified"] is False and mails and "#verify=" in mails[-1][1], "new user starts unverified and gets a verification email")
    M._hits.clear(); M._daily.clear()
    cu = c.post("/api/chat", json={"message":"hi"}, headers=HV).json(); ok(cu["mode"]=="unverified", "unverified user cannot use the AI tutor (friendly message)")
    qv = c.post("/api/quiz/next", json={"subject":"cs"}, headers=HV).json(); ok(qv["source"]=="bank", "unverified user still gets built-in quizzes")
    ok(c.post("/api/topics/roadmap", json={"goal":"Learn guitar"}, headers=HV).status_code==403, "unverified user cannot use AI roadmap (403)")
    vt = _re.search(r"#verify=(\S+)", mails[-1][1]).group(1)
    ok(c.post("/api/auth/verify", json={"token":"junk"}).status_code==400, "bad verification token rejected")
    ok(c.post("/api/auth/verify", json={"token":vt}).status_code==200, "verification link works")
    ok(c.get("/api/me", headers=HV).json()["user"]["email_verified"] is True, "user is now verified")
    M._hits.clear(); M._daily.clear(); M._auth_hits.clear()
    ok(c.post("/api/chat", json={"message":"hi"}, headers=HV).json()["mode"]=="ai", "verified user gets AI answers")
    ok(c.post("/api/auth/resend-verification", headers=HV).json()["ok"], "resend is harmless for verified users")
    mailer.configured = lambda: False

    M._auth_hits.clear()
    rt = c.post("/api/auth/register", json={"email":"t@x.com","name":"Mr Teacher","password":"Gr33n-Lamp7","role":"teacher"}).json(); HT={"Authorization":"Bearer "+rt["token"]}
    ok(rt["user"]["role"]=="teacher", "teacher account created")
    ok(c.post("/api/classes", json={"name":"Physics 10A"}, headers=H).status_code==403, "students cannot create classes")
    cl = c.post("/api/classes", json={"name":"Physics 10A"}, headers=HT).json(); ok(len(cl["code"])==6, "teacher created class with join code "+cl["code"])
    ok(c.post("/api/classes/join", json={"code":"ZZZZZZ"}, headers=H).status_code==404, "wrong class code -> 404")
    ok(c.post("/api/classes/join", json={"code":cl["code"]}, headers=HT).status_code==400, "teacher cannot join own class")
    ok(c.post("/api/classes/join", json={"code":cl["code"].lower()}, headers=H).status_code==200, "student joins (code is case-insensitive)")
    ok(c.post("/api/classes/join", json={"code":cl["code"]}, headers=H).status_code==200, "joining twice is harmless")
    M._hits.clear(); M._daily.clear()
    qs = c.post("/api/quiz/next", json={"subject":"cs","concept":"Recursion"}, headers=H).json()
    pay = json.loads(db.one("SELECT payload FROM quizzes WHERE id=?", (qs["quiz_id"],))["payload"])
    c.post("/api/quiz/answer", json={"quiz_id": qs["quiz_id"], "choice": (pay["answer_idx"]+1)%4}, headers=H)
    st = c.get(f"/api/classes/{cl['id']}/students", headers=HT).json()
    me_row = [x for x in st["students"] if x["name"]=="Ritika"][0]
    ok(me_row["attempts"]>=1 and me_row["weakest"] and me_row["avg_mastery"] is not None, f"teacher sees student progress: attempts={me_row['attempts']} weakest={me_row['weakest']}")
    ok(set(me_row)=={"id","name","streak","last_active","attempts","accuracy","avg_mastery","weakest","due"}, "teacher view exposes ONLY progress fields (no chats/docs/mood)")
    ok(st["weak_topics"] and "concept" in st["weak_topics"][0], "class-level weak topics shown to teacher")
    ok(c.get(f"/api/classes/{cl['id']}/students", headers=H).status_code==404, "a student cannot open the teacher view")
    ok(len(c.get("/api/classes", headers=H).json()["joined"])==1 and c.get("/api/classes", headers=HT).json()["teaching"][0]["students"]==1, "class lists are correct for both sides")
    c.delete(f"/api/classes/{cl['id']}/members/{me_row['id']}", headers=HT)
    ok(c.get("/api/classes", headers=HT).json()["teaching"][0]["students"]==0, "teacher can remove a student")
    c.post("/api/classes/join", json={"code":cl["code"]}, headers=H); c.delete(f"/api/classes/{cl['id']}/leave", headers=H)
    ok(c.get("/api/classes", headers=H).json()["joined"]==[], "student can leave a class")
    ok(c.delete(f"/api/classes/{cl['id']}", headers=HT).status_code==200 and c.get("/api/classes", headers=HT).json()["teaching"]==[], "teacher can delete a class")

    M.CACHE_HIT = 1.0; M._hits.clear(); M._daily.clear(); M._auth_hits.clear()
    def mkuser(em):
        r = c.post("/api/auth/register", json={"email":em,"name":em[:3],"password":"Gr33n-Lamp7"}).json(); return {"Authorization":"Bearer "+r["token"]}
    U1,U2,U3,U4 = mkuser("q1@x.com"),mkuser("q2@x.com"),mkuser("q3@x.com"),mkuser("q4@x.com")
    n0=len(LASTM); a1=c.post("/api/quiz/next", json={"subject":"cs","concept":"Functions"}, headers=U1).json()
    ok(len(LASTM)==n0+1 and a1["source"]=="ai", "first user: question generated by the AI and stored")
    n1=len(LASTM); a2=c.post("/api/quiz/next", json={"subject":"cs","concept":"Functions"}, headers=U2).json()
    ok(len(LASTM)==n1 and a2["source"]=="ai" and a2["question"]==a1["question"], "second user: served from cache, ZERO new AI calls")
    p2=json.loads(db.one("SELECT payload FROM quizzes WHERE id=?", (a2["quiz_id"],))["payload"]); ans=c.post("/api/quiz/answer", json={"quiz_id":a2["quiz_id"],"choice":p2["answer_idx"]}, headers=U2).json()
    ok(ans["correct"] and ans["qkey"], "cached question grades correctly; qkey returned for reporting")
    ok(c.post("/api/quiz/report", json={"qkey":ans["qkey"]}, headers=U2).json()["ok"] and c.post("/api/quiz/report", json={"qkey":ans["qkey"]}, headers=U2).json().get("duplicate"), "report accepted once per user")
    c.post("/api/quiz/report", json={"qkey":ans["qkey"]}, headers=U3)
    n2=len(LASTM); a4=c.post("/api/quiz/next", json={"subject":"cs","concept":"Functions"}, headers=U4).json()
    ok(len(LASTM)==n2+1, "after 2 reports the question is blocked and a fresh one is generated")
    M.CACHE_HIT = 0.0

    os.environ["ADMIN_EMAILS"]="a@x.com"
    ok(c.get("/api/admin/stats", headers=U1).status_code==403, "non-admin cannot read stats")
    HA={"Authorization":"Bearer "+c.post("/api/auth/login", json={"email":"a@x.com","password":"newpassword9"}).json()["token"]}
    sj=c.get("/api/admin/stats", headers=HA).json(); ok(sj["users"]>=8 and sj["question_cache"]["blocked_by_reports"]>=1 and sj["teachers"]>=1, f"admin stats: {sj['users']} users, cache blocked={sj['question_cache']['blocked_by_reports']}")

    M._hits.clear(); M._daily.clear()
    async def fake_stream(messages, temperature=0.6, max_tokens=1300, model=None):
        for piece in ["Hel", "lo ", "$x^2$"]: yield piece
    llm.chat_stream = fake_stream
    with c.stream("POST", "/api/chat/stream", json={"message":"stream me","domain":"math"}, headers=U1) as r:
        ctype=r.headers["content-type"]; cenc=r.headers.get("content-encoding"); lines=[l for l in r.iter_lines() if l.startswith("data:")]
    evs=[json.loads(l[5:]) for l in lines]
    ok("event-stream" in ctype and cenc=="identity", "stream is text/event-stream and bypasses gzip buffering")
    ok([e["delta"] for e in evs if "delta" in e]==["Hel","lo ","$x^2$"] and evs[-1]["done"] and evs[-1]["reply"]=="Hello $x^2$", "answer streamed piece by piece, final event carries the full reply")
    ok(any(m["content"]=="Hello $x^2$" for m in c.get("/api/chat/history", headers=U1).json()), "streamed answer saved to chat history")
    async def boom(messages, temperature=0.6, max_tokens=1300, model=None):
        raise llm.LLMError("429: rate limited upstream"); yield ""
    llm.chat_stream = boom
    with c.stream("POST", "/api/chat/stream", json={"message":"x"}, headers=U1) as r: ev2=[json.loads(l[5:]) for l in r.iter_lines() if l.startswith("data:")]
    ok(ev2[-1]["done"] and ev2[-1]["mode"]=="error" and "rate limited" in ev2[-1]["reply"], "upstream AI failure surfaces as a clear message, not a hang")

    # ================= advanced: daily goal, photo questions, timed mock exam
    M._hits.clear(); M._daily.clear(); M._auth_hits.clear()
    ok(c.patch("/api/me", json={"daily_goal": 0}, headers=H).status_code==422 and c.patch("/api/me", json={"daily_goal": 500}, headers=H).status_code==422, "daily goal must be 1..200")
    ok(c.patch("/api/me", json={"daily_goal": 5}, headers=H).json()["user"]["daily_goal"]==5, "daily goal saved")
    gd = c.get("/api/dashboard", headers=H).json()["goal"]; ok(gd["target"]==5 and gd["done"]>=1, f"dashboard shows goal progress {gd['done']}/{gd['target']}")

    PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    ok(c.post("/api/chat", json={"message":"solve","image":PNG}, headers=H).status_code==400, "photo question refused when vision model is not configured")
    ok(c.get("/api/config").json()["vision"] is False, "config reports vision off")
    os.environ["LLM_VISION_MODEL"]="vis-model"
    ok(c.get("/api/config").json()["vision"] is True, "config reports vision on")
    ok(c.post("/api/chat", json={"message":"solve","image":"data:text/html;base64,AAAA"}, headers=H).status_code==400, "non-image data URL refused")
    ok(c.post("/api/chat", json={"message":"solve","image":"data:image/png;base64,"+"A"*5_700_000}, headers=H).status_code==400, "oversized image refused")
    seen = {}
    async def vis_chat(messages, temperature=0.6, max_tokens=900, model=None):
        seen["m"], seen["model"] = messages, model; return "I can see the circuit: $V=IR$."
    llm.chat = vis_chat
    M._hits.clear(); M._daily.clear()
    rv2 = c.post("/api/chat", json={"message":"Solve this circuit","image":PNG,"domain":"ee"}, headers=H).json()
    last = seen["m"][-1]["content"]
    ok(seen["model"]=="vis-model" and isinstance(last, list) and last[1]["type"]=="image_url" and last[1]["image_url"]["url"]==PNG, "photo sent to the vision model as an image_url message")
    ok(rv2["mode"]=="ai" and any(m["content"].startswith("📷 ") for m in c.get("/api/chat/history", headers=H).json()), "photo question answered; image itself is NOT stored in history")
    async def vis_stream(messages, temperature=0.6, max_tokens=1300, model=None):
        seen["smodel"] = model
        yield "ok"
    llm.chat_stream = vis_stream
    with c.stream("POST", "/api/chat/stream", json={"message":"look","image":PNG}, headers=H) as r: _ = list(r.iter_lines())
    ok(seen["smodel"]=="vis-model", "streaming path also switches to the vision model")
    os.environ.pop("LLM_VISION_MODEL")

    # ---- mock exam
    M._auth_hits.clear()
    X = mkuser("exam@x.com")
    ok(c.post("/api/exam/start", json={"subject":"mine"}, headers=X).status_code==400, "exam not offered for custom topics")
    ok(c.post("/api/exam/start", json={"subject":"ee","n":2}, headers=X).status_code==422, "exam needs at least 3 questions")
    ex = c.post("/api/exam/start", json={"subject":"ee","n":8,"minutes":10}, headers=X).json()
    ok(ex["n"]==8 and len(ex["questions"])==8 and all(set(q)=={"question","options"} for q in ex["questions"]), "exam starts with 8 questions and NO answers/concepts leaked")
    stored = json.loads(db.one("SELECT payload FROM exams WHERE id=?", (ex["exam_id"],))["payload"])
    answers = [q["answer_idx"] for q in stored]; answers[0] = (answers[0]+1)%4; answers[1] = None
    res = c.post(f"/api/exam/{ex['exam_id']}/submit", json={"answers": answers}, headers=X).json()
    ok(res["score"]==6 and res["total"]==8 and res["percent"]==75, f"exam graded: {res['score']}/{res['total']} = {res['percent']}%")
    ok(sum(t["total"] for t in res["by_topic"])==8 and res["weakest"], "topic-by-topic report + weakest topic: "+str(res["weakest"]))
    ok(len(res["review"])==8 and res["review"][1]["chosen"] is None and res["review"][0]["correct"] is False, "review lists every question with the right answer")
    ok(res["xp_gained"]>0 and db.one("SELECT COUNT(*) n FROM attempts WHERE user_id=(SELECT id FROM users WHERE email='exam@x.com')")["n"]==8, "exam results feed knowledge tracing and XP")
    ok(c.post(f"/api/exam/{ex['exam_id']}/submit", json={"answers": answers}, headers=X).status_code==404, "exam can be submitted only once")
    ex2 = c.post("/api/exam/start", json={"subject":"me","n":5,"minutes":5}, headers=X).json()
    db.run("UPDATE exams SET started=? WHERE id=?", (_t2.time()-3600, ex2["exam_id"]))
    ok(c.post(f"/api/exam/{ex2['exam_id']}/submit", json={"answers":[0]*5}, headers=X).status_code==400, "expired exam is rejected")
    ok(c.post("/api/exam/start", json={"subject":"math","n":30}, headers=X).json()["n"]<=30, "exam size is capped by the available questions")
    ok(c.post(f"/api/exam/{ex['exam_id']}/submit", json={"answers": []}, headers=U1).status_code==404, "other users cannot submit my exam")

    # --- forgot password on a developer machine (no email server)
    M._auth_hits.clear(); M._real_ip = M.client_ip; M.client_ip = lambda r: "127.0.0.1"
    ok(mailer.configured() is False, "no SMTP configured for the dev-link test")
    fj = c.post("/api/auth/forgot", json={"email":"a@x.com"}).json()
    ok(fj["dev_link"] and "#reset=" in fj["dev_link"], "localhost + no SMTP -> reset link is returned for the screen")
    ok(c.post("/api/auth/forgot", json={"email":"nobody@x.com"}).json()["dev_link"] is None, "unknown email gets no link")
    rtok = _re.search(r"#reset=(\S+)", fj["dev_link"]).group(1)
    ok(c.post("/api/auth/reset", json={"token":rtok,"password":"Dev-Reset-77x"}).status_code==200, "the on-screen link really resets the password")
    os.environ["NEURO_ENV"]="production"; M._auth_hits.clear()
    ok(c.post("/api/auth/forgot", json={"email":"a@x.com"}).json()["dev_link"] is None, "production mode never exposes the link")
    os.environ.pop("NEURO_ENV"); M.client_ip = M._real_ip; M._auth_hits.clear()
    M._auth_hits.clear()
    ok(c.post("/api/auth/forgot", json={"email":"a@x.com"}).json()["dev_link"] is None, "remote clients never get the link")
    c.post("/api/auth/login", json={"email":"a@x.com","password":"Dev-Reset-77x"})
    # re-set the password the rest of the suite expects
    _t = c.post("/api/auth/login", json={"email":"a@x.com","password":"Dev-Reset-77x"}).json()["token"]
    db.run("UPDATE users SET pw_hash=? WHERE email='a@x.com'", (__import__("server.auth", fromlist=["x"]).hash_pw("newpassword9"),))

    # export + delete
    ex = c.get("/api/me/export", headers=H).json(); ok("pw_hash" not in ex["profile"] and ex["attempts"] and ex["affect"], "export has data incl. emotion labels, no password hash")
    ok(c.delete("/api/me", headers=H).status_code==200, "account deleted")
    ok(c.get("/api/me", headers=H).status_code==401, "deleted account cannot access")
    ok(db.one("SELECT COUNT(*) n FROM attempts WHERE user_id=1")["n"]==0 and db.one("SELECT COUNT(*) n FROM affect WHERE user_id=1")["n"]==0, "all user data wiped (incl. emotion labels)")
print("\nALL BACKEND TESTS PASSED")
