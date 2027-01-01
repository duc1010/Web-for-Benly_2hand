"""SMTP outbox. No mail is sent until the operator explicitly configures SMTP."""
import os, ssl, smtplib, logging
from email.message import EmailMessage
from backend.db import connect
log=logging.getLogger("benly.mail")

def mail_ready():
    return bool(os.getenv("BENLY_SMTP_HOST") and os.getenv("BENLY_SMTP_FROM") and os.getenv("BENLY_PUBLIC_URL"))

def enqueue(c,key,recipient,subject,body):
    if mail_ready():
        c.execute("INSERT INTO mail_outbox(dedupe_key,recipient,subject,body) VALUES(%s,%s,%s,%s) ON CONFLICT(dedupe_key) DO NOTHING",(key,recipient,subject,body))

def order_mail(c,order_id,kind):
    row=c.execute("""SELECT o.id,o.amount,o.tracking_code,o.shipment_status,a.email FROM orders o JOIN customer_accounts a ON a.id=o.customer_id WHERE o.id=%s AND a.email_verified_at IS NOT NULL""",(order_id,)).fetchone()
    if not row:return
    link=os.getenv("BENLY_PUBLIC_URL","").rstrip("/")+"/?payment="+str(order_id)+"#home"
    if kind=="paid":
        subject="BENLY - Đã xác nhận thanh toán"
        body=f"Đơn {order_id} đã thanh toán {row['amount']:,} VND. Xem chi tiết: {link}"
    elif kind=="shipment":
        subject="BENLY - Mã vận đơn"
        body=f"Đơn {order_id} có mã vận đơn GHN {row['tracking_code']}. Xem chi tiết: {link}"
    else:return
    enqueue(c,kind+":"+str(order_id),row["email"],subject,body)

def send_mail(row):
    msg=EmailMessage();msg["From"]=os.environ["BENLY_SMTP_FROM"];msg["To"]=row["recipient"];msg["Subject"]=row["subject"];msg.set_content(row["body"])
    host=os.environ["BENLY_SMTP_HOST"]
    mode=os.getenv("BENLY_SMTP_SECURITY","starttls")
    context=ssl.create_default_context()
    port=int(os.getenv("BENLY_SMTP_PORT","465" if mode=="ssl" else "587"))
    if mode not in ("ssl","starttls"): raise ValueError("SMTP must use TLS")
    server=smtplib.SMTP_SSL(host,port,timeout=10,context=context) if mode=="ssl" else smtplib.SMTP(host,port,timeout=10)
    with server:
        if mode=="starttls": server.starttls(context=context)
        if os.getenv("BENLY_SMTP_USER"):server.login(os.environ["BENLY_SMTP_USER"],os.environ["BENLY_SMTP_PASSWORD"])
        server.send_message(msg)

def mail_tick():
    if not mail_ready():return
    with connect() as c:
        # Expired verification/reset messages are never sent; erase their token.
        c.execute("UPDATE mail_outbox SET sent_at=now(),body='',last_error='expired' WHERE sent_at IS NULL AND (dedupe_key LIKE 'verify:%' OR dedupe_key LIKE 'reset:%') AND created_at<now()-interval '15 minutes'")
        rows=c.execute("SELECT id FROM mail_outbox WHERE sent_at IS NULL AND next_attempt_at<=now() AND attempts<8 ORDER BY id LIMIT 10").fetchall()
    for row in rows:
        with connect() as c:
            msg=c.execute("SELECT * FROM mail_outbox WHERE id=%s AND sent_at IS NULL FOR UPDATE SKIP LOCKED",(row["id"],)).fetchone()
            if not msg:continue
            try:
                send_mail(msg)
                c.execute("UPDATE mail_outbox SET sent_at=now(),body='',last_error=NULL WHERE id=%s",(msg["id"],))
            except Exception:
                c.execute("UPDATE mail_outbox SET attempts=attempts+1,next_attempt_at=now()+interval '5 minutes',last_error='SMTP delivery failed' WHERE id=%s",(msg["id"],))
                log.warning("Mail delivery failed for message %s",msg["id"])
