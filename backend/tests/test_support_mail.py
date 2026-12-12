import importlib
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend import support_mail as mail

def test_shared_mail_routes_and_labels(monkeypatch):
    app=FastAPI()
    app.include_router(mail.router)
    client=TestClient(app)
    monkeypatch.setattr(mail,"_attempts",mail.deque())
    monkeypatch.setattr(mail,"_seen",{})
    monkeypatch.setenv("SHARED_SUPPORT_ENABLED","true")
    monkeypatch.setenv("SHARED_SUPPORT_EMAIL","support@example.com")
    monkeypatch.setenv("SHARED_SUPPORT_SMTP_PASS","mock-only")
    monkeypatch.setenv("QUANTUM_SUPPORT_RELAY_KEY","a"*64)
    payload={"name":"Test","email":"visitor@example.net","topic":"support","message":"Example message","request_id":"b"*48}
    with patch.object(mail,"send_mail") as sender, patch.object(mail,"verify_privy_bearer",return_value={"user_id":"did:privy:test"}):
        assert client.post("/internal/support/quantum",json=payload).status_code==403
        headers={"Authorization":"Bearer "+"a"*64}
        assert client.post("/internal/support/quantum",json={**payload,"project":"MININEX"},headers=headers).status_code==400
        assert client.post("/internal/support/quantum",json=payload,headers=headers).json()=={"ok":True}
        assert sender.call_args.args[1]=="NEXUS QUANTUM"
        assert client.post("/internal/support/quantum",json=payload,headers=headers).status_code==409
        assert client.post("/api/support/contact",json=payload).json()=={"ok":True}
        assert sender.call_args.args[1]=="MININEX"
        assert sender.call_args.args[0][0]=="support@example.com"
        assert sender.call_count==2

def test_fixed_recipient_and_project_subject():
    data=mail.validate({"name":"Example","email":"visitor@example.net","topic":"support","message":"Example message","request_id":"c"*48})
    with patch.object(mail.smtplib,"SMTP_SSL") as smtp:
        smtp.return_value.__enter__.return_value.send_message.return_value={}
        mail.send_mail(("support@example.com","mock-only"),"MININEX",data)
        call=smtp.return_value.__enter__.return_value.send_message.call_args
        assert call.args[0]["Subject"].startswith("[MININEX]")
        assert call.args[0]["Reply-To"]=="visitor@example.net"
        assert call.kwargs["to_addrs"]==["support@example.com"]
        assert "Project: MININEX" in call.args[0].get_content()
