"""
Password hashing and JWT token utilities for user authentication
"""
import hashlib
import secrets
import jwt
from datetime import datetime, timedelta
from typing import Optional, Dict
from configurations.config import config

def hash_password(password: str) -> str:
    """
    Hash a password using SHA-256 with a salt
    
    Args:
        password: Plain text password
        
    Returns:
        str: Hashed password with salt (format: salt:hash)
    """
    # Generate a random salt
    salt = secrets.token_hex(32)
    
    # Create hash with salt
    password_hash = hashlib.sha256((salt + password).encode()).hexdigest()
    
    # Return salt:hash format
    return f"{salt}:{password_hash}"

def verify_password(password: str, hashed_password: str) -> bool:
    """
    Verify a password against a hashed password
    
    Args:
        password: Plain text password to verify
        hashed_password: Hashed password (format: salt:hash)
        
    Returns:
        bool: True if password matches, False otherwise
    """
    try:
        # Split salt and hash
        salt, password_hash = hashed_password.split(":")
        
        # Hash the provided password with the same salt
        test_hash = hashlib.sha256((salt + password).encode()).hexdigest()
        
        # Compare hashes
        return test_hash == password_hash
    except:
        return False

def generate_token() -> str:
    """
    Generate a random token for authentication (legacy)
    
    Returns:
        str: Random token
    """
    return secrets.token_urlsafe(32)

def create_access_token(data: Dict, expires_delta: Optional[timedelta] = None) -> str:
    """
    Create a JWT access token
    
    Args:
        data: Dictionary containing user data to encode in token
        expires_delta: Optional expiration time delta (default: 24 hours)
        
    Returns:
        str: Encoded JWT token
    """
    to_encode = data.copy()
    
    # Set expiration time (default: 24 hours)
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(hours=24)
    
    to_encode.update({"exp": expire})
    
    # Get JWT secret and algorithm from config
    secret_key = config.JWT_SECRET_KEY or "your-secret-key-change-this-in-production"
    algorithm = config.JWT_ALGORITHM or "HS256"
    
    # Encode the token
    encoded_jwt = jwt.encode(to_encode, secret_key, algorithm=algorithm)
    
    return encoded_jwt

def verify_token(token: str) -> Optional[Dict]:
    """
    Verify and decode a JWT token
    
    Args:
        token: JWT token string to verify
        
    Returns:
        dict: Decoded token data if valid, None if invalid
    """
    try:
        # Get JWT secret and algorithm from config
        secret_key = config.JWT_SECRET_KEY or "your-secret-key-change-this-in-production"
        algorithm = config.JWT_ALGORITHM or "HS256"
        
        # Decode the token
        payload = jwt.decode(token, secret_key, algorithms=[algorithm])
        return payload
    except jwt.ExpiredSignatureError:
        # Token has expired
        return None
    except jwt.JWTError:
        # Invalid token
        return None

def create_refresh_token(data: Dict) -> str:
    """
    Create a JWT refresh token (expires in 7 days)
    
    Args:
        data: Dictionary containing user data to encode in token
        
    Returns:
        str: Encoded JWT refresh token
    """
    return create_access_token(data, expires_delta=timedelta(days=7))

