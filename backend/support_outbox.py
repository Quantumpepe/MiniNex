"""Durable, isolated PostgreSQL outbox for Resend support messages."""
import asyncio
import logging
import os
import psycopg

log = logging.getLogger("uvicorn.error")
DELAYS = (60, 300, 900, 1800, 3600)
LOCK = 682019225
DDL = """CREATE TABLE IF NOT EXISTS support_outbox (
 project text NOT NULL, request_id text NOT NULL,
 recipient text NOT NULL, subject text NOT NULL, body text NOT NULL, reply_to text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 next_attempt timestamptz NOT NULL DEFAULT now(),
 attempts integer NOT NULL DEFAULT 0,
 sent_at timestamptz, provider_id text,
 PRIMARY KEY (project, request_id)
)"""
PAUSE_DDL = """CREATE TABLE IF NOT EXISTS support_outbox_pause (
 singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
 until_at timestamptz NOT NULL
)"""

def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5,
                           options="-c statement_timeout=5000 -c lock_timeout=3000")

def enqueue(project, recipient, subject, body, reply, rid):
    with connect() as conn:
        conn.execute(DDL)
        conn.execute("""INSERT INTO support_outbox
          (project, request_id, recipient, subject, body, reply_to)
          VALUES (%s,%s,%s,%s,%s,%s)
          ON CONFLICT (project, request_id) DO NOTHING""",
          (project,rid,recipient,subject,body,reply))

def retry_delay(attempts, status=None):
    return 3600 if status == 429 else DELAYS[min(attempts, len(DELAYS)-1)]

def process_one():
    from .support_mail import send_resend
    key = os.getenv("RESEND_API_KEY", "")
    if os.getenv("SHARED_SUPPORT_ENABLED") != "true" or os.getenv("SHARED_SUPPORT_TRANSPORT") != "resend" or not key.startswith("re_"):
        return False
    # Session lock prevents concurrent sends across workers and deployments.
    with connect() as conn:
        conn.execute(DDL)
        conn.execute(PAUSE_DDL)
        conn.commit()
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (LOCK,)).fetchone()[0]:
            return False
        try:
            # Keep only deduplication metadata after delivery, purge after 30 days.
            conn.execute("DELETE FROM support_outbox WHERE sent_at < now() - interval '30 days'")
            # A provider quota failure pauses every pending message, including new arrivals.
            if conn.execute("SELECT 1 FROM support_outbox_pause WHERE until_at > now()").fetchone():
                return False
            row = conn.execute("""SELECT project, request_id, recipient, subject, body, reply_to, attempts
                FROM support_outbox WHERE sent_at IS NULL AND next_attempt <= now()
                ORDER BY next_attempt, created_at LIMIT 1""").fetchone()
            conn.commit()
            if not row:
                return False
            project,rid,recipient,subject,body,reply,attempts = row
            try:
                provider_id = send_resend(key,project,recipient,subject,body,reply,rid)
            except Exception as exc:
                status = getattr(exc,"status_code",None)
                delay = retry_delay(attempts,status)
                conn.execute("""UPDATE support_outbox SET attempts=attempts+1,
                    next_attempt=now()+%s*interval '1 second'
                    WHERE project=%s AND request_id=%s""",(delay,project,rid))
                if status == 429:
                    conn.execute("""INSERT INTO support_outbox_pause(singleton,until_at)
                        VALUES(true,now()+interval '1 hour') ON CONFLICT(singleton)
                        DO UPDATE SET until_at=EXCLUDED.until_at""")
                    conn.execute("""UPDATE support_outbox SET next_attempt=GREATEST(next_attempt,now()+interval '1 hour')
                        WHERE sent_at IS NULL""")
                conn.commit()
                log.warning("Support outbox retry project=%s type=%s",project,type(exc).__name__)
                return False
            conn.execute("""UPDATE support_outbox SET sent_at=now(),provider_id=%s,
                recipient='',subject='',body='',reply_to=''
                WHERE project=%s AND request_id=%s""",(provider_id,project,rid))
            conn.commit()
            return True
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)",(LOCK,))

async def worker():
    while True:
        try:
            await asyncio.to_thread(process_one)
        except Exception as exc:
            log.warning("Support outbox unavailable type=%s",type(exc).__name__)
        await asyncio.sleep(2)
