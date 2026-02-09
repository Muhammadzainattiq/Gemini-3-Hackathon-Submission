from sqlmodel import SQLModel, Field, Column, Relationship
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy import LargeBinary, Enum as SQLEnum, JSON
from pgvector.sqlalchemy import Vector
from datetime import datetime
from typing import Optional, List
import uuid
import enum
from configurations.config import config

# Enums for StickyNote
class ToolType(str, enum.Enum):
    translation = "translation"
    definition = "definition"
    simplification = "simplification"
    explanation = "explanation"
    summary = "summary"
    synonym = "synonym"
    pronunciation = "pronunciation"
    chat = "chat"

class NoteColor(str, enum.Enum):
    yellow = "yellow"
    blue = "blue"
    green = "green"
    pink = "pink"
    purple = "purple"
    orange = "orange"
    red = "red"

# User model for authentication
class User(SQLModel, table=True):
    __tablename__ = "users"
    
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    
    # User details
    name: str = Field(nullable=False)
    email: str = Field(unique=True, nullable=False, index=True)
    native_language: str = Field(nullable=False, default="English")
    
    # Authentication
    password_hash: str = Field(nullable=False)
    is_active: bool = Field(default=True, nullable=False)
    
    # Timestamps
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default=None)

# Book model for storing book metadata
class Book(SQLModel, table=True):
    __tablename__ = "books"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(nullable=False)
    title: str
    description: Optional[str] = None
    book_language: Optional[str] = None
    is_demo: bool = Field(default=False, nullable=False)  # Mark demo books accessible to everyone
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)

    # One-to-many relationship
    embeddings: List["BookEmbedding"] = Relationship(back_populates="book")


# Book embedding model for storing content and embeddings
class BookEmbedding(SQLModel, table=True):
    __tablename__ = "book_embeddings"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    book_id: uuid.UUID = Field(foreign_key="books.id")
    page_no: int
    chunk_no: Optional[int] = None
    content: str
    embedding: List[float] = Field(sa_column=Column(Vector(config.EMBEDDING_DIMENSIONS)))

    book: Book = Relationship(back_populates="embeddings")


# PDF File storage model
class PDFFile(SQLModel, table=True):
    __tablename__ = "pdf_files"
    
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    book_id: uuid.UUID = Field(foreign_key="books.id", unique=True, nullable=False, index=True)
    file_name: str = Field(nullable=False)
    file_size: int = Field(nullable=False)  # Size in bytes
    upload_date: Optional[datetime] = Field(default_factory=datetime.utcnow)
    
    # Use BYTEA for PDF storage (suitable for files < 50MB)
    pdf_data: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


# Sticky Notes model for storing user annotations
class StickyNote(SQLModel, table=True):
    __tablename__ = "sticky_notes"
    
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="users.id", nullable=False, index=True)
    book_id: uuid.UUID = Field(foreign_key="books.id", nullable=False, index=True)
    page_number: int = Field(nullable=False, index=True)
    selected_text: str = Field(nullable=False)
    tool_output: str = Field(nullable=False)
    tool_type: ToolType = Field(sa_column=Column(SQLEnum(ToolType), nullable=False))
    color: NoteColor = Field(sa_column=Column(SQLEnum(NoteColor), nullable=False, default=NoteColor.yellow))
    coordinates: Optional[dict] = Field(sa_column=Column(JSON), default=None)  # {x: number, y: number}
    created_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = Field(default=None)