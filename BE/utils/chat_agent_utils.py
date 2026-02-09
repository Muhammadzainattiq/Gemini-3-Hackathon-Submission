from configurations.db import chat_collection
from datetime import datetime, timezone
from langchain_core.messages import AIMessage
from agents.duoread_agent import graph as agent_graph
from configurations.postgres_db import get_db
from models.database_models import Book
from sqlmodel import Session, select
import uuid
import logging

logger = logging.getLogger(__name__)


def load_history(user_id: str, book_id: str = None):
    """Load user history from MongoDB for a specific user-book combination."""
    try:
        # Create a unique key for user-book combination
        if book_id:
            record_key = f"{user_id}_{book_id}"
        else:
            record_key = user_id  # Fallback for general user history
        
        record = chat_collection.find_one({"record_key": record_key})
        if record and "history" in record:
            return record["history"]
        return []
    except Exception as e:
        raise Exception(f"Error loading chat history: {e}")

def save_history(user_id: str, user_message: str, bot_messages: str, book_id: str = None):
    """Save user history to MongoDB for a specific user-book combination."""
    try:
        messages = load_history(user_id, book_id)
        created_at_time = datetime.now(timezone.utc)
        messages.append({"role": "user", "content": user_message, "created_at": created_at_time})
        messages.append({"role": "bot", "content": bot_messages, "created_at": created_at_time})
        
        # Create a unique key for user-book combination
        if book_id:
            record_key = f"{user_id}_{book_id}"
        else:
            record_key = user_id  # Fallback for general user history
        
        chat_collection.update_one(
            {"record_key": record_key}, 
            {"$set": {
                "history": messages,
                "user_id": user_id,
                "book_id": book_id,
                "record_key": record_key
            }}, 
            upsert=True
        )
    except Exception as e:
        raise Exception(f"Error saving chat history: {e}")

async def respond(user_id: str, user_message: str, context: str = None, book_id: str = None):
    """Respond using the book agent."""
    logger.info(f"🔄 BOOK AGENT: Starting response generation for user_id={user_id}")
    try:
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
                    
                    # Query for the book
                    stmt = select(Book).where(Book.id == book_uuid).where(Book.user_id == user_uuid)
                    book = db_session.exec(stmt).first()
                    
                    if book:
                        book_title = book.title
                        logger.info(f"📚 BOOK AGENT: Retrieved book title from database: {book_title}")
                    else:
                        logger.warning(f"⚠️ BOOK AGENT: Book not found for book_id={book_id}, user_id={user_id}")
                finally:
                    # Close the session
                    db_session.close()
            except ValueError as e:
                logger.error(f"❌ BOOK AGENT: Invalid UUID format - book_id={book_id}, user_id={user_id}")
                raise Exception(f"Invalid book_id or user_id format: {str(e)}")
            except Exception as e:
                logger.error(f"❌ BOOK AGENT: Error retrieving book title: {str(e)}")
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
        combined_response = ""
        
        # Prepare state with context and book_title
        state = {"messages": [{"role": "user", "content": user_message}]}
        if context:
            state["context"] = context
            logger.info(f"📝 BOOK AGENT: Context provided (length: {len(context)} chars)")
        if book_title:
            state["book_title"] = book_title
            logger.info(f"📚 BOOK AGENT: Book title retrieved: {book_title}")
        if book_id:
            logger.info(f"📖 BOOK AGENT: Book ID provided: {book_id}")
        
        for step in agent_graph.stream(
            state,
            stream_mode="values",
            config=config,
            ):
    
            if "messages" in step and step["messages"]:
                last_message = step["messages"][-1]
                if isinstance(last_message, AIMessage) and hasattr(last_message, "content"):
                    combined_response += last_message.content + "\n"
        
        logger.info(f"✅ BOOK AGENT: Response generated successfully (length: {len(combined_response)} chars)")
        return combined_response
    except Exception as e:
        logger.error(f"❌ BOOK AGENT ERROR: {str(e)}")
        raise Exception(f"Error generating response: {e}")