from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend import support_mail as mail

def test_shared_mail_routes_and_labels(monkeypatch):
    app=FastAPI()
    mail.register_support_routes(app)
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
    with patch.object(mail.smtplib,"SMTP") as smtp:
        smtp.return_value.__enter__.return_value.send_message.return_value={}
        mail.send_mail(("support@example.com","mock-only"),"MININEX",data)
        smtp.assert_called_once_with("asmtp.mail.hostpoint.ch",587,timeout=12)
        session=smtp.return_value.__enter__.return_value
        assert [c[0] for c in session.method_calls]==["ehlo","starttls","ehlo","login","send_message"]
        assert session.starttls.call_args.kwargs["context"].minimum_version==mail.ssl.TLSVersion.TLSv1_2
        call=session.send_message.call_args
        assert call.args[0]["Subject"].startswith("[MININEX]")
        assert call.args[0]["Reply-To"]=="visitor@example.net"
        assert call.kwargs["to_addrs"]==["support@example.com"]
        assert "Project: MININEX" in call.args[0].get_content()


def test_starttls_failure_never_sends_credentials_or_mail():
    import pytest
    data=mail.validate({"name":"Example","email":"visitor@example.net","topic":"support","message":"Example message","request_id":"d"*48})
    with patch.object(mail.smtplib,"SMTP") as smtp:
        session=smtp.return_value.__enter__.return_value
        session.starttls.side_effect=mail.smtplib.SMTPNotSupportedError("STARTTLS required")
        with pytest.raises(mail.smtplib.SMTPNotSupportedError):
            mail.send_mail(("support@example.com","mock-only"),"NEXUS QUANTUM",data)
        session.login.assert_not_called()
        session.send_message.assert_not_called()


def test_resend_transport_preserves_fixed_recipient_and_reply(monkeypatch):
    monkeypatch.setenv("SHARED_SUPPORT_TRANSPORT", "resend")
    monkeypatch.setenv("SHARED_SUPPORT_ENABLED", "true")
    monkeypatch.setenv("SHARED_SUPPORT_EMAIL", "support@example.com")
    monkeypatch.setenv("RESEND_API_KEY", "re_mock")
    data=mail.validate({"name":"Example","email":"visitor@example.net","topic":"support","message":"Example message","request_id":"e"*48})
    with patch.object(mail.httpx, "post") as post, patch.object(mail.smtplib, "SMTP") as smtp:
        post.return_value.is_success=True
        post.return_value.json.return_value={"id":"test-id"}
        mail.send_mail(mail.config(), "NEXUS QUANTUM", data)
        args, kwargs = post.call_args
        assert args == ("https://api.resend.com/emails",)
        assert kwargs["follow_redirects"] is False
        assert kwargs["json"]["to"] == ["support@example.com"]
        assert kwargs["json"]["reply_to"] == "visitor@example.net"
        assert kwargs["json"]["from"] == "NEXUS QUANTUM <contact@notify.nexus-quantum.com>"
        assert kwargs["json"]["subject"].startswith("[NEXUS QUANTUM]")
        assert kwargs["headers"]["Idempotency-Key"] == "nexus-quantum/" + "e"*48
        smtp.assert_not_called()


def test_resend_failure_never_falls_back_to_smtp(monkeypatch):
    import pytest
    monkeypatch.setenv("SHARED_SUPPORT_TRANSPORT", "resend")
    data=mail.validate({"name":"Example","email":"visitor@example.net","topic":"support","message":"Example message","request_id":"f"*48})
    with patch.object(mail.httpx, "post") as post, patch.object(mail.smtplib, "SMTP") as smtp:
        post.return_value.is_success=False
        post.return_value.status_code=403
        with pytest.raises(RuntimeError):
            mail.send_mail(("support@example.com","re_mock"),"MININEX",data)
        smtp.assert_not_called()
    monkeypatch.setenv("SHARED_SUPPORT_ENABLED", "true")
    monkeypatch.setenv("SHARED_SUPPORT_EMAIL", "support@example.com")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.setenv("SHARED_SUPPORT_SMTP_PASS", "mock-only")
    assert mail.config() is None


def test_analyt_relay_auth_fixed_destination_and_duplicate(monkeypatch):
    app=FastAPI()
    mail.register_support_routes(app)
    client=TestClient(app)
    monkeypatch.setattr(mail,"_attempts",mail.deque())
    monkeypatch.setattr(mail,"_seen",{})
    monkeypatch.setenv("SHARED_SUPPORT_ENABLED","true")
    monkeypatch.setenv("SHARED_SUPPORT_TRANSPORT","resend")
    monkeypatch.setenv("RESEND_API_KEY","re_mock")
    monkeypatch.setenv("NEXUS_ANALYT_SUPPORT_RELAY_KEY","d"*64)
    monkeypatch.setenv("NEXUS_ANALYT_SUPPORT_EMAIL","support@example.com")
    payload={"ticket_id":"SUP-0123456789","to":"support@example.com","subject":"Support request","text":"Example ticket","reply_to":"visitor@example.net"}
    headers={"Authorization":"Bearer "+"d"*64}
    with patch.object(mail,"enqueue") as sender:
        assert client.post("/internal/support/analyt",json=payload).status_code==403
        assert client.post("/internal/support/analyt",json={**payload,"to":"external@example.net"},headers=headers).status_code==400
        assert client.post("/internal/support/analyt",json=payload,headers=headers).json()=={"ok":True}
        assert sender.call_args.args==("NEXUS ANALYT","support@example.com","[NEXUS ANALYT] Support request","Example ticket","visitor@example.net","SUP-0123456789")
        assert client.post("/internal/support/analyt",json=payload,headers=headers).status_code==200
        assert sender.call_count==2


def test_resend_queues_without_provider_key(monkeypatch):
    app=FastAPI()
    mail.register_support_routes(app)
    client=TestClient(app)
    monkeypatch.setenv("SHARED_SUPPORT_ENABLED","true")
    monkeypatch.setenv("SHARED_SUPPORT_TRANSPORT","resend")
    monkeypatch.setenv("SHARED_SUPPORT_EMAIL","support@example.com")
    monkeypatch.delenv("RESEND_API_KEY",raising=False)
    monkeypatch.setenv("QUANTUM_SUPPORT_RELAY_KEY","a"*64)
    payload={"name":"Test","email":"visitor@example.net","topic":"support","message":"Example message","request_id":"b"*48}
    headers={"Authorization":"Bearer "+"a"*64}
    with patch.object(mail,"enqueue") as queue, patch.object(mail,"send_resend") as sender:
        assert client.post("/internal/support/quantum",json=payload,headers=headers).json()=={"ok":True}
        assert queue.call_args.args[0:2]==("NEXUS QUANTUM","support@example.com")
        sender.assert_not_called()
        queue.side_effect=RuntimeError("database unavailable")
        assert client.post("/internal/support/quantum",json=payload,headers=headers).status_code==503

def test_retry_delays():
    from backend.support_outbox import retry_delay
    assert [retry_delay(i) for i in range(7)]==[60,300,900,1800,3600,3600,3600]
    assert retry_delay(0,429)==3600
