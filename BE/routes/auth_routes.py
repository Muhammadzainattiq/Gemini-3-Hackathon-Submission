from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from sqlmodel import Session, select
from models.database_models import User
from configurations.postgres_db import get_db
from utils.password_utils import hash_password, verify_password, create_access_token, create_refresh_token, verify_token
from utils.jwt_auth import jwt_authenticate
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])

# Pydantic models for API requests/responses
class SignupRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, description="Full name")
    email: EmailStr = Field(..., description="Email address")
    password: str = Field(..., min_length=6, description="Password (minimum 6 characters)")
    native_language: str = Field(..., min_length=2, max_length=50, description="Native language (e.g., English, Spanish, French)")

class LoginRequest(BaseModel):
    email: EmailStr = Field(..., description="Email address")
    password: str = Field(..., description="Password")

class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(..., description="Refresh token")

class VerifyTokenRequest(BaseModel):
    access_token: str = Field(..., description="Access token to verify")

class AuthResponse(BaseModel):
    success: bool
    message: str
    user_id: str = None
    access_token: str = None
    refresh_token: str = None
    token_type: str = "bearer"
    user: dict = None

class UserResponse(BaseModel):
    id: str
    name: str
    email: str
    native_language: str
    created_at: str

class UpdateUserProfileRequest(BaseModel):
    name: str = Field(None, min_length=2, max_length=100, description="Full name")
    native_language: str = Field(None, min_length=2, max_length=50, description="Native language (e.g., English, Spanish, French)")

class UpdateUserProfileResponse(BaseModel):
    success: bool
    message: str
    user: dict


@auth_router.post("/signup", response_model=AuthResponse)
async def signup(request: SignupRequest, db: Session = Depends(get_db)):
    """
    Register a new user
    
    This endpoint creates a new user account with email, name, and password.
    """
    try:
        # Check if email already exists
        existing_user = db.exec(select(User).where(User.email == request.email)).first()
        if existing_user:
            raise HTTPException(
                status_code=400, 
                detail="Email already registered"
            )
        
        # Hash password
        password_hash = hash_password(request.password)
        
        # Create new user
        new_user = User(
            name=request.name,
            email=request.email,
            native_language=request.native_language,
            password_hash=password_hash,
            is_active=True
        )
        
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        
        # Generate JWT tokens
        token_data = {
            "user_id": str(new_user.id),
            "email": new_user.email,
            "sub": new_user.email  # Subject claim
        }
        access_token = create_access_token(token_data)
        refresh_token = create_refresh_token(token_data)
        
        logger.info(f"New user registered: {new_user.email}")
        
        return AuthResponse(
            success=True,
            message="User registered successfully",
            user_id=str(new_user.id),
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            user={
                "id": str(new_user.id),
                "name": new_user.name,
                "email": new_user.email,
                "native_language": new_user.native_language,
                "created_at": new_user.created_at.isoformat() if new_user.created_at else ""
            }
        )
        
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error during signup: {e}")
        raise HTTPException(status_code=500, detail="Internal server error during signup")

