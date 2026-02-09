from fastapi import BackgroundTasks, Depends, APIRouter
from fastapi.responses import JSONResponse
from datetime import datetime, timezone
from models.chat_model import ChatRequest, DeleteChatRequest
from utils.jwt_auth import jwt_authenticate
from configurations.db import chat_collection, checkpoint_writes_collection, checkpoints_collection, deleted_chat_collection
from utils.chat_agent_utils import respond, save_history
from dotenv import load_dotenv

load_dotenv()

chat_router = APIRouter()

@chat_router.post("/api/chat")
async def chat_endpoint(chat_request: ChatRequest, background_tasks: BackgroundTasks, current_user: dict = Depends(jwt_authenticate)):
    """Chat endpoint for the book agent."""
    try:
        # Get user_id from authenticated user instead of request
        user_id = current_user["user_id"]
        user_message = chat_request.message
        context = chat_request.context
        book_id = chat_request.book_id
        
        print(f"🤖 BOOK AGENT CALLED: for user_id={user_id}")
        if book_id:
            print(f"📚 BOOK CONTEXT: book_id={book_id}")
        
        bot_response = await respond(user_id, user_message, context, book_id)
        background_tasks.add_task(save_history, user_id, user_message, bot_response, book_id)
        
        print(f"✅ BOOK AGENT RESPONSE: completed successfully")
        return JSONResponse(status_code=200, content={"response": bot_response, "agent_type": "book"})
    except Exception as e:
        print(f"❌ BOOK AGENT ERROR: Error while working on chat request: {str(e)}")
        return JSONResponse(status_code=500, content={"error": "We are facing an error. Please try again later."})

@chat_router.get("/api/chatHistory")
async def get_chat_history(book_id: str = None, current_user: dict = Depends(jwt_authenticate)):
    """Get chat history for a specific user-book combination."""
    try:
        # Get user_id from authenticated user
        user_id = current_user["user_id"]
        
        # Create a unique key for user-book combination
        if book_id:
            record_key = f"{user_id}_{book_id}"
        else:
            record_key = user_id  # Fallback for general user history
        
        record = chat_collection.find_one({"record_key": record_key})
        if not record or "history" not in record:
            return JSONResponse(status_code=200, content={"history": [], "agent_type": "book"})
        history = [
            {"role": msg["role"], "content": msg["content"]} for msg in record["history"]
        ]
        history.reverse()
        return JSONResponse(status_code=200, content={"history": history, "agent_type": "book"})
    except Exception as e:
        print("Error while working on chatHistory request: ", str(e))
        return JSONResponse(status_code=500, content={"error": "We are facing an error. Please try again later."})

@chat_router.delete("/api/chat")
async def delete_and_archive_chat(delete_request: DeleteChatRequest, current_user: dict = Depends(jwt_authenticate)):
    """Delete chat history for a specific user-book combination."""
    try:
        # Get user_id from authenticated user instead of request
        user_id = current_user["user_id"]
        book_id = delete_request.book_id
        
        # Create a unique key for user-book combination
        record_key = f"{user_id}_{book_id}"
        
        record = chat_collection.find_one({"record_key": record_key})

        if not record or "history" not in record:
            return JSONResponse(status_code=404, content={"message": f"Chat history not found for user {user_id} and book {book_id}", "agent_type": "book"})

        if not record["history"]:
            return JSONResponse(status_code=200, content={"message": "Chat history is already reset", "agent_type": "book"})

        try:
            # Clean up checkpoints for the specific thread
            thread_id = f"book_{user_id}_{book_id}"
            checkpoint_writes_collection.delete_many({"thread_id": thread_id})
            checkpoints_collection.delete_many({"thread_id": thread_id})
        except Exception as e:
            print("error while deleting checkpoints=", e)
        
        # Archive the record before deletion
        record["deleted_at"] = datetime.now(timezone.utc)
        record.pop("_id", None)
        deleted_chat_collection.insert_one(record)
        
        # Clear the history for this specific user-book combination
        chat_collection.update_one({"record_key": record_key}, {"$set": {"history": []}})

        return JSONResponse(status_code=200, content={"message": f"Chat history reset successfully for user {user_id} and book {book_id}.", "agent_type": "book"})
    except Exception as e:
        print("Error while working on chat delete request: ", str(e))
        return JSONResponse(status_code=500, content={"error": "We are facing an error. Please try again later."})
