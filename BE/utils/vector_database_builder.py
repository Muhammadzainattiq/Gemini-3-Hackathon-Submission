import os
import logging
from typing import List, Optional, Tuple
from sqlmodel import Session, select, text
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEndpointEmbeddings
from langchain_core.documents import Document
from models.database_models import Book, BookEmbedding
from configurations.postgres_db import engine
from configurations.config import config
import uuid

logger = logging.getLogger(__name__)

class VectorDatabaseBuilder:
    """
    Builds and maintains the vector database for books using PostgreSQL with pgvector.
    """
    
    def __init__(self, chunk_size: int = None, chunk_overlap: int = None):
        """
        Initialize the vector database builder.
        
        Args:
            chunk_size: Size of text chunks for splitting (defaults to config value)
            chunk_overlap: Overlap between chunks (defaults to config value)
        """
        self.chunk_size = chunk_size or config.DEFAULT_CHUNK_SIZE
        self.chunk_overlap = chunk_overlap or config.DEFAULT_CHUNK_OVERLAP
        
        # Initialize embeddings
        self._setup_embeddings()
    
    def _setup_embeddings(self):
        """Setup Hugging Face Inference embeddings."""
        try:
            logger.info("🔄 Initializing Hugging Face Inference embeddings...")
            # Using model from config
            self.embeddings = HuggingFaceEndpointEmbeddings(
                model=config.EMBEDDING_MODEL
            )
            logger.info("✅ Hugging Face Inference embeddings initialized successfully")
            logger.info(f"📏 Using model: {config.EMBEDDING_MODEL} ({config.EMBEDDING_DIMENSIONS} dimensions)")
            logger.info(f"📏 Chunk size: {self.chunk_size}, Chunk overlap: {self.chunk_overlap}")
            
        except Exception as e:
            logger.error(f"Error setting up embeddings: {str(e)}")
            raise
    
    def load_pdf_document(self, pdf_path: str) -> List[Document]:
        """
        Load a PDF document and extract text with page information.
        
        Args:
            pdf_path: Path to the PDF file
            
        Returns:
            List of documents with page information
        """
        try:
            logger.info(f"📖 Loading PDF document: {pdf_path}")
            
            # Load PDF with page information
            loader = PyPDFLoader(pdf_path)
            documents = loader.load()
            
            logger.info(f"✅ Loaded {len(documents)} pages from PDF")
            
            # Add source file information to metadata and verify page numbers
            for i, doc in enumerate(documents):
                # PyPDFLoader uses 'page' key for page numbers (0-indexed)
                page_number = doc.metadata.get('page', i)
                doc.metadata.update({
                    "source_file": os.path.basename(pdf_path),
                    "file_path": pdf_path,
                    "page_number": page_number + 1  # Convert to 1-indexed for user display
                })
                
                # Log page information for verification
                logger.info(f"📄 Page {page_number + 1}: {len(doc.page_content)} characters")
                if i < 3:  # Log first 3 pages as samples
                    logger.info(f"📝 Page {page_number + 1} preview: {doc.page_content[:100]}...")
            
            return documents
            
        except Exception as e:
            logger.error(f"Error loading PDF: {str(e)}")
            raise
    
    def split_documents(self, documents: List[Document]) -> List[Document]:
        """
        Split documents into chunks using RecursiveCharacterTextSplitter.
        Preserves page numbers and assigns proper chunk numbers.
        
        Args:
            documents: List of documents to split
            
        Returns:
            List of document chunks with proper page and chunk numbering
        """
        logger.info(f"✂️ Splitting documents into chunks of size {self.chunk_size}...")
        
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            length_function=len,
            separators=["\n\n", "\n", " ", ""]
        )
        
        all_chunks = []
        total_chunks = 0
        
        # Process each page separately to maintain page numbers
        for doc in documents:
            page_number = doc.metadata.get('page', 0) + 1  # Convert to 1-indexed
            logger.info(f"📄 Processing page {page_number}...")
            
            # Split this page into chunks
            page_chunks = text_splitter.split_documents([doc])
            
            # Assign chunk numbers within this page
            for chunk_idx, chunk in enumerate(page_chunks):
                # Preserve original metadata and add chunk information
                chunk.metadata.update({
                    "page_number": page_number,
                    "chunk_number": chunk_idx,
                    "total_chunks_on_page": len(page_chunks)
                })
                all_chunks.append(chunk)
                total_chunks += 1
            
            logger.info(f"📄 Page {page_number}: Created {len(page_chunks)} chunks")
        
        logger.info(f"✅ Created {total_chunks} total chunks from {len(documents)} pages")
        
        # Log sample chunk info with page and chunk numbers
        if all_chunks:
            sample_chunk = all_chunks[0]
            page_num = sample_chunk.metadata.get('page_number', 'Unknown')
            chunk_num = sample_chunk.metadata.get('chunk_number', 'Unknown')
            logger.info(f"📝 Sample chunk (Page {page_num}, Chunk {chunk_num}): {len(sample_chunk.page_content)} characters")
            logger.info(f"📝 Sample chunk preview: {sample_chunk.page_content[:100]}...")
            logger.info(f"📝 Source file: {sample_chunk.metadata.get('source_file', 'Unknown')}")
        
        return all_chunks
    
    def generate_embeddings(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for a list of texts.
        
        Args:
            texts: List of text strings
            
        Returns:
            List of embedding vectors
        """
        try:
            logger.info(f"🔍 Generating embeddings for {len(texts)} texts...")
            embeddings = self.embeddings.embed_documents(texts)
            logger.info(f"✅ Generated {len(embeddings)} embeddings")
            
            # Verify embedding dimensions
            if embeddings:
                embedding_dim = len(embeddings[0])
                logger.info(f"📏 Embedding dimension: {embedding_dim}")
                if embedding_dim != config.EMBEDDING_DIMENSIONS:
                    logger.warning(f"⚠️ Expected {config.EMBEDDING_DIMENSIONS} dimensions, got {embedding_dim}")
            
            return embeddings
        except Exception as e:
            logger.error(f"Error generating embeddings: {str(e)}")
            raise
    
    def save_book_to_database(self, user_id: str, title: str, 
                            description: Optional[str], documents: List[Document]) -> str:
        """
        Save book and its embeddings to PostgreSQL database.
        
        Args:
            user_id: ID of the user who owns the book
            title: Title of the book
            description: Description of the book
            documents: List of document chunks with embeddings
            
        Returns:
            Book ID
        """
        try:
            logger.info(f"💾 Saving book '{title}' to database...")
            
            with Session(engine) as session:
                # Create book record
                book = Book(
                    user_id=uuid.UUID(user_id),
                    title=title,
                    description=description
                )
                
                session.add(book)
                session.commit()
                session.refresh(book)
                
                logger.info(f"✅ Created book record with ID: {book.id}")
                
                # Process documents in batches for better performance
                batch_size = 10
                total_docs = len(documents)
                
                for i in range(0, total_docs, batch_size):
                    batch = documents[i:i + batch_size]
                    
                    # Extract texts for embedding generation
                    texts = [doc.page_content for doc in batch]
                    
                    # Generate embeddings for this batch
                    embeddings = self.generate_embeddings(texts)
                    
                    # Create BookEmbedding records
                    for j, doc in enumerate(batch):
                        # Extract page and chunk numbers from metadata
                        page_no = doc.metadata.get('page_number', 1)  # Use 1-indexed page number
                        chunk_no = doc.metadata.get('chunk_number', 0)  # 0-indexed chunk number
                        
                        # Log the page and chunk information for verification
                        logger.info(f"💾 Saving: Page {page_no}, Chunk {chunk_no}, Content length: {len(doc.page_content)}")
                        
                        # Create embedding record
                        embedding_record = BookEmbedding(
                            book_id=book.id,
                            page_no=page_no,
                            chunk_no=chunk_no,
                            content=doc.page_content,
                            embedding=embeddings[j]
                        )
                        
                        session.add(embedding_record)
                    
                    # Commit batch
                    session.commit()
                    logger.info(f"📊 Processed batch {i//batch_size + 1}/{(total_docs + batch_size - 1)//batch_size}")
                    
                    # Log verification of saved data
                    if i == 0:  # Log first batch for verification
                        logger.info("🔍 Verifying first batch data:")
                        for j, doc in enumerate(batch[:3]):  # Check first 3 items
                            page_no = doc.metadata.get('page_number', 1)
                            chunk_no = doc.metadata.get('chunk_number', 0)
                            logger.info(f"  ✅ Page {page_no}, Chunk {chunk_no}: {doc.page_content[:50]}...")
                
                logger.info(f"🎉 Successfully saved book '{title}' with {total_docs} embeddings")
                
                # Verify that all chunks were saved with correct page numbers
                self._verify_saved_embeddings(session, book.id, total_docs)
                
                return str(book.id)
                
        except Exception as e:
            logger.error(f"Error saving book to database: {str(e)}")
            raise
    
    def _verify_saved_embeddings(self, session: Session, book_id: uuid.UUID, expected_count: int):
        """
        Verify that all embeddings were saved with correct page numbers.
        
        Args:
            session: Database session
            book_id: Book ID to verify
            expected_count: Expected number of embeddings
        """
        try:
            logger.info("🔍 Verifying saved embeddings...")
            
            # Get all embeddings for this book
            embeddings = session.exec(
                select(BookEmbedding).where(BookEmbedding.book_id == book_id)
            ).all()
            
            actual_count = len(embeddings)
            logger.info(f"📊 Expected: {expected_count} embeddings, Actual: {actual_count} embeddings")
            
            if actual_count != expected_count:
                logger.warning(f"⚠️ Mismatch in embedding count! Expected: {expected_count}, Actual: {actual_count}")
            
            # Group by page number to verify page distribution
            page_counts = {}
            for emb in embeddings:
                page_no = emb.page_no
                if page_no not in page_counts:
                    page_counts[page_no] = 0
                page_counts[page_no] += 1
            
            logger.info("📄 Page distribution:")
            for page_no in sorted(page_counts.keys()):
                chunk_count = page_counts[page_no]
                logger.info(f"  📄 Page {page_no}: {chunk_count} chunks")
            
            # Verify chunk numbering within each page
            for page_no in sorted(page_counts.keys()):
                page_embeddings = [emb for emb in embeddings if emb.page_no == page_no]
                chunk_numbers = [emb.chunk_no for emb in page_embeddings]
                chunk_numbers.sort()
                
                # Check if chunk numbers are sequential starting from 0
                expected_chunks = list(range(len(chunk_numbers)))
                if chunk_numbers != expected_chunks:
                    logger.warning(f"⚠️ Page {page_no}: Chunk numbers not sequential! Expected: {expected_chunks}, Actual: {chunk_numbers}")
                else:
                    logger.info(f"✅ Page {page_no}: Chunk numbering is correct ({len(chunk_numbers)} chunks)")
            
            logger.info("✅ Embedding verification completed")
            
        except Exception as e:
            logger.error(f"Error verifying embeddings: {str(e)}")
            # Don't raise here as this is just verification
    
    def process_pdf_book_embeddings_only(self, book_id: str, pdf_path: str) -> bool:
        """
        Process PDF embeddings for an existing book (background task).
        
        Args:
            book_id: ID of the existing book
            pdf_path: Path to the PDF file
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"🔄 Starting embedding processing for book ID: {book_id}")
            logger.info("=" * 60)
            
            # Step 1: Load PDF document
            logger.info("Step 1: Loading PDF document...")
            documents = self.load_pdf_document(pdf_path)
            
            if not documents:
                raise ValueError("No documents loaded from PDF")
            
            # Step 2: Split documents into chunks
            logger.info("\nStep 2: Splitting documents into chunks...")
            chunks = self.split_documents(documents)
            
            if not chunks:
                raise ValueError("No chunks created from documents")
            
            # Step 3: Save embeddings to database
            logger.info("\nStep 3: Saving embeddings to database...")
            self.save_embeddings_to_existing_book(book_id, chunks)
            
            logger.info(f"\n🎉 Embedding processing completed successfully!")
            logger.info(f"📚 Book ID: {book_id}")
            logger.info(f"📄 Total chunks: {len(chunks)}")
            
            return True
            
        except Exception as e:
            logger.error(f"Error processing PDF embeddings: {str(e)}")
            return False
    
    def save_embeddings_to_existing_book(self, book_id: str, documents: List[Document]) -> bool:
        """
        Save embeddings to an existing book in PostgreSQL database.
        
        Args:
            book_id: ID of the existing book
            documents: List of document chunks with embeddings
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"💾 Saving embeddings for book ID: {book_id}")
            
            with Session(engine) as session:
                # Verify book exists
                book = session.exec(select(Book).where(Book.id == uuid.UUID(book_id))).first()
                if not book:
                    raise ValueError(f"Book with ID {book_id} not found")
                
                logger.info(f"✅ Found book: {book.title}")
                
                # Process documents in batches for better performance
                batch_size = 10
                total_docs = len(documents)
                
                for i in range(0, total_docs, batch_size):
                    batch = documents[i:i + batch_size]
                    
                    # Extract texts for embedding generation
                    texts = [doc.page_content for doc in batch]
                    
                    # Generate embeddings for this batch
                    embeddings = self.generate_embeddings(texts)
                    
                    # Create BookEmbedding records
                    for j, doc in enumerate(batch):
                        # Extract page and chunk numbers from metadata
                        page_no = doc.metadata.get('page_number', 1)  # Use 1-indexed page number
                        chunk_no = doc.metadata.get('chunk_number', 0)  # 0-indexed chunk number
                        
                        # Log the page and chunk information for verification
                        logger.info(f"💾 Saving: Page {page_no}, Chunk {chunk_no}, Content length: {len(doc.page_content)}")
                        
                        # Create embedding record
                        embedding_record = BookEmbedding(
                            book_id=uuid.UUID(book_id),
                            page_no=page_no,
                            chunk_no=chunk_no,
                            content=doc.page_content,
                            embedding=embeddings[j]
                        )
                        
                        session.add(embedding_record)
                    
                    # Commit batch
                    session.commit()
                    logger.info(f"📊 Processed batch {i//batch_size + 1}/{(total_docs + batch_size - 1)//batch_size}")
                    
                    # Log verification of saved data
                    if i == 0:  # Log first batch for verification
                        logger.info("🔍 Verifying first batch data:")
                        for j, doc in enumerate(batch[:3]):  # Check first 3 items
                            page_no = doc.metadata.get('page_number', 1)
                            chunk_no = doc.metadata.get('chunk_number', 0)
                            logger.info(f"  ✅ Page {page_no}, Chunk {chunk_no}: {doc.page_content[:50]}...")
                
                logger.info(f"🎉 Successfully saved {total_docs} embeddings for book '{book.title}'")
                
                # Verify that all chunks were saved with correct page numbers
                self._verify_saved_embeddings(session, uuid.UUID(book_id), total_docs)
                
                return True
                
        except Exception as e:
            logger.error(f"Error saving embeddings to existing book: {str(e)}")
            return False

    def process_pdf_book(self, user_id: str, pdf_path: str, title: str, 
                        description: Optional[str] = None) -> str:
        """
        Complete pipeline to process a PDF book and save to database.
        
        Args:
            user_id: ID of the user who owns the book
            pdf_path: Path to the PDF file
            title: Title of the book
            description: Description of the book
            
        Returns:
            Book ID
        """
        try:
            logger.info("🚀 Starting PDF book processing pipeline...")
            logger.info("=" * 60)
            
            # Step 1: Load PDF document
            logger.info("Step 1: Loading PDF document...")
            documents = self.load_pdf_document(pdf_path)
            
            if not documents:
                raise ValueError("No documents loaded from PDF")
            
            # Step 2: Split documents into chunks
            logger.info("\nStep 2: Splitting documents into chunks...")
            chunks = self.split_documents(documents)
            
            if not chunks:
                raise ValueError("No chunks created from documents")
            
            # Step 3: Save to database with embeddings
            logger.info("\nStep 3: Saving to database with embeddings...")
            book_id = self.save_book_to_database(
                user_id=user_id,
                title=title,
                description=description,
                documents=chunks
            )
            
            logger.info(f"\n🎉 PDF book processing completed successfully!")
            logger.info(f"📚 Book ID: {book_id}")
            logger.info(f"📄 Total chunks: {len(chunks)}")
            
            return book_id
            
        except Exception as e:
            logger.error(f"Error processing PDF book: {str(e)}")
            raise
    
    def search_similar_content(self, book_id: str, query: str, limit: int = 5) -> List[dict]:
        """
        Search for similar content in a specific book using vector similarity.
        
        Args:
            book_id: ID of the book to search in
            query: Search query
            limit: Maximum number of results
            
        Returns:
            List of similar content with metadata
        """
        try:
            logger.info(f"🔍 Searching for similar content in book {book_id}...")
            
            # Generate embedding for the query
            query_embedding = self.embeddings.embed_query(query)
            
            with Session(engine) as session:
                # Use raw SQL for vector similarity search
                # This is a simplified version - you might want to use a more sophisticated approach
                from sqlalchemy import text
                
                # Get all embeddings for the book
                embeddings = session.exec(
                    select(BookEmbedding).where(BookEmbedding.book_id == uuid.UUID(book_id))
                ).all()
                
                if not embeddings:
                    logger.warning(f"No embeddings found for book {book_id}")
                    return []
                
                # Calculate similarities (simplified - in production, use proper vector operations)
                results = []
                for embedding in embeddings:
                    # Simple cosine similarity calculation
                    similarity = self._calculate_cosine_similarity(query_embedding, embedding.embedding)
                    results.append({
                        "id": str(embedding.id),
                        "content": embedding.content,
                        "page_no": embedding.page_no,
                        "chunk_no": embedding.chunk_no,
                        "similarity": similarity
                    })
                
                # Sort by similarity and return top results
                results.sort(key=lambda x: x["similarity"], reverse=True)
                return results[:limit]
                
        except Exception as e:
            logger.error(f"Error searching similar content: {str(e)}")
            raise
    
    def _calculate_cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        """
        Calculate cosine similarity between two vectors.
        
        Args:
            vec1: First vector
            vec2: Second vector
            
        Returns:
            Cosine similarity score
        """
        import math
        
        # Calculate dot product
        dot_product = sum(a * b for a, b in zip(vec1, vec2))
        
        # Calculate magnitudes
        magnitude1 = math.sqrt(sum(a * a for a in vec1))
        magnitude2 = math.sqrt(sum(a * a for a in vec2))
        
        # Calculate cosine similarity
        if magnitude1 == 0 or magnitude2 == 0:
            return 0
        
        return dot_product / (magnitude1 * magnitude2)
    
    def get_book_page_summary(self, book_id: str) -> dict:
        """
        Get a summary of pages and chunks for a book.
        
        Args:
            book_id: ID of the book
            
        Returns:
            Dictionary with page and chunk summary
        """
        try:
            with Session(engine) as session:
                # Get all embeddings for this book
                embeddings = session.exec(
                    select(BookEmbedding).where(BookEmbedding.book_id == uuid.UUID(book_id))
                ).all()
                
                if not embeddings:
                    return {"error": "No embeddings found for this book"}
                
                # Group by page
                page_summary = {}
                for emb in embeddings:
                    page_no = emb.page_no
                    if page_no not in page_summary:
                        page_summary[page_no] = {
                            "chunk_count": 0,
                            "chunks": [],
                            "total_content_length": 0
                        }
                    
                    page_summary[page_no]["chunk_count"] += 1
                    page_summary[page_no]["chunks"].append({
                        "chunk_no": emb.chunk_no,
                        "content_length": len(emb.content),
                        "content_preview": emb.content[:100] + "..." if len(emb.content) > 100 else emb.content
                    })
                    page_summary[page_no]["total_content_length"] += len(emb.content)
                
                # Sort chunks within each page
                for page_no in page_summary:
                    page_summary[page_no]["chunks"].sort(key=lambda x: x["chunk_no"])
                
                return {
                    "book_id": book_id,
                    "total_pages": len(page_summary),
                    "total_chunks": len(embeddings),
                    "page_summary": page_summary
                }
                
        except Exception as e:
            logger.error(f"Error getting book page summary: {str(e)}")
            return {"error": str(e)}

    def get_page_content(self, session: Session, user_id: str, book_id: str, page_no: int) -> Optional[str]:
        """Return the full content of a page for a specific user and book.
        
        Since pages are broken down into chunks, this function retrieves all chunks
        for the specified page and concatenates them to return the complete page content.
        """
        try:
            # Convert string IDs to UUID objects
            user_uuid = uuid.UUID(user_id)
            book_uuid = uuid.UUID(book_id)
            
            stmt = (
                select(BookEmbedding.content, BookEmbedding.chunk_no)
                .join(Book, BookEmbedding.book_id == Book.id)
                .where(Book.user_id == user_uuid)
                .where(Book.id == book_uuid)
                .where(BookEmbedding.page_no == page_no)
                .order_by(BookEmbedding.chunk_no)  # Order by chunk number to maintain sequence
            )

            results = session.exec(stmt).all()
            
            if not results:
                return None
            
            # Concatenate all chunks for the page
            page_content = ""
            for content, chunk_no in results:
                if chunk_no is not None:
                    # Add chunk separator for better readability
                    page_content += content + "\n\n"
                else:
                    # If chunk_no is None, just add the content
                    page_content += content
            
            # Remove trailing whitespace
            return page_content.strip()
            
        except Exception as e:
            logger.error(f"Error getting page content: {str(e)}")
            return None

    def get_page_chunk_info(self, session: Session, user_id: str, book_id: str, page_no: int) -> dict:
        """Get information about chunks for a specific page (useful for debugging)."""
        try:
            stmt = (
                select(BookEmbedding.id, BookEmbedding.chunk_no, BookEmbedding.content)
                .join(Book, BookEmbedding.book_id == Book.id)
                .where(Book.user_id == user_id)
                .where(Book.id == book_id)
                .where(BookEmbedding.page_no == page_no)
                .order_by(BookEmbedding.chunk_no)
            )

            results = session.exec(stmt).all()
            
            if not results:
                return {"page_no": page_no, "chunks": [], "total_chunks": 0}
            
            chunks_info = []
            for chunk_id, chunk_no, content in results:
                chunks_info.append({
                    "chunk_id": str(chunk_id),
                    "chunk_no": chunk_no,
                    "content_length": len(content),
                    "content_preview": content[:100] + "..." if len(content) > 100 else content
                })
            
            return {
                "page_no": page_no,
                "chunks": chunks_info,
                "total_chunks": len(chunks_info)
            }
            
        except Exception as e:
            logger.error(f"Error getting page chunk info: {str(e)}")
            return {"error": str(e)}

    def get_similar_chunks(
        self,
        session: Session,
        user_id: str,
        book_id: str,
        query_embedding: List[float],
        k: int = 5
    ) -> List[Tuple[str, float]]:
        """
        Return the top-k most similar chunks (by cosine similarity)
        from a user's specific book.
        """
        try:
            # Convert string IDs to UUID objects
            user_uuid = uuid.UUID(user_id)
            book_uuid = uuid.UUID(book_id)
            
            # Convert embedding to string format for PostgreSQL vector
            embedding_str = '[' + ','.join(map(str, query_embedding)) + ']'
            
            # Use string formatting to avoid parameter binding issues
            # Try using cosine similarity with proper vector casting
            sql_query = f"""
                SELECT e.content, 
                       (1 - (e.embedding <=> '{embedding_str}'::vector)) AS similarity
                FROM book_embeddings e
                JOIN books b ON e.book_id = b.id
                WHERE b.user_id = '{str(user_uuid)}' AND b.id = '{str(book_uuid)}'
                ORDER BY e.embedding <=> '{embedding_str}'::vector
                LIMIT {k}
            """
            
            logger.info(f"Executing SQL query for user {user_id}, book {book_id}")
            logger.info(f"SQL Query: {sql_query}")
            logger.info(f"Query embedding length: {len(query_embedding)}")
            logger.info(f"Embedding string: {embedding_str[:100]}...")
            
            sql = text(sql_query)
            
            # Execute the query without parameters
            result = session.execute(sql)
            rows = result.fetchall()

            logger.info(f"Found {len(rows)} similar chunks")
            if len(rows) == 0:
                logger.warning("No rows returned from query - checking if embeddings exist...")
                # Check if there are any embeddings for this book
                check_sql = text(f"SELECT COUNT(*) FROM book_embeddings e JOIN books b ON e.book_id = b.id WHERE b.user_id = '{str(user_uuid)}' AND b.id = '{str(book_uuid)}'")
                count_result = session.execute(check_sql)
                count = count_result.fetchone()
                logger.info(f"Total embeddings for this book: {count[0] if count else 0}")
            
            # Return content with actual similarity scores
            return [(r[0], r[1]) for r in rows]
        except Exception as e:
            logger.error(f"Error getting similar chunks: {str(e)}")
            logger.error(f"User ID: {user_id}, Book ID: {book_id}, K: {k}")
            return []