@auth_router.post("/login", response_model=AuthResponse)
async def login(request: LoginRequest, db: Session = Depends(get_db)):
    """
    Login user
    
    This endpoint authenticates a user with email and password.
    Returns user information and authentication token on success.
    """
    try:
        # Find user by email
        user = db.exec(select(User).where(User.email == request.email)).first()
        
        if not user:
            raise HTTPException(
                status_code=401, 
                detail="Invalid email or password"
            )
        
        # Check if user is active
        if not user.is_active:
            raise HTTPException(
                status_code=403, 
                detail="Account is deactivated. Please contact support."
            )
        
        # Verify password
        if not verify_password(request.password, user.password_hash):
            raise HTTPException(
                status_code=401, 
                detail="Invalid email or password"
            )
        
        # Generate JWT tokens
        token_data = {
            "user_id": str(user.id),
            "email": user.email,
            "sub": user.email  # Subject claim
        }
        access_token = create_access_token(token_data)
        refresh_token = create_refresh_token(token_data)
        
        logger.info(f"User logged in: {user.email}")
        
        return AuthResponse(
            success=True,
            message="Login successful",
            user_id=str(user.id),
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            user={
                "id": str(user.id),
                "name": user.name,
                "email": user.email,
                "native_language": user.native_language,
                "created_at": user.created_at.isoformat() if user.created_at else ""
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error during login: {e}")
        raise HTTPException(status_code=500, detail="Internal server error during login")

@auth_router.post("/refresh", response_model=AuthResponse)
async def refresh_token_endpoint(request: RefreshTokenRequest):
    """
    Refresh access token using refresh token
    
    This endpoint generates a new access token using a valid refresh token.
    """
    try:
        # Verify the refresh token
        payload = verify_token(request.refresh_token)
        
        if not payload:
            raise HTTPException(
                status_code=401, 
                detail="Invalid or expired refresh token"
            )
        
        # Extract user info from payload
        user_id = payload.get("user_id")
        email = payload.get("email")
        
        if not user_id or not email:
            raise HTTPException(
                status_code=401, 
                detail="Invalid token payload"
            )
        
        # Generate new access token
        token_data = {
            "user_id": user_id,
            "email": email,
            "sub": email
        }
        new_access_token = create_access_token(token_data)
        
        logger.info(f"Token refreshed for user: {email}")
        
        return AuthResponse(
            success=True,
            message="Token refreshed successfully",
            user_id=user_id,
            access_token=new_access_token,
            refresh_token=request.refresh_token,  # Return same refresh token
            token_type="bearer"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error refreshing token: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@auth_router.post("/verify")
async def verify_token_endpoint(request: VerifyTokenRequest):
    """
    Verify if an access token is valid
    
    This endpoint checks if an access token is valid and not expired.
    """
    try:
        # Verify the token
        payload = verify_token(request.access_token)
        
        if not payload:
            return JSONResponse(
                status_code=401,
                content={
                    "valid": False,
                    "message": "Invalid or expired token"
                }
            )
        
        return JSONResponse(
            status_code=200,
            content={
                "valid": True,
                "message": "Token is valid",
                "user_id": payload.get("user_id"),
                "email": payload.get("email"),
                "expires_at": payload.get("exp")
            }
        )
        
    except Exception as e:
        logger.error(f"Error verifying token: {e}")
        return JSONResponse(
            status_code=500,
            content={
                "valid": False,
                "message": "Error verifying token"
            }
        )

@auth_router.get("/user/{user_id}", response_model=UserResponse)
async def get_user(user_id: str, db: Session = Depends(get_db)):
    """
    Get user information by user ID
    
    This endpoint retrieves user information for a given user ID.
    """
    try:
        user = db.exec(select(User).where(User.id == user_id)).first()
        
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        return UserResponse(
            id=str(user.id),
            name=user.name,
            email=user.email,
            native_language=user.native_language,
            created_at=user.created_at.isoformat() if user.created_at else ""
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching user: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@auth_router.put("/profile", response_model=UpdateUserProfileResponse)
async def update_user_profile(
    request: UpdateUserProfileRequest, 
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Update user profile information
    
    This endpoint allows authenticated users to update their profile details
    such as name and native language.
    """
    try:
        # Get user_id from authenticated user
        user_id = current_user["user_id"]
        
        # Find the user
        user = db.exec(select(User).where(User.id == user_id)).first()
        
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        # Check if user is active
        if not user.is_active:
            raise HTTPException(
                status_code=403, 
                detail="Account is deactivated. Please contact support."
            )
        
        # Update fields if provided
        updated = False
        
        if request.name is not None and request.name != user.name:
            user.name = request.name
            updated = True
        
        if request.native_language is not None and request.native_language != user.native_language:
            user.native_language = request.native_language
            updated = True
        
        if not updated:
            # No changes were made
            return UpdateUserProfileResponse(
                success=True,
                message="No changes were made",
                user={
                    "id": str(user.id),
                    "name": user.name,
                    "email": user.email,
                    "native_language": user.native_language,
                    "created_at": user.created_at.isoformat() if user.created_at else "",
                    "updated_at": user.updated_at.isoformat() if user.updated_at else ""
                }
            )
        
        # Update the updated_at timestamp
        user.updated_at = datetime.utcnow()
        
        # Commit changes
        db.add(user)
        db.commit()
        db.refresh(user)
        
        logger.info(f"User profile updated: {user.email}")
        
        return UpdateUserProfileResponse(
            success=True,
            message="Profile updated successfully",
            user={
                "id": str(user.id),
                "name": user.name,
                "email": user.email,
                "native_language": user.native_language,
                "created_at": user.created_at.isoformat() if user.created_at else "",
                "updated_at": user.updated_at.isoformat() if user.updated_at else ""
            }
        )
        
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating user profile: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

