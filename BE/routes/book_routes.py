import os
import uuid
import logging
import asyncio
from typing import List
from concurrent.futures import ThreadPoolExecutor
from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, BackgroundTasks
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse
from sqlmodel import Session, select, func
from models.database_models import Book, BookEmbedding, PDFFile
from models.book_models import (
    BookUploadRequest, BookSearchRequest, BookUpdateRequest, TranslationRequest, WordTranslationRequest, WordDefinitionRequest, WordSynonymsRequest, TextProcessingRequest,
    BookUploadResponse, BookSearchResponse, BookListResponse, 
    BookDetailResponse, BookDeleteResponse, BookResponse, BookEmbeddingResponse, TranslationResponse, WordTranslationResponse, WordDefinitionResponse, WordSynonymsResponse, TextProcessingResponse,
    SynonymsOutput
)
from configurations.postgres_db import get_db
from utils.vector_database_builder import VectorDatabaseBuilder
from utils.jwt_auth import jwt_authenticate
from utils.language_detection import detect_book_language, get_language_name
from langchain_google_genai import ChatGoogleGenerativeAI
from configurations.config import config
import tempfile
from utils.llm import get_llm, get_chat_llm

logger = logging.getLogger(__name__)

book_router = APIRouter(prefix="/books", tags=["Book Management"])

# Initialize vector database builder
vector_builder = VectorDatabaseBuilder()

# Create a thread pool executor for CPU-intensive tasks
thread_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="book_processing")

def _process_book_embeddings_sync(book_id: str, pdf_path: str, title: str) -> bool:
    """
    Synchronous function to process PDF embeddings.
    this runs in a separate thread to avoid blocking the event loop.
    """
    try:
        logger.info(f"🔄 Starting background processing for book: {title} (ID: {book_id})")
        
        # Process the PDF book embeddings
        success = vector_builder.process_pdf_book_embeddings_only(
            book_id=book_id,
            pdf_path=pdf_path
        )
        
        if success:
            logger.info(f"✅ Background processing completed for book: {title} (ID: {book_id})")
        else:
            logger.error(f"❌ Background processing failed for book: {title} (ID: {book_id})")
        
        return success
        
    except Exception as e:
        logger.error(f"❌ Error in background processing for book {book_id}: {str(e)}")
        return False
    finally:
        # Clean up temporary file after processing
        if pdf_path and os.path.exists(pdf_path):
            try:
                os.unlink(pdf_path)
                logger.info(f"🗑️ Cleaned up temporary file: {pdf_path}")
            except Exception as cleanup_error:
                logger.error(f"Failed to cleanup temporary file: {cleanup_error}")

async def process_book_embeddings_background(
    book_id: str,
    pdf_path: str,
    title: str
):
    """
    Async background task to process PDF embeddings and save to database.
    This runs the CPU-intensive work in a thread pool to avoid blocking the event loop.
    """
    try:
        # Run the CPU-intensive work in a thread pool
        loop = asyncio.get_event_loop()
        success = await loop.run_in_executor(
            thread_pool,
            _process_book_embeddings_sync,
            book_id,
            pdf_path,
            title
        )
        
        if success:
            logger.info(f"🎉 Book processing completed successfully: {title} (ID: {book_id})")
        else:
            logger.error(f"💥 Book processing failed: {title} (ID: {book_id})")
            
    except Exception as e:
        logger.error(f"❌ Error in async background processing for book {book_id}: {str(e)}")

@book_router.post("/upload", response_model=BookUploadResponse)
async def upload_book(
    background_tasks: BackgroundTasks,
    title: str,
    description: str = None,
    book_language: str = None,
    auto_lang_detect: bool = False,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Upload a PDF book and save book metadata immediately.
    
    This endpoint accepts a PDF file, saves the book metadata to the database,
    and processes embeddings in the background for better user experience.
    """
    try:
        # Validate file type
        if not file.filename.lower().endswith('.pdf'):
            raise HTTPException(
                status_code=400,
                detail="Only PDF files are supported"
            )
        
        # Validate file size (e.g., max 50MB)
        file_size = 0
        content = await file.read()
        file_size = len(content)
        
        if file_size > 50 * 1024 * 1024:  # 50MB
            raise HTTPException(
                status_code=400,
                detail="File size too large. Maximum size is 50MB"
            )
        
        if file_size == 0:
            raise HTTPException(
                status_code=400,
                detail="Empty file uploaded"
            )
        
        try:
            # Get user_id from authenticated user
            user_id = current_user["user_id"]
            
            # Create book record first to get the book_id
            logger.info(f"📚 Creating book record: {title}")
            book = Book(
                user_id=uuid.UUID(user_id),
                title=title,
                description=description,
                book_language=book_language  # We'll update this after language detection
            )
            
            db.add(book)
            db.commit()
            db.refresh(book)
            
            book_id = str(book.id)
            logger.info(f"✅ Book created with ID: {book_id}")
            
            # Save PDF to PostgreSQL database
            pdf_file = PDFFile(
                book_id=book.id,
                file_name=file.filename,
                file_size=file_size,
                pdf_data=content
            )
            db.add(pdf_file)
            db.commit()
            logger.info(f"💾 PDF saved to database: {file.filename} ({file_size} bytes)")
            
            # Create a temporary file for language detection and processing
            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as temp_file:
                temp_file.write(content)
                pdf_file_path = temp_file.name
            
            # Handle language detection
            detected_language = None
            if auto_lang_detect:
                logger.info("🔍 Auto-detecting book language...")
                detected_language = detect_book_language(pdf_file_path)
                if detected_language:
                    detected_language = get_language_name(detected_language)
                    logger.info(f"✅ Detected language: {detected_language}")
                    
                    # Update book record with detected language
                    book.book_language = detected_language
                    db.add(book)
                    db.commit()
                else:
                    logger.warning("⚠️ Language detection failed, using provided language or default")
            
            # Start background task for embedding processing
            background_tasks.add_task(
                process_book_embeddings_background,
                book_id=book_id,
                pdf_path=pdf_file_path,
                title=title
            )
            
            logger.info(f"🔄 Background embedding processing started for book: {title}")
            
            # Create response immediately
            book_response = BookResponse(
                id=book_id,
                user_id=str(book.user_id),
                title=book.title,
                description=book.description,
                book_language=book.book_language,
                created_at=book.created_at,
                embedding_count=0,  # Will be updated when background processing completes
                page_count=0  # Will be updated when background processing completes
            )
            
            return BookUploadResponse(
                success=True,
                message="Book uploaded successfully. Embeddings are being processed in the background.",
                book_id=book_id,
                book=book_response,
                total_chunks=0  # Will be updated when background processing completes
            )
            
        except Exception as e:
            # Clean up PDF from database if book creation fails
            if 'book' in locals() and 'book_id' in locals():
                try:
                    # Delete PDF file record
                    pdf_to_delete = db.exec(select(PDFFile).where(PDFFile.book_id == book.id)).first()
                    if pdf_to_delete:
                        db.delete(pdf_to_delete)
                        db.commit()
                        logger.info(f"🗑️ Cleaned up PDF from database")
                except Exception as cleanup_error:
                    logger.error(f"Failed to cleanup PDF from database: {cleanup_error}")
            
            # Clean up temporary file if it exists
            if 'pdf_file_path' in locals() and os.path.exists(pdf_file_path):
                os.unlink(pdf_file_path)
            raise
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading book: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error during book upload")

@book_router.get("/", response_model=BookListResponse)
async def list_books(
    skip: int = 0,
    limit: int = 10,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    List all books for the authenticated user plus demo books.
    """
    try:
        # Get user_id from authenticated user
        user_id = current_user["user_id"]
        
        # Get user's books with embedding counts
        user_books_query = select(Book).where(Book.user_id == uuid.UUID(user_id)).offset(skip).limit(limit)
        user_books = db.exec(user_books_query).all()
        
        # Get demo books (accessible to everyone)
        demo_books_query = select(Book).where(Book.is_demo == True)
        demo_books = db.exec(demo_books_query).all()
        
        # Combine user books and demo books
        all_books = list(user_books) + list(demo_books)
        
        # Get total count (user books + demo books)
        user_count = db.exec(
            select(func.count(Book.id)).where(Book.user_id == uuid.UUID(user_id))
        ).first()
        demo_count = db.exec(
            select(func.count(Book.id)).where(Book.is_demo == True)
        ).first()
        total_count = user_count + demo_count
        
        # Create response objects
        book_responses = []
        for book in all_books:
            # Get embedding count for each book
            embedding_count = db.exec(
                select(func.count(BookEmbedding.id)).where(BookEmbedding.book_id == book.id)
            ).first()
            
            # Get page count (maximum page number) for each book
            max_page = db.exec(
                select(func.max(BookEmbedding.page_no)).where(BookEmbedding.book_id == book.id)
            ).first()
            page_count = max_page if max_page is not None else 0
            
            book_responses.append(BookResponse(
                id=str(book.id),
                user_id=str(book.user_id),
                title=book.title,
                description=book.description,
                book_language=book.book_language,
                created_at=book.created_at,
                embedding_count=embedding_count or 0,
                page_count=page_count,
                is_demo=book.is_demo
            ))
        
        return BookListResponse(
            success=True,
            message=f"Retrieved {len(book_responses)} books",
            books=book_responses,
            total_books=total_count or 0
        )
        
    except Exception as e:
        logger.error(f"Error listing books: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@book_router.get("/{book_id}", response_model=BookDetailResponse)
async def get_book_detail(
    book_id: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Get detailed information about a specific book including its embeddings.
    """
    try:
        # Get user_id from authenticated user
        user_id = current_user["user_id"]
        
        # Validate UUID format
        try:
            book_uuid = uuid.UUID(book_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid book ID format")
        
        # Get book and verify ownership or check if it's a demo book
        book = db.exec(
            select(Book).where(Book.id == book_uuid).where(
                (Book.user_id == uuid.UUID(user_id)) | (Book.is_demo == True)
            )
        ).first()
        
        if not book:
            raise HTTPException(status_code=404, detail="Book not found")
        
        # Get embeddings
        embeddings = db.exec(
            select(BookEmbedding).where(BookEmbedding.book_id == book_uuid)
        ).all()
        
        # Create response objects
        embedding_responses = [
            BookEmbeddingResponse(
                id=str(emb.id),
                page_no=emb.page_no,
                chunk_no=emb.chunk_no,
                content=emb.content[:200] + "..." if len(emb.content) > 200 else emb.content
            )
            for emb in embeddings
        ]
        
        # Calculate page count (maximum page number)
        page_count = max(emb.page_no for emb in embeddings) if embeddings else 0
        
        book_response = BookResponse(
            id=str(book.id),
            user_id=str(book.user_id),
            title=book.title,
            description=book.description,
            book_language=book.book_language,
            created_at=book.created_at,
            embedding_count=len(embeddings),
            page_count=page_count,
            is_demo=book.is_demo
        )
        
        return BookDetailResponse(
            success=True,
            message="Book details retrieved successfully",
            book=book_response,
            embeddings=embedding_responses
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting book detail: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@book_router.post("/{book_id}/search", response_model=BookSearchResponse)
async def search_book_content(
    book_id: str,
    search_request: BookSearchRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Search for content within a specific book using semantic similarity.
    """
    try:
        # Get user_id from authenticated user
        user_id = current_user["user_id"]
        
        # Validate UUID format
        try:
            book_uuid = uuid.UUID(book_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid book ID format")
        
        # Check if book exists and is processed, verify ownership or check if it's a demo book
        book = db.exec(
            select(Book).where(Book.id == book_uuid).where(
                (Book.user_id == uuid.UUID(user_id)) | (Book.is_demo == True)
            )
        ).first()
        if not book:
            raise HTTPException(status_code=404, detail="Book not found")
        
        # Check if embeddings are ready
        embedding_count = db.exec(
            select(func.count(BookEmbedding.id)).where(BookEmbedding.book_id == book_uuid)
        ).first()
        
        if embedding_count == 0:
            raise HTTPException(
                status_code=202, 
                detail="Book is still being processed. Please wait for embeddings to be ready before searching."
            )
        
        # Search for similar content
        results = vector_builder.search_similar_content(
            book_id=book_id,
            query=search_request.query,
            limit=search_request.limit
        )
        
        # Create response objects
        embedding_responses = [
            BookEmbeddingResponse(
                id=result["id"],
                page_no=result["page_no"],
                chunk_no=result["chunk_no"],
                content=result["content"],
                similarity=result["similarity"]
            )
            for result in results
        ]
        
        return BookSearchResponse(
            success=True,
            message=f"Found {len(results)} similar results",
            book_id=book_id,
            query=search_request.query,
            results=embedding_responses,
            total_results=len(results)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error searching book content: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@book_router.put("/{book_id}", response_model=BookResponse)
async def update_book(
    book_id: str,
    update_request: BookUpdateRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Update book metadata (title, description).
    """
    try:
        # Get user_id from authenticated user
        user_id = current_user["user_id"]
        
        # Validate UUID format
        try:
            book_uuid = uuid.UUID(book_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid book ID format")
        
        # Get book and verify ownership or check if it's a demo book
        book = db.exec(
            select(Book).where(Book.id == book_uuid).where(
                (Book.user_id == uuid.UUID(user_id)) | (Book.is_demo == True)
            )
        ).first()
        
        if not book:
            raise HTTPException(status_code=404, detail="Book not found")
        
        # Update fields if provided
        if update_request.title is not None:
            book.title = update_request.title
        if update_request.description is not None:
            book.description = update_request.description
        if update_request.book_language is not None:
            book.book_language = update_request.book_language
        
        db.add(book)
        db.commit()
        db.refresh(book)
        
        # Get embedding count
        embedding_count = db.exec(
            select(func.count(BookEmbedding.id)).where(BookEmbedding.book_id == book.id)
        ).first()
        
        return BookResponse(
            id=str(book.id),
            user_id=str(book.user_id),
            title=book.title,
            description=book.description,
            book_language=book.book_language,
            created_at=book.created_at,
            embedding_count=embedding_count
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating book: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@book_router.delete("/{book_id}", response_model=BookDeleteResponse)
async def delete_book(
    book_id: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Delete a book and all its embeddings.
    """
    try:
        # Get user_id from authenticated user
        user_id = current_user["user_id"]
        
        # Validate UUID format
        try:
            book_uuid = uuid.UUID(book_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid book ID format")
        
        # Get book and verify ownership or check if it's a demo book
        book = db.exec(
            select(Book).where(Book.id == book_uuid).where(
                (Book.user_id == uuid.UUID(user_id)) | (Book.is_demo == True)
            )
        ).first()
        
        if not book:
            raise HTTPException(status_code=404, detail="Book not found")
        
        # Get embedding count before deletion
        embedding_count = db.exec(
            select(func.count(BookEmbedding.id)).where(BookEmbedding.book_id == book_uuid)
        ).first()
        
        # Delete embeddings first (due to foreign key constraint)
        db.exec(
            select(BookEmbedding).where(BookEmbedding.book_id == book_uuid)
        )
        embeddings_to_delete = db.exec(
            select(BookEmbedding).where(BookEmbedding.book_id == book_uuid)
        ).all()
        
        for embedding in embeddings_to_delete:
            db.delete(embedding)
        
        logger.info(f"Deleting embeddings for book {book_id}")
        
        # Delete PDF file if it exists (must be deleted before book due to foreign key)
        pdf_file = db.exec(select(PDFFile).where(PDFFile.book_id == book_uuid)).first()
        if pdf_file:
            logger.info(f"Deleting PDF file for book {book_id} ({pdf_file.file_size} bytes)")
            db.delete(pdf_file)
            db.flush()  # Ensure PDF is deleted before book deletion
        else:
            logger.warning(f"No PDF file found for book {book_id}")
        
        # Delete book
        logger.info(f"Deleting book record {book_id}")
        db.delete(book)
        db.commit()
        
        logger.info(f"Deleted book {book_id} with {embedding_count} embeddings")
        
        return BookDeleteResponse(
            success=True,
            message="Book deleted successfully",
            book_id=book_id,
            deleted_embeddings=embedding_count or 0
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting book: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@book_router.get("/{book_id}/pages", response_model=dict)
async def get_book_page_summary(
    book_id: str,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Get a detailed summary of pages and chunks for a specific book.
    This endpoint helps verify that all chunks are saved with correct page numbers.
    """
    try:
        # Validate UUID format
        try:
            book_uuid = uuid.UUID(book_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid book ID format")
        
        # Get page summary from vector builder
        page_summary = vector_builder.get_book_page_summary(book_id)
        
        if "error" in page_summary:
            raise HTTPException(status_code=404, detail=page_summary["error"])
        
        return {
            "success": True,
            "message": "Book page summary retrieved successfully",
            "data": page_summary
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting book page summary: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@book_router.get("/{book_id}/page/{page_no}", response_model=dict)
async def get_book_page_content(
    book_id: str,
    page_no: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Get the full content of a specific page from a book.
    """
    try:
        # Get user_id from authenticated user
        user_id = current_user["user_id"]
        
        # Validate UUID format
        try:
            book_uuid = uuid.UUID(book_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid book ID format")
        
        # Validate page number
        if page_no < 1:
            raise HTTPException(status_code=400, detail="Page number must be greater than 0")
        
        # Check if book exists and belongs to user
        book_stmt = select(Book).where(Book.id == book_uuid).where(Book.user_id == uuid.UUID(user_id))
        book = db.exec(book_stmt).first()
        
        if not book:
            raise HTTPException(status_code=404, detail="Book not found or access denied")
        
        # Get page content using vector builder
        page_content = vector_builder.get_page_content(db, user_id, book_id, page_no)
        
        if page_content is None:
            raise HTTPException(status_code=404, detail=f"Page {page_no} not found in book")
        
        return {
            "success": True,
            "message": f"Page {page_no} content retrieved successfully",
            "data": {
                "book_id": book_id,
                "book_title": book.title,
                "page_no": page_no,
                "content": page_content
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting book page content: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@book_router.get("/{book_id}/status", response_model=dict)
async def get_book_processing_status(
    book_id: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Get the processing status of a book (whether embeddings are ready).
    """
    try:
        # Get user_id from authenticated user
        user_id = current_user["user_id"]
        
        # Validate UUID format
        try:
            book_uuid = uuid.UUID(book_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid book ID format")
        
        # Get book and verify ownership or check if it's a demo book
        book = db.exec(
            select(Book).where(Book.id == book_uuid).where(
                (Book.user_id == uuid.UUID(user_id)) | (Book.is_demo == True)
            )
        ).first()
        
        if not book:
            raise HTTPException(status_code=404, detail="Book not found")
        
        # Get embedding count
        embedding_count = db.exec(
            select(func.count(BookEmbedding.id)).where(BookEmbedding.book_id == book_uuid)
        ).first()
        
        # Determine processing status
        is_processed = embedding_count > 0
        status = "processed" if is_processed else "processing"
        
        return {
            "success": True,
            "message": "Book status retrieved successfully",
            "book_id": book_id,
            "title": book.title,
            "status": status,
            "is_processed": is_processed,
            "embedding_count": embedding_count or 0,
            "ready_for_search": is_processed
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting book status: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@book_router.get("/{book_id}/pdf")
async def get_book_pdf(
    book_id: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Download the PDF file for a specific book.
    
    This endpoint allows authenticated users to download the original PDF file
    of a book they own.
    """
    try:
        # Get user_id from authenticated user
        user_id = current_user["user_id"]
        
        # Validate UUID format
        try:
            book_uuid = uuid.UUID(book_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid book ID format")
        
        # Get book and verify ownership or check if it's a demo book
        book = db.exec(
            select(Book).where(Book.id == book_uuid).where(
                (Book.user_id == uuid.UUID(user_id)) | (Book.is_demo == True)
            )
        ).first()
        
        if not book:
            raise HTTPException(status_code=404, detail="Book not found")
        
        # Get PDF from PostgreSQL database
        pdf_file = db.exec(select(PDFFile).where(PDFFile.book_id == book_uuid)).first()
        
        if not pdf_file:
            raise HTTPException(status_code=404, detail="PDF file not found in database")
        
        logger.info(f"📥 Retrieving PDF from database: {pdf_file.file_name} ({pdf_file.file_size} bytes)")
        
        # Create a temporary file to return
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as temp_file:
            temp_file.write(pdf_file.pdf_data)
            temp_file_path = temp_file.name
        
        # Return the PDF file and schedule cleanup
        import atexit
        
        # Schedule the temp file deletion after response is sent
        def cleanup():
            try:
                if os.path.exists(temp_file_path):
                    os.unlink(temp_file_path)
            except Exception:
                pass
        
        # Schedule cleanup
        response = FileResponse(
            path=temp_file_path,
            filename=f"{book.title}.pdf",
            media_type="application/pdf"
        )
        
        # Clean up after sending
        atexit.register(cleanup)
        
        return response
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting book PDF: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

@book_router.post("/translate", response_model=TranslationResponse)
async def translate_text(
    request: TranslationRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Translate text from one language to another using AI.
    
    This endpoint uses Google's Generative AI model to translate text between languages
    while preserving the original meaning and context.
    """
    try:
        # Initialize the LLM for translation
        llm = get_llm()
        
        # Create translation prompt
        translation_prompt = f"""
You are a professional translator. Translate the following text from {request.current_language} to {request.to_language}.

Rules:
1. Translate contextually, not word-by-word - convey the exact meaning and intent
2. Use natural, fluent language that sounds native in the target language
3. Preserve the tone, style, and emotional impact of the original
4. Adapt cultural references and idioms appropriately for the target language
5. Only return the translated text, no explanations or additional text

Text to translate:
{request.text}

Translation:"""

        # Get translation from LLM
        response = llm.invoke(translation_prompt)
        translated_text = response.strip()
        
        logger.info(f"Translation completed: {request.current_language} -> {request.to_language}")
        
        return TranslationResponse(
            success=True,
            message="Translation completed successfully",
            original_text=request.text,
            translated_text=translated_text,
            current_language=request.current_language,
            to_language=request.to_language
        )
        
    except Exception as e:
        logger.error(f"Error during translation: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail="Translation failed. Please try again later."
        )

@book_router.post("/translate-word", response_model=WordTranslationResponse)
async def translate_word(
    request: WordTranslationRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Translate a single word from one language to another.
    
    This endpoint is optimized for quick word translations, providing the most
    appropriate translation for the given word in the target language.
    """
    try:
        # Initialize the LLM for word translation
        llm = get_llm()
        
        # Create word translation prompt
        word_translation_prompt = f"""
You are a professional translator specializing in single word translations. Translate the following word from {request.current_language} to {request.to_language}.

Rules:
1. Return only the most appropriate translation of the word
2. Choose the most common/standard translation if multiple options exist
3. If the word has different meanings, provide the most likely translation based on context
4. Return only the translated word, no explanations, definitions, or additional text
5. If the word is already in the target language, return it as is

Word to translate:
{request.word}

Translation:"""

        # Get translation from LLM
        response = llm.invoke(word_translation_prompt)
        translated_word = response.strip()
        
        logger.info(f"Word translation completed: '{request.word}' ({request.current_language}) -> '{translated_word}' ({request.to_language})")
        
        return WordTranslationResponse(
            success=True,
            message="Word translated successfully",
            original_word=request.word,
            translated_word=translated_word,
            current_language=request.current_language,
            to_language=request.to_language
        )
        
    except Exception as e:
        logger.error(f"Error during word translation: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail="Word translation failed. Please try again later."
        )

@book_router.post("/definition", response_model=WordDefinitionResponse)
async def get_word_definition(
    request: WordDefinitionRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Get a short, one-line definition of a word.
    
    This endpoint provides concise definitions for words, perfect for quick
    vocabulary lookups while reading.
    """
    try:
        # Initialize the LLM for word definition
        llm = get_llm()
        
        # Create definition prompt
        definition_prompt = f"""
You are a dictionary expert. Provide a short, one-line definition for the following word in {request.language}.

Rules:
1. Provide a clear, concise definition in one sentence
2. Use simple, accessible language
3. Focus on the most common meaning of the word
4. Return only the definition, no examples or additional text
5. Keep it under 20 words if possible

Word to define:
{request.word}

Definition:"""

        # Get definition from LLM
        response = llm.invoke(definition_prompt)
        definition = response.strip()
        
        logger.info(f"Word definition completed: '{request.word}' -> '{definition}'")
        
        return WordDefinitionResponse(
            success=True,
            message="Word definition retrieved successfully",
            word=request.word,
            definition=definition,
            language=request.language
        )
        
    except Exception as e:
        logger.error(f"Error during word definition: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail="Word definition failed. Please try again later."
        )

@book_router.post("/synonyms", response_model=WordSynonymsResponse)
async def get_word_synonyms(
    request: WordSynonymsRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Get 2-5 synonyms for a word using structured output.
    
    This endpoint provides a list of synonyms for words, perfect for
    vocabulary expansion and finding alternative words while writing.
    """
    try:
        # Initialize the LLM with structured output
        llm = get_chat_llm().with_structured_output(SynonymsOutput)
        
        # Create synonyms prompt
        synonyms_prompt = f"""
You are a thesaurus expert. Provide 2-5 synonyms for the following word in {request.language}.

Rules:
1. Provide 2-5 high-quality synonyms that are commonly used
2. Choose synonyms that are appropriate for general use
3. Avoid overly technical or obscure words
4. Ensure synonyms are actually interchangeable in most contexts
5. Return only the synonyms, no explanations or additional text

Word to find synonyms for:
{request.word}

Synonyms:"""

        # Get synonyms from LLM with structured output
        response = llm.invoke(synonyms_prompt)
        synonyms = response.synonyms
        
        logger.info(f"Word synonyms completed: '{request.word}' -> {synonyms}")
        
        return WordSynonymsResponse(
            success=True,
            message="Word synonyms retrieved successfully",
            word=request.word,
            synonyms=synonyms,
            language=request.language
        )
        
    except Exception as e:
        logger.error(f"Error during word synonyms: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail="Word synonyms failed. Please try again later."
        )

@book_router.post("/simplify", response_model=TextProcessingResponse)
async def simplify_text(
    request: TextProcessingRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Simplify text by converting it into easier-to-understand language while preserving the original meaning.
    
    This endpoint uses AI to rewrite complex text using simpler words and sentence structures,
    making it more accessible while maintaining the core message.
    """
    try:
        # Initialize the LLM for text simplification
        llm = get_llm()
        
        # Create simplification prompt
        simplification_prompt = f"""
You are a professional text simplifier. Rewrite the following text using simpler, easier-to-understand language while preserving the original meaning and key information.

Rules:
1. Use simpler words and shorter sentences
2. Maintain the original meaning and context
3. Keep important facts and details
4. Make it accessible to a broader audience
5. Preserve the tone and style as much as possible
6. Only return the simplified text, no explanations

Text to simplify:
{request.text}

Simplified text:"""

        # Get simplified text from LLM
        response = llm.invoke(simplification_prompt)
        simplified_text = response.strip()
        
        logger.info(f"Text simplification completed successfully")
        
        return TextProcessingResponse(
            success=True,
            message="Text simplified successfully",
            original_text=request.text,
            processed_text=simplified_text,
            processing_type="simplify"
        )
        
    except Exception as e:
        logger.error(f"Error during text simplification: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail="Text simplification failed. Please try again later."
        )

@book_router.post("/explain", response_model=TextProcessingResponse)
async def explain_text(
    request: TextProcessingRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Expand and elaborate on the input text by providing additional context, background, or clarification.
    
    This endpoint uses AI to generate a more detailed explanation of the ideas in the text,
    adding context, examples, and clarifications to help with understanding.
    """
    try:
        # Initialize the LLM for text explanation
        llm = get_llm()
        
        # Create explanation prompt
        explanation_prompt = f"""
You are an expert educator. Provide a comprehensive explanation of the following text that helps readers understand the concepts, context, and implications.

Rules:
1. Analyze the depth and complexity of the input text to determine appropriate explanation length
2. For simple concepts: provide clear, concise explanations with essential context
3. For complex concepts: provide detailed explanations with background, examples, and implications
4. Add relevant context, background information, and connections to broader concepts
5. Include examples, analogies, or illustrations when they enhance understanding
6. Use clear, accessible language while preserving the intellectual depth
7. Return only the explanation, no meta-commentary
8. The explanation should be no longer than 2x the given text length.

Text to explain:
{request.text}

Explanation:"""

        # Get explanation from LLM
        response = llm.invoke(explanation_prompt)
        explained_text = response.strip()
        
        logger.info(f"Text explanation completed successfully")
        
        return TextProcessingResponse(
            success=True,
            message="Text explanation completed successfully",
            original_text=request.text,
            processed_text=explained_text,
            processing_type="explain"
        )
        
    except Exception as e:
        logger.error(f"Error during text explanation: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail="Text explanation failed. Please try again later."
        )

@book_router.post("/summarize", response_model=TextProcessingResponse)
async def summarize_text(
    request: TextProcessingRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Generate a concise summary of the input text while preserving its key information and meaning.
    
    This endpoint uses AI to create a condensed version of the text that captures
    the essential points and main ideas in a more concise format.
    """
    try:
        # Initialize the LLM for text summarization
        llm = get_llm()
        
        # Create summarization prompt
        summarization_prompt = f"""
You are a professional summarizer. Create a concise summary of the following text that captures the key information, main points, and essential meaning.

Rules:
1. Identify and preserve the main ideas and key points
2. Remove unnecessary details while keeping important information
3. Maintain the original meaning and context
4. Use clear, concise language
5. Create a coherent summary that flows well
6. Focus on the most important aspects of the text
7. Only return the summary, no meta-commentary

Text to summarize:
{request.text}

Summary:"""

        # Get summary from LLM
        response = llm.invoke(summarization_prompt)
        summarized_text = response.strip()
        
        logger.info(f"Text summarization completed successfully")
        
        return TextProcessingResponse(
            success=True,
            message="Text summarization completed successfully",
            original_text=request.text,
            processed_text=summarized_text,
            processing_type="summarize"
        )
        
    except Exception as e:
        logger.error(f"Error during text summarization: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail="Text summarization failed. Please try again later."
        )

# ============================================================================
# STREAMING ENDPOINTS (Server-Sent Events)
# ============================================================================

@book_router.post("/chat/stream")
async def chat_stream(
    request: dict,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Stream chat responses using Server-Sent Events.
    """
    try:
        user_id = current_user["user_id"]
        user_message = request.get("message", "")
        context = request.get("context", "")
        book_id = request.get("book_id")
        
        if not user_message:
            raise HTTPException(status_code=400, detail="Message is required")
        
        async def generate_chat_stream():
            try:
                from utils.chat_agent_utils import agent_graph
                from langchain_core.messages import AIMessage
                
                # Retrieve book title from database if book_id is provided
                book_title = None
                if book_id:
                    try:
                        # Get database session
                        db_session = next(get_db())
                        try:
                            # Validate UUID format
                            book_uuid = uuid.UUID(book_id)
                            user_uuid = uuid.UUID(user_id)
                            
                            # Query for the book (check if user owns it or it's a demo book)
                            stmt = select(Book).where(Book.id == book_uuid).where(
                                (Book.user_id == user_uuid) | (Book.is_demo == True)
                            )
                            book = db_session.exec(stmt).first()
                            
                            if book:
                                book_title = book.title
                                logger.info(f"📚 STREAMING CHAT: Retrieved book title from database: {book_title}")
                            else:
                                logger.warning(f"⚠️ STREAMING CHAT: Book not found for book_id={book_id}, user_id={user_id}")
                        finally:
                            # Close the session
                            db_session.close()
                    except ValueError as e:
                        logger.error(f"❌ STREAMING CHAT: Invalid UUID format - book_id={book_id}, user_id={user_id}")
                        yield f"data: Error: Invalid book_id format\n\n"
                        return
                    except Exception as e:
                        logger.error(f"❌ STREAMING CHAT: Error retrieving book title: {str(e)}")
                        # Continue without book title rather than failing completely
                
                # Create thread_id based on whether book_id is provided
                thread_id = f"book_{user_id}_{book_id}" if book_id else f"book_{user_id}"
                
                config = {
                    "configurable": {
                        "thread_id": thread_id,
                        "user_id": user_id,
                        "book_id": book_id
                    }
                }
                
                # Prepare state with context and book_title
                state = {"messages": [{"role": "user", "content": user_message}]}
                if context:
                    state["context"] = context
                    logger.info(f"📝 STREAMING CHAT: Context provided (length: {len(context)} chars)")
                if book_title:
                    state["book_title"] = book_title
                    logger.info(f"📚 STREAMING CHAT: Book title retrieved: {book_title}")
                if book_id:
                    logger.info(f"📖 STREAMING CHAT: Book ID provided: {book_id}")
                
                # Stream the response using astream_events for proper chunking
                logger.info(f"🚀 Starting agent streaming for user: {user_id}")
                streamed_any_content = False
                
                async for event in agent_graph.astream_events(
                    state,
                    config,
                    version="v2"
                ):
                    logger.debug(f"📡 Event received: {event.get('event', 'unknown')} from node: {event.get('metadata', {}).get('langgraph_node', 'unknown')}")
                    
                    # Handle chat model streaming events
                    if event["event"] == "on_chat_model_stream":
                        node_name = event["metadata"].get("langgraph_node", "")
                        logger.debug(f"🎯 Chat model stream from node: {node_name}")
                        
                        try:
                            # Try different ways to access chunk content
                            chunk_content = None
                            
                            # Method 1: event["data"]["chunk"].content
                            if "data" in event and "chunk" in event["data"]:
                                chunk_obj = event["data"]["chunk"]
                                if hasattr(chunk_obj, 'content'):
                                    chunk_content = chunk_obj.content
                                elif isinstance(chunk_obj, dict) and 'content' in chunk_obj:
                                    chunk_content = chunk_obj['content']
                                elif isinstance(chunk_obj, str):
                                    chunk_content = chunk_obj
                            
                            # Method 2: Direct content access
                            if not chunk_content and "data" in event:
                                if "content" in event["data"]:
                                    chunk_content = event["data"]["content"]
                            
                            if chunk_content:  # Direct text chunk - preserve formatting
                                logger.debug(f"📝 Streaming chunk: {chunk_content[:50]}...")
                                yield f"data: {chunk_content}\n\n"
                                streamed_any_content = True
                            else:
                                logger.debug(f"🔍 Chunk structure: {event.get('data', {})}")
                                
                        except (KeyError, AttributeError) as e:
                            logger.warning(f"⚠️ Error accessing chunk content: {e}")
                            logger.debug(f"🔍 Event structure: {event}")
                            continue
                
                # If no content was streamed, fallback to regular astream
                if not streamed_any_content:
                    logger.warning("⚠️ No content streamed via astream_events, falling back to regular astream")
                    async for step in agent_graph.astream(state, config):
                        if "messages" in step and step["messages"]:
                            last_message = step["messages"][-1]
                            if isinstance(last_message, AIMessage) and hasattr(last_message, "content"):
                                yield f"data: {last_message.content}\n\n"
                
                yield "data: [DONE]\n\n"
                
            except Exception as e:
                logger.error(f"Error in chat streaming: {str(e)}")
                yield f"data: Error: {str(e)}\n\n"
        
        return StreamingResponse(
            generate_chat_stream(),
            media_type="text/plain",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Content-Type": "text/plain; charset=utf-8"
            }
        )
        
    except Exception as e:
        logger.error(f"Error in chat stream endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error during chat streaming")

@book_router.post("/translate/stream")
async def translate_text_stream(
    request: TranslationRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Stream translation responses using Server-Sent Events.
    """
    try:
        # Initialize the LLM for translation
        llm = get_llm()
        
        # Create translation prompt
        translation_prompt = f"""
You are a professional translator. Translate the following text from {request.current_language} to {request.to_language}.

Rules:
1. Translate contextually, not word-by-word - convey the exact meaning and intent
2. Use natural, fluent language that sounds native in the target language
3. Preserve the tone, style, and emotional impact of the original
4. Adapt cultural references and idioms appropriately for the target language
5. Only return the translated text, no explanations or additional text

Text to translate:
{request.text}

Translation:"""

        async def generate_translation_stream():
            try:
                async for chunk in llm.astream(translation_prompt):
                    if chunk:  # Direct text chunk - preserve formatting
                        yield f"data: {chunk}\n\n"
                
                yield "data: [DONE]\n\n"
                
            except Exception as e:
                logger.error(f"Error in translation streaming: {str(e)}")
                yield f"data: Error: {str(e)}\n\n"
        
        return StreamingResponse(
            generate_translation_stream(),
            media_type="text/plain",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Content-Type": "text/plain; charset=utf-8"
            }
        )
        
    except Exception as e:
        logger.error(f"Error in translation stream endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error during translation streaming")

@book_router.post("/simplify/stream")
async def simplify_text_stream(
    request: TextProcessingRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Stream text simplification responses using Server-Sent Events.
    """
    try:
        # Initialize the LLM for text simplification
        llm = get_llm()
        
        # Create simplification prompt
        simplification_prompt = f"""
You are a professional text simplifier. Rewrite the following text in simpler, easier-to-understand language while preserving the original meaning.

Rules:
1. Use simpler words and shorter sentences
2. Break down complex concepts into easier terms
3. Maintain the original meaning and intent
4. Make the text more accessible and readable
5. Only return the simplified text, no meta-commentary

Text to simplify:
{request.text}

Simplified text:"""

        async def generate_simplification_stream():
            try:
                async for chunk in llm.astream(simplification_prompt):
                    if chunk:  # Direct text chunk - preserve formatting
                        yield f"data: {chunk}\n\n"
                
                yield "data: [DONE]\n\n"
                
            except Exception as e:
                logger.error(f"Error in simplification streaming: {str(e)}")
                yield f"data: Error: {str(e)}\n\n"
        
        return StreamingResponse(
            generate_simplification_stream(),
            media_type="text/plain",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Content-Type": "text/plain; charset=utf-8"
            }
        )
        
    except Exception as e:
        logger.error(f"Error in simplification stream endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error during text simplification streaming")

@book_router.post("/explain/stream")
async def explain_text_stream(
    request: TextProcessingRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Stream text explanation responses using Server-Sent Events.
    """
    try:
        # Initialize the LLM for text explanation
        llm = get_llm()
        
        # Create explanation prompt
        explanation_prompt = f"""
You are an expert educator. Provide a comprehensive explanation of the following text that helps readers understand the concepts, context, and implications.

Rules:
1. Analyze the depth and complexity of the input text to determine appropriate explanation length
2. For simple concepts: provide clear, concise explanations with essential context
3. For complex concepts: provide detailed explanations with background, examples, and implications
4. Add relevant context, background information, and connections to broader concepts
5. Include examples, analogies, or illustrations when they enhance understanding
6. Use clear, accessible language while preserving the intellectual depth
7. Return only the explanation, no meta-commentary

Text to explain:
{request.text}

Explanation:"""

        async def generate_explanation_stream():
            try:
                async for chunk in llm.astream(explanation_prompt):
                    if chunk:  # Direct text chunk - preserve formatting
                        yield f"data: {chunk}\n\n"
                
                yield "data: [DONE]\n\n"
                
            except Exception as e:
                logger.error(f"Error in explanation streaming: {str(e)}")
                yield f"data: Error: {str(e)}\n\n"
        
        return StreamingResponse(
            generate_explanation_stream(),
            media_type="text/plain",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Content-Type": "text/plain; charset=utf-8"
            }
        )
        
    except Exception as e:
        logger.error(f"Error in explanation stream endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error during text explanation streaming")

@book_router.post("/summarize/stream")
async def summarize_text_stream(
    request: TextProcessingRequest,
    current_user: dict = Depends(jwt_authenticate)
):
    """
    Stream text summarization responses using Server-Sent Events.
    """
    try:
        # Initialize the LLM for text summarization
        llm = get_llm()
        
        # Create summarization prompt
        summarization_prompt = f"""
You are a professional summarizer. Create a concise summary of the following text that captures the key information, main points, and essential meaning.

Rules:
1. Identify and preserve the main ideas and key points
2. Remove unnecessary details while keeping important information
3. Maintain the original meaning and context
4. Use clear, concise language
5. Create a coherent summary that flows well
6. Focus on the most important aspects of the text
7. Only return the summary, no meta-commentary

Text to summarize:
{request.text}

Summary:"""

        async def generate_summarization_stream():
            try:
                async for chunk in llm.astream(summarization_prompt):
                    if chunk:  # Direct text chunk - preserve formatting
                        yield f"data: {chunk}\n\n"
                
                yield "data: [DONE]\n\n"
                
            except Exception as e:
                logger.error(f"Error in summarization streaming: {str(e)}")
                yield f"data: Error: {str(e)}\n\n"
        
        return StreamingResponse(
            generate_summarization_stream(),
            media_type="text/plain",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Content-Type": "text/plain; charset=utf-8"
            }
        )
        
    except Exception as e:
        logger.error(f"Error in summarization stream endpoint: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error during text summarization streaming")
