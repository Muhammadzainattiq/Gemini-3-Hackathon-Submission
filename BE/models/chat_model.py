from pydantic import BaseModel
from typing import Optional

class ChatRequest(BaseModel):
    message: str
    context: Optional[str] = None
    book_id: Optional[str] = None  # Required for book queries

class DeleteChatRequest(BaseModel):
    book_id: str  # Required to delete specific user-book conversation