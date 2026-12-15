"""Isolated shared contact mail. No trading, database, wallet or signing access."""
import asyncio
import hmac
import json
import logging
import os
import re
import smtplib
import ssl
import threading
import time
import httpx
from collections import deque
from email.message import EmailMessage

from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from .auth import verify_privy_bearer
from .support_outbox import enqueue

TOPICS = {"general", "support", "business", "security"}
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", re.ASCII)
_guard = threading.Lock()
_attempts = deque()
_seen = {}
MAX_BODY = 20000
logger = logging.getLogger('uvicorn.error')

def valid_email(value):
    return isinstance(value, str) and len(value) <= 254 and EMAIL.fullmatch(value) is not None

def config():
    address = os.getenv("SHARED_SUPPORT_EMAIL", "")
    transport = os.getenv("SHARED_SUPPORT_TRANSPORT", "smtp")
    if transport == "smtp":
        secret = os.getenv("SHARED_SUPPORT_SMTP_PASS", "")
    elif transport == "resend":
        secret = os.getenv("RESEND_API_KEY", "")
        if not secret.startswith("re_"):
            return None
    else:
        return None
    if os.getenv("SHARED_SUPPORT_ENABLED") != "true" or not valid_email(address) or not secret:
        return None
    return address, secret

def validate(data):
    if not isinstance(data, dict) or set(data) != {"name", "email", "topic", "message", "request_id"}:
        raise HTTPException(400, "Invalid support request")
    if any(not isinstance(v, str) for v in data.values()):
        raise HTTPException(400, "Invalid support request")
    name, reply, topic, message, rid = (data[k] for k in ("name","email","topic","message","request_id"))
    if not name.strip() or len(name)>120 or any(ord(c)<32 or ord(c)==127 for c in name) or not valid_email(reply) or topic not in TOPICS or not 10<=len(message.strip())<=4000 or len(message)>4000 or any((ord(c)<32 and c not in "\n\r\t") or ord(c)==127 for c in message) or not re.fullmatch(r"[a-f0-9]{48}", rid):
        raise HTTPException(400, "Invalid support request")
    return name.strip(), reply, topic, message.strip(), rid

async def read_json(request, max_body=MAX_BODY):
    if request.headers.get("content-type","").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "JSON required")
    body = bytearray()
    async for chunk in request.stream():
        if len(body)+len(chunk)>max_body:
            raise HTTPException(413, "Support request too large")
        body.extend(chunk)
    try:
        return json.loads(body)
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(400, "Invalid support request") from None

async def read_request(request):
    return validate(await read_json(request))

def reserve(project, identity, rid, now=None):
    now = time.monotonic() if now is None else now
    key = (project, rid)
    with _guard:
        while _attempts and now-_attempts[0][0]>=86400:
            _attempts.popleft()
        for k, ts in list(_seen.items()):
            if now-ts>=86400:
                del _seen[k]
        if key in _seen:
            raise HTTPException(409, "Request already attempted")
        if len(_attempts)>=60 or sum(1 for ts, p, _ in _attempts if p==project and now-ts<60)>=5 or sum(1 for ts, p, i in _attempts if p==project and i==identity and now-ts<3600)>= (30 if project in {"NEXUS QUANTUM", "NEXUS ANALYT"} else 5):
            raise HTTPException(429, "Support rate limit")
        _seen[key]=now
        _attempts.append((now,project,identity))

def send_resend(api_key, project, recipient, subject, text, reply, rid):
    payload = {
        "from": f"{project} <contact@notify.nexus-quantum.com>",
        "to": [recipient],
        "subject": subject,
        "text": text,
    }
    if reply:
        payload["reply_to"] = reply
    response = httpx.post(
        "https://api.resend.com/emails", json=payload,
        headers={"Authorization": "Bearer " + api_key,
                 "Idempotency-Key": project.lower().replace(" ", "-") + "/" + rid},
        timeout=12.0, follow_redirects=False, trust_env=False,
    )
    if not response.is_success:
        error = RuntimeError(f"Resend rejected request ({response.status_code})")
        error.status_code = response.status_code
        raise error
    result = response.json()
    if not isinstance(result, dict) or not isinstance(result.get("id"), str) or not result["id"]:
        raise RuntimeError("Resend acceptance not confirmed")
    return result["id"]

def send_mail(settings, project, data):
    address,password=settings
    name,reply,topic,message,rid=data
    mail=EmailMessage()
    mail["From"]=address
    mail["To"]=address
    mail["Reply-To"]=reply
    mail["Subject"]=f"[{project}] {topic.title()} - {rid[:12]}"
    mail.set_content(f"Project: {project}\nName: {name}\nReply address: {reply}\nCategory: {topic}\nRequest: {rid}\n\n{message}")
    transport = os.getenv("SHARED_SUPPORT_TRANSPORT", "smtp")
    if transport == "resend":
        send_resend(password, project, address, str(mail["Subject"]), mail.get_content(), reply, rid)
        return
    if transport != "smtp":
        raise RuntimeError("Unknown mail transport")
    context=ssl.create_default_context()
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    with smtplib.SMTP("asmtp.mail.hostpoint.ch",587,timeout=12) as smtp:
        smtp.ehlo()
        smtp.starttls(context=context)
        smtp.ehlo()
        smtp.login(address,password)
        refused=smtp.send_message(mail,from_addr=address,to_addrs=[address])
        if refused:
            raise RuntimeError("SMTP refused recipient")

