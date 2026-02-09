from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
import uuid

# Structured output models for LLM
class SynonymsOutput(BaseModel):
    synonyms: List[str] = Field(description="List of 2-5 synonyms for the word")

# Request models
class BookUploadRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200, description="Title of the book")
    description: Optional[str] = Field(None, max_length=1000, description="Description of the book")
    book_language: Optional[str] = Field(None, max_length=50, description="Language of the book (e.g., English, Spanish, French)")
    auto_lang_detect: bool = Field(default=False, description="Automatically detect book language from content")

class BookSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500, description="Search query")
    limit: int = Field(default=5, ge=1, le=20, description="Maximum number of results")

class BookUpdateRequest(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200, description="Updated title")
    description: Optional[str] = Field(None, max_length=1000, description="Updated description")
    book_language: Optional[str] = Field(None, max_length=50, description="Updated language of the book")

class TranslationRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000, description="Text to translate")
    current_language: str = Field(..., min_length=2, max_length=50, description="Current language of the text (e.g., English, Spanish, French)")
    to_language: str = Field(..., min_length=2, max_length=50, description="Target language for translation (e.g., English, Spanish, French)")

class WordTranslationRequest(BaseModel):
    word: str = Field(..., min_length=1, max_length=100, description="Single word to translate")
    current_language: str = Field(..., min_length=2, max_length=50, description="Current language of the word (e.g., English, Spanish, French)")
    to_language: str = Field(..., min_length=2, max_length=50, description="Target language for translation (e.g., English, Spanish, French)")

class WordDefinitionRequest(BaseModel):
    word: str = Field(..., min_length=1, max_length=100, description="Word to get definition for")
    language: str = Field(default="English", min_length=2, max_length=50, description="Language of the word (e.g., English, Spanish, French)")

class WordSynonymsRequest(BaseModel):
    word: str = Field(..., min_length=1, max_length=100, description="Word to get synonyms for")
    language: str = Field(default="English", min_length=2, max_length=50, description="Language of the word (e.g., English, Spanish, French)")

class TextProcessingRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000, description="Text to process")

# Response models
class BookEmbeddingResponse(BaseModel):
    id: str
    page_no: int
    chunk_no: Optional[int]
    content: str
    similarity: Optional[float] = None

class BookResponse(BaseModel):
    id: str
    user_id: str
    title: str
    description: Optional[str]
    book_language: Optional[str]
    created_at: Optional[datetime]
    embedding_count: Optional[int] = None
    page_count: Optional[int] = None
    is_demo: Optional[bool] = False

class BookUploadResponse(BaseModel):
    success: bool
    message: str
    book_id: str
    book: BookResponse
    total_chunks: int

class BookSearchResponse(BaseModel):
    success: bool
    message: str
    book_id: str
    query: str
    results: List[BookEmbeddingResponse]
    total_results: int

class BookListResponse(BaseModel):
    success: bool
    message: str
    books: List[BookResponse]
    total_books: int

class BookDetailResponse(BaseModel):
    success: bool
    message: str
    book: BookResponse
    embeddings: List[BookEmbeddingResponse]

class BookDeleteResponse(BaseModel):
    success: bool
    message: str
    book_id: str
    deleted_embeddings: int

class TranslationResponse(BaseModel):
    success: bool
    message: str
    original_text: str
    translated_text: str
    current_language: str
    to_language: str

class WordTranslationResponse(BaseModel):
    success: bool
    message: str
    original_word: str
    translated_word: str
    current_language: str
    to_language: str

class WordDefinitionResponse(BaseModel):
    success: bool
    message: str
    word: str
    definition: str
    language: str

class WordSynonymsResponse(BaseModel):
    success: bool
    message: str
    word: str
    synonyms: List[str]
    language: str

class TextProcessingResponse(BaseModel):
    success: bool
    message: str
    original_text: str
    processed_text: str
    processing_type: str
