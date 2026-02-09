from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi import Depends, HTTPException
from jwt import PyJWTError
import jwt
from fastapi.responses import JSONResponse
from typing import Dict, Any
from configurations.config import config

security = HTTPBearer()

def jwt_authenticate(credentials: HTTPAuthorizationCredentials = Depends(security)) -> Dict[str, Any]:
    """
    Authenticate JWT token and return user information.
    
    Returns:
        Dict containing user_id and email from the JWT payload
    """
    # Use the same secret key and algorithm as token creation
    secret_key = config.JWT_SECRET_KEY or "your-secret-key-change-this-in-production"
    algorithm = config.JWT_ALGORITHM or "HS256"
    token = credentials.credentials
    try:
        payload = jwt.decode(token, secret_key, algorithms=[algorithm])
        return {
            "user_id": payload.get("user_id"),
            "email": payload.get("email")
        }
    except PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid Token")