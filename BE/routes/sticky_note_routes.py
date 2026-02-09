import uuid
import logging
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Depends
from sqlmodel import Session, select, func
from datetime import datetime
from models.database_models import StickyNote, Book, ToolType, NoteColor
from models.sticky_note_models import (
    CreateStickyNoteRequest, UpdateStickyNoteRequest,
    StickyNoteResponse, StickyNoteListResponse,
    StickyNoteCreateResponse, StickyNoteUpdateResponse, StickyNoteDeleteResponse
)
from configurations.postgres_db import get_db
from utils.jwt_auth import jwt_authenticate

logger = logging.getLogger(__name__)

sticky_note_router = APIRouter(prefix="/sticky-notes", tags=["Sticky Notes"])

def _sticky_note_to_response(note: StickyNote) -> StickyNoteResponse:
    """Convert StickyNote model to response format"""
    return StickyNoteResponse(
        id=str(note.id),
        user_id=str(note.user_id),
        book_id=str(note.book_id),
        page_number=note.page_number,
        selected_text=note.selected_text,
        tool_output=note.tool_output,
        tool_type=note.tool_type.value,
        color=note.color.value,
        coordinates=note.coordinates,
        created_at=note.created_at,
        updated_at=note.updated_at
    )

@sticky_note_router.post("/", response_model=StickyNoteCreateResponse)
async def create_sticky_note(
    request: CreateStickyNoteRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Create a new sticky note for a book page.
    
    This endpoint allows users to save notes with tool outputs (translations, 
    explanations, etc.) on specific pages of their books.
    """
    try:
        user_id = current_user["user_id"]
        
        # Validate book ID and ownership
        try:
            book_uuid = uuid.UUID(request.book_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid book ID format")
        
        # Verify book exists and user owns it or it's a demo book
        book = db.exec(
            select(Book).where(Book.id == book_uuid).where(
                (Book.user_id == uuid.UUID(user_id)) | (Book.is_demo == True)
            )
        ).first()
        if not book:
            raise HTTPException(status_code=404, detail="Book not found")
        
        # Create sticky note
        sticky_note = StickyNote(
            user_id=uuid.UUID(user_id),
            book_id=book_uuid,
            page_number=request.page_number,
            selected_text=request.selected_text,
            tool_output=request.tool_output,
            tool_type=request.tool_type,
            color=request.color,
            coordinates=request.coordinates
        )
        
        db.add(sticky_note)
        db.commit()
        db.refresh(sticky_note)
        
        logger.info(f"Created sticky note {sticky_note.id} for book {request.book_id}, page {request.page_number}")
        
        return StickyNoteCreateResponse(
            success=True,
            message="Sticky note created successfully",
            note=_sticky_note_to_response(sticky_note)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating sticky note: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@sticky_note_router.get("/book/{book_id}", response_model=StickyNoteListResponse)
async def get_book_sticky_notes(
    book_id: str,
    page_number: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Get all sticky notes for a specific book, optionally filtered by page number.
    """
    try:
        user_id = current_user["user_id"]
        
        # Validate book ID
        try:
            book_uuid = uuid.UUID(book_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid book ID format")
        
        # Verify book exists and user owns it or it's a demo book
        book = db.exec(
            select(Book).where(Book.id == book_uuid).where(
                (Book.user_id == uuid.UUID(user_id)) | (Book.is_demo == True)
            )
        ).first()
        if not book:
            raise HTTPException(status_code=404, detail="Book not found")
        
        # Build query
        query = select(StickyNote).where(
            StickyNote.book_id == book_uuid,
            StickyNote.user_id == uuid.UUID(user_id)
        )
        
        # Add page filter if provided
        if page_number is not None:
            query = query.where(StickyNote.page_number == page_number)
        
        # Order by page number and creation date
        query = query.order_by(StickyNote.page_number, StickyNote.created_at)
        
        # Execute query
        notes = db.exec(query).all()
        
        # Convert to response format
        note_responses = [_sticky_note_to_response(note) for note in notes]
        
        logger.info(f"Retrieved {len(notes)} sticky notes for book {book_id}")
        
        return StickyNoteListResponse(
            success=True,
            message=f"Retrieved {len(notes)} sticky notes",
            notes=note_responses,
            total_notes=len(notes)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting sticky notes: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@sticky_note_router.put("/{note_id}", response_model=StickyNoteUpdateResponse)
async def update_sticky_note(
    note_id: str,
    request: UpdateStickyNoteRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Update an existing sticky note.
    
    Only the note owner can update their notes.
    """
    try:
        user_id = current_user["user_id"]
        
        # Validate note ID
        try:
            note_uuid = uuid.UUID(note_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid note ID format")
        
        # Get note and verify ownership
        note = db.exec(
            select(StickyNote).where(StickyNote.id == note_uuid).where(StickyNote.user_id == uuid.UUID(user_id))
        ).first()
        
        if not note:
            raise HTTPException(status_code=404, detail="Sticky note not found")
        
        # Update fields if provided
        updated = False
        if request.selected_text is not None:
            note.selected_text = request.selected_text
            updated = True
        if request.tool_output is not None:
            note.tool_output = request.tool_output
            updated = True
        if request.tool_type is not None:
            note.tool_type = request.tool_type
            updated = True
        if request.color is not None:
            note.color = request.color
            updated = True
        if request.coordinates is not None:
            note.coordinates = request.coordinates
            updated = True
        
        if updated:
            note.updated_at = datetime.utcnow()
            db.add(note)
            db.commit()
            db.refresh(note)
            logger.info(f"Updated sticky note {note_id}")
        
        return StickyNoteUpdateResponse(
            success=True,
            message="Sticky note updated successfully" if updated else "No changes made",
            note=_sticky_note_to_response(note)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating sticky note: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@sticky_note_router.delete("/{note_id}", response_model=StickyNoteDeleteResponse)
async def delete_sticky_note(
    note_id: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Delete a sticky note.
    
    Only the note owner can delete their notes.
    """
    try:
        user_id = current_user["user_id"]
        
        # Validate note ID
        try:
            note_uuid = uuid.UUID(note_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid note ID format")
        
        # Get note and verify ownership
        note = db.exec(
            select(StickyNote).where(StickyNote.id == note_uuid).where(StickyNote.user_id == uuid.UUID(user_id))
        ).first()
        
        if not note:
            raise HTTPException(status_code=404, detail="Sticky note not found")
        
        # Delete note
        db.delete(note)
        db.commit()
        
        logger.info(f"Deleted sticky note {note_id}")
        
        return StickyNoteDeleteResponse(
            success=True,
            message="Sticky note deleted successfully",
            note_id=note_id
        )
        
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error deleting sticky note: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@sticky_note_router.get("/{note_id}", response_model=StickyNoteCreateResponse)
async def get_sticky_note(
    note_id: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Get a specific sticky note by ID.
    """
    try:
        user_id = current_user["user_id"]
        
        # Validate note ID
        try:
            note_uuid = uuid.UUID(note_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid note ID format")
        
        # Get note and verify ownership
        note = db.exec(
            select(StickyNote).where(StickyNote.id == note_uuid).where(StickyNote.user_id == uuid.UUID(user_id))
        ).first()
        
        if not note:
            raise HTTPException(status_code=404, detail="Sticky note not found")
        
        return StickyNoteCreateResponse(
            success=True,
            message="Sticky note retrieved successfully",
            note=_sticky_note_to_response(note)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting sticky note: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

