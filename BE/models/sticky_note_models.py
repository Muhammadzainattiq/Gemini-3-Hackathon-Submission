from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from models.database_models import ToolType, NoteColor

# Request models
class CreateStickyNoteRequest(BaseModel):
    book_id: str = Field(..., description="Book ID")
    page_number: int = Field(..., ge=1, description="Page number")
    selected_text: str = Field(..., min_length=1, max_length=5000, description="Selected text from the book")
    tool_output: str = Field(..., min_length=1, max_length=10000, description="Output from the tool (translation, explanation, etc.)")
    tool_type: ToolType = Field(..., description="Type of tool used")
    color: NoteColor = Field(default=NoteColor.yellow, description="Note color")
    coordinates: Optional[dict] = Field(default=None, description="Position coordinates {x: number, y: number}")

class UpdateStickyNoteRequest(BaseModel):
    selected_text: Optional[str] = Field(None, min_length=1, max_length=5000, description="Updated selected text")
    tool_output: Optional[str] = Field(None, min_length=1, max_length=10000, description="Updated tool output")
    tool_type: Optional[ToolType] = Field(None, description="Updated tool type")
    color: Optional[NoteColor] = Field(None, description="Updated note color")
    coordinates: Optional[dict] = Field(None, description="Updated coordinates")

# Response models
class StickyNoteResponse(BaseModel):
    id: str
    user_id: str
    book_id: str
    page_number: int
    selected_text: str
    tool_output: str
    tool_type: str
    color: str
    coordinates: Optional[dict]
    created_at: Optional[datetime]
    updated_at: Optional[datetime]

class StickyNoteListResponse(BaseModel):
    success: bool
    message: str
    notes: List[StickyNoteResponse]
    total_notes: int

class StickyNoteCreateResponse(BaseModel):
    success: bool
    message: str
    note: StickyNoteResponse

class StickyNoteUpdateResponse(BaseModel):
    success: bool
    message: str
    note: StickyNoteResponse

class StickyNoteDeleteResponse(BaseModel):
    success: bool
    message: str
    note_id: str