async def queue_message(project, recipient, subject, body, reply, rid):
    try:
        await asyncio.to_thread(enqueue,project,recipient,subject,body,reply,rid)
    except Exception as exc:
        logger.warning("Support storage failure project=%s type=%s",project,type(exc).__name__)
        raise HTTPException(503,"Support storage unavailable") from None

async def deliver(request, project, identity):
    if os.getenv("SHARED_SUPPORT_TRANSPORT") == "resend":
        address = os.getenv("SHARED_SUPPORT_EMAIL", "")
        if os.getenv("SHARED_SUPPORT_ENABLED") != "true" or not valid_email(address):
            raise HTTPException(503, "Support sending unavailable")
        name,reply,topic,message,rid = await read_request(request)
        subject = f"[{project}] {topic.title()} - {rid[:12]}"
        body = f"Project: {project}\nName: {name}\nReply address: {reply}\nCategory: {topic}\nRequest: {rid}\n\n{message}\n"
        await queue_message(project,address,subject,body,reply,rid)
        return JSONResponse({"ok":True},headers={"Cache-Control":"no-store"})
    settings=config()
    if not settings:
        raise HTTPException(503, "Support sending unavailable")
    data=await read_request(request)
    reserve(project,identity,data[-1])
    try:
        await asyncio.to_thread(send_mail,settings,project,data)
    except Exception as exc:
        # Never log the SMTP response string, addresses, credentials or request content.
        code = getattr(exc, "smtp_code", None)
        error_number = getattr(exc, "errno", None)
        logger.warning("Support delivery failure project=%s type=%s smtp_code=%s errno=%s",
                       project, type(exc).__name__,
                       code if isinstance(code, int) else "-",
                       error_number if isinstance(error_number, int) else "-")
        raise HTTPException(502, "Support delivery not confirmed") from None
    return JSONResponse({"ok":True},headers={"Cache-Control":"no-store"})

async def mininex_contact(request: Request):
    identity=verify_privy_bearer(request.headers.get("authorization"))["user_id"]
    return await deliver(request,"MININEX",identity)

async def quantum_contact(request: Request):
    key=os.getenv("QUANTUM_SUPPORT_RELAY_KEY","")
    header=request.headers.get("authorization","")
    if len(key)!=64 or not re.fullmatch(r"[a-f0-9]{64}",key) or not hmac.compare_digest(header.encode("utf-8"),("Bearer "+key).encode("ascii")):
        raise HTTPException(403,"Forbidden")
    return await deliver(request,"NEXUS QUANTUM","quantum-relay")

async def analyt_contact(request: Request):
    key = os.getenv("NEXUS_ANALYT_SUPPORT_RELAY_KEY", "")
    header = request.headers.get("authorization", "")
    if not re.fullmatch(r"[a-f0-9]{64}", key) or not hmac.compare_digest(header.encode("utf-8"), ("Bearer " + key).encode("ascii")):
        raise HTTPException(403, "Forbidden")
    api_key = os.getenv("RESEND_API_KEY", "")
    recipient = os.getenv("NEXUS_ANALYT_SUPPORT_EMAIL", "support@nexus-analyt.com")
    if os.getenv("SHARED_SUPPORT_ENABLED") != "true" or os.getenv("SHARED_SUPPORT_TRANSPORT") != "resend" or not valid_email(recipient):
        raise HTTPException(503, "Support sending unavailable")
    data = await read_json(request, 65536)
    if not isinstance(data, dict) or set(data) != {"ticket_id", "to", "subject", "text", "reply_to"} or any(not isinstance(v, str) for v in data.values()):
        raise HTTPException(400, "Invalid support request")
    rid, to, subject, body, reply = (data[k] for k in ("ticket_id", "to", "subject", "text", "reply_to"))
    if to.lower() != recipient.lower() or not re.fullmatch(r"SUP-[A-F0-9]{10}", rid) or not 1 <= len(subject) <= 300 or any(ord(c) < 32 or ord(c) == 127 for c in subject) or not 1 <= len(body) <= 12000 or (reply and not valid_email(reply)):
        raise HTTPException(400, "Invalid support request")
    await queue_message("NEXUS ANALYT", recipient, "[NEXUS ANALYT] " + subject, body, reply, rid)
    return JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})

def register_support_routes(app):
    app.add_api_route("/api/support/contact",mininex_contact,methods=["POST"],include_in_schema=False)
    app.add_api_route("/internal/support/quantum",quantum_contact,methods=["POST"],include_in_schema=False)

    app.add_api_route("/internal/support/analyt",analyt_contact,methods=["POST"],include_in_schema=False)
