from datetime import datetime, timedelta, timezone
from jose import jwt, JWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.core.config import settings
from app.database import get_db
from app.models import Organization

pwd = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
oauth = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
def hash_password(password): return pwd.hash(password)
def verify_password(password, hashed): return pwd.verify(password, hashed)
def token_for(org): return jwt.encode({"sub": str(org.id), "exp": datetime.now(timezone.utc)+timedelta(hours=24)}, settings.secret_key, algorithm="HS256")
def current_user(token: str = Depends(oauth), db: Session = Depends(get_db)):
    try: oid = int(jwt.decode(token, settings.secret_key, algorithms=["HS256"]).get("sub"))
    except (JWTError, TypeError, ValueError): raise HTTPException(401, "Invalid or expired token")
    user = db.get(Organization, oid)
    if not user: raise HTTPException(401, "Account not found")
    return user
def roles(*allowed):
    def check(user=Depends(current_user)):
        if user.organization_type not in allowed: raise HTTPException(403, "Insufficient permissions")
        return user
    return check
