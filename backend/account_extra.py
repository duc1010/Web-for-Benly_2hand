"""Token-based email verification and password recovery. Never reveal account existence."""
import os,secrets
from uuid import uuid4
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import BaseModel,Field
from backend.commerce import account,auth_limit,digest,password_hash,same_origin
from backend.db import connect
from backend.mailer import enqueue,mail_ready

router=APIRouter(prefix="/api/v4",dependencies=[Depends(same_origin)])
class EmailInput(BaseModel):
    email:str=Field(min_length=5,max_length=254)
class TokenInput(BaseModel):
    token:str=Field(min_length=20,max_length=128)
class ResetInput(TokenInput):
    password:str=Field(min_length=10,max_length=128)
def issue_token(c,cid,email,purpose):
    if not mail_ready():return
    # Only one live token for each purpose. Lock account before token rows in all writers.
    c.execute("SELECT id FROM customer_accounts WHERE id=%s FOR UPDATE",(cid,))
    c.execute("UPDATE account_tokens SET used_at=now() WHERE customer_id=%s AND purpose=%s AND used_at IS NULL",(cid,purpose))
    token=secrets.token_urlsafe(32);key=purpose+":"+str(uuid4())
    c.execute("INSERT INTO account_tokens(token_hash,customer_id,purpose,expires_at) VALUES(%s,%s,%s,now()+interval '15 minutes')",(digest(token),cid,purpose))
    link=os.environ["BENLY_PUBLIC_URL"].rstrip("/")+"/#"+purpose+"-email="+token
    enqueue(c,key,email,"BENLY - Xác thực email" if purpose=="verify" else "BENLY - Đặt lại mật khẩu","Mở liên kết trong 15 phút: "+link+"\nNếu bạn không yêu cầu, hãy bỏ qua email.")
def token_account(c,token,purpose):
    key=digest(token)
    t=c.execute("SELECT customer_id FROM account_tokens WHERE token_hash=%s AND purpose=%s",(key,purpose)).fetchone()
    if not t:raise HTTPException(400,"Liên kết đã hết hạn hoặc không hợp lệ")
    c.execute("SELECT id FROM customer_accounts WHERE id=%s FOR UPDATE",(t["customer_id"],))
    row=c.execute("UPDATE account_tokens SET used_at=now() WHERE token_hash=%s AND purpose=%s AND used_at IS NULL AND expires_at>now() RETURNING customer_id",(key,purpose)).fetchone()
    if not row:raise HTTPException(400,"Liên kết đã hết hạn hoặc không hợp lệ")
    return row["customer_id"]
@router.post("/account/verify/request")
def verify_request(request:Request,user=Depends(account)):
    auth_limit(request,"verify",5)
    if not mail_ready():raise HTTPException(503,"Gửi email chưa được cấu hình")
    with connect() as c:issue_token(c,user["id"],user["email"],"verify")
    return {"ok":True}
@router.post("/account/verify")
def verify(data:TokenInput,request:Request):
    auth_limit(request,"verify-token",12)
    with connect() as c:
        cid=token_account(c,data.token,"verify")
        c.execute("UPDATE customer_accounts SET email_verified_at=COALESCE(email_verified_at,now()) WHERE id=%s",(cid,))
    return {"ok":True}
@router.post("/account/reset/request")
def reset_request(data:EmailInput,request:Request):
    auth_limit(request,"reset-request",5)
    if not mail_ready():raise HTTPException(503,"Gửi email chưa được cấu hình")
    with connect() as c:
        row=c.execute("SELECT id,email FROM customer_accounts WHERE email=%s",(data.email.strip().lower(),)).fetchone()
        if row:issue_token(c,row["id"],row["email"],"reset")
    return {"ok":True}
@router.post("/account/reset")
def reset(data:ResetInput,request:Request):
    auth_limit(request,"reset-token",10)
    salt=secrets.token_hex(16);hashed=password_hash(data.password,salt)
    with connect() as c:
        cid=token_account(c,data.token,"reset")
        c.execute("UPDATE customer_accounts SET password_hash=%s,salt=%s,email_verified_at=COALESCE(email_verified_at,now()) WHERE id=%s",(hashed,salt,cid))
        c.execute("DELETE FROM customer_sessions WHERE customer_id=%s",(cid,))
    return {"ok":True}
