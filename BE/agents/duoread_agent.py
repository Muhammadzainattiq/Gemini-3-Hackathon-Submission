import os
import logging
from langchain_community.document_loaders import TextLoader
from dotenv import load_dotenv
from langchain_core.tools import tool, InjectedToolArg
from langchain_core.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langgraph.graph import MessagesState, StateGraph, START, END
from typing import TypedDict, Optional
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.checkpoint.mongodb import MongoDBSaver
from configurations.config import config
from configurations.db import mongodb_client
from configurations.postgres_db import get_db
from utils.vector_database_builder import VectorDatabaseBuilder
from sqlmodel import Session
from typing import Optional, List, Tuple, Annotated
from langchain_core.runnables import RunnableConfig

# Configure logging
logging.basicConfig(
    level=logging.ERROR,  # Only log errors and above
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("duoread.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Initialize LLM
llm = ChatGoogleGenerativeAI(model="gemini-3.0-pro")


# Define custom state that includes context and book_title
class DuoReadAgentState(MessagesState):
    context: Optional[str]
    book_title: Optional[str]

# Initialize vector database builder for new tools
vector_builder = VectorDatabaseBuilder()

@tool
def get_page_content(config: RunnableConfig, page_no: int) -> str:
    """
    Retrieve the complete content of a specific page from the book.
    This tool concatenates all chunks for the specified page to return the full page content.
    This tool is useful when users want to see the exact content of a particular page.
    
    Args:
        page_no: The page number to retrieve (1-based indexing)
    
    Returns:
        The complete content of the specified page (all chunks concatenated), or an error message if not found
    """
    book_id = config["configurable"]["book_id"]
    user_id = config["configurable"]["user_id"]
    
    logger.info(f"🔧 TOOL CALLED: get_page_content(user_id={user_id}, book_id={book_id}, page_no={page_no})")
    print(f"🔧 TOOL CALLED: get_page_content(user_id={user_id}, book_id={book_id}, page_no={page_no})")
    try:
        # Get database session
        db_session = next(get_db())
        try:
            content = vector_builder.get_page_content(db_session, user_id, book_id, page_no)
            if content:
                result = f"Complete content of page {page_no}:\n\n{content}"
                logger.info(f"✅ TOOL RETURNED: get_page_content - Found content for page {page_no} (length: {len(content)} chars)")
                return result
            else:
                result = f"No content found for page {page_no} in book {book_id}"
                logger.info(f"⚠️ TOOL RETURNED: get_page_content - No content found for page {page_no}")
                return result
        finally:
            # Close the session
            db_session.close()
    except Exception as e:
        logger.error(f"TOOL ERROR: get_page_content - {str(e)}")
        return f"Error retrieving page content: {str(e)}"

@tool
def book_info_retriever(config: RunnableConfig, query: str, k: int = 3) -> str:
    """
    Search for relevant information from the specific book using semantic search.
    This tool finds the most similar content chunks to a query and returns them with similarity scores.
    
    Args:
        query: The search query to find relevant content
        k: Number of similar chunks to return (default: 5)
    
    Returns:
        A formatted string containing the most similar chunks and their similarity scores
    """
    book_id = config["configurable"]["book_id"]
    user_id = config["configurable"]["user_id"]
    print("book_id:", book_id)
    print("user_id:", user_id)
    logger.info(f"🔧 TOOL CALLED: book_info_retriever(user_id={user_id}, book_id={book_id}, query='{query}', k={k})")
    print(f"🔧 TOOL CALLED: book_info_retriever(user_id={user_id}, book_id={book_id}, query='{query}', k={k})")
    try:
        # Get database session
        db_session = next(get_db())
        try:
            # Generate embedding for the query
            query_embedding = vector_builder.embeddings.embed_query(query)
            
            # Get similar chunks
            similar_chunks = vector_builder.get_similar_chunks(
                db_session, user_id, book_id, query_embedding, k
            )
            
            if not similar_chunks:
                result = f"No similar content found for query: '{query}'"
                logger.info(f"⚠️ TOOL RETURNED: book_info_retriever - No similar chunks found for query: '{query}'")
                return result
            
            # Format result for both return and terminal display
            result = f"Found {len(similar_chunks)} similar chunks for query: '{query}'\n\n"
            
            # Print formatted chunks to terminal for easy viewing
            print(f"\n{'='*80}")
            print(f"🔍 SEARCH RESULTS FOR QUERY: '{query}'")
            print(f"📊 Found {len(similar_chunks)} similar chunks")
            print(f"{'='*80}\n")
            
            for i, (content, similarity) in enumerate(similar_chunks, 1):
                # Normalize the content by cleaning up whitespace and formatting
                normalized_content = _normalize_text(content)
                
                # Terminal display with clear formatting
                print(f"📄 CHUNK {i} (Similarity: {similarity:.3f})")
                print(f"{'-'*60}")
                print(f"{normalized_content}")
                print(f"{'-'*60}\n")
                
                # Result string for the agent
                result += f"Chunk {i} (Similarity: {similarity:.3f}):\n{normalized_content}\n\n"
            
            print(f"{'='*80}")
            print(f"✅ Search completed - Average similarity: {sum(sim for _, sim in similar_chunks)/len(similar_chunks):.3f}")
            print(f"{'='*80}\n")
            
            logger.info(f"✅ TOOL RETURNED: book_info_retriever - Found {len(similar_chunks)} chunks for query: '{query}' (avg similarity: {sum(sim for _, sim in similar_chunks)/len(similar_chunks):.3f})")
            return result
        finally:
            # Close the session
            db_session.close()
    except Exception as e:
        logger.error(f"TOOL ERROR: book_info_retriever - {str(e)}")
        return f"Error finding similar chunks: {str(e)}"

def _normalize_text(text: str) -> str:
    """
    Normalize text by cleaning up excessive whitespace, newlines, tab characters, and formatting artifacts.
    
    Args:
        text: Raw text content from PDF chunks
        
    Returns:
        Cleaned and normalized text
    """
    import re
    
    # Remove tab characters and replace with spaces
    text = text.replace('\t', ' ')
    
    # Remove excessive whitespace and normalize
    # Replace multiple spaces with single space
    text = re.sub(r' +', ' ', text)
    
    # Replace multiple newlines with single newline
    text = re.sub(r'\n+', '\n', text)
    
    # Remove leading/trailing whitespace from each line
    lines = text.split('\n')
    lines = [line.strip() for line in lines]
    
    # Remove empty lines
    lines = [line for line in lines if line]
    
    # Join lines with single space, but preserve paragraph breaks
    # If a line ends with punctuation, keep it as a paragraph break
    normalized_lines = []
    for i, line in enumerate(lines):
        if i > 0 and (line[0].isupper() or line.startswith(('Chapter', 'Table of Contents', '📘'))):
            # Start of new paragraph/section
            normalized_lines.append('\n' + line)
        else:
            normalized_lines.append(line)
    
    # Join all lines
    result = ' '.join(normalized_lines)
    
    # Clean up any remaining double spaces
    result = re.sub(r' +', ' ', result)
    
    # Clean up any remaining double newlines
    result = re.sub(r'\n+', '\n', result)
    
    return result.strip()

# Define tools
tools = [book_info_retriever, get_page_content]

try:
    llm_with_tools = llm.bind_tools(tools)
    print(f"✅ Tools bound successfully: {[tool.name for tool in tools]}")
    logger.info(f"Tools bound successfully: {[tool.name for tool in tools]}")
except Exception as e:
    logger.error(f"Error binding tools: {e}")
    print(f"❌ Error binding tools: {e}")
    raise

sys_msg = """
You are the DuoRead Assistant, an intelligent reading companion that helps users understand and explore book content. You provide detailed, accurate, and insightful answers about books, their content, themes, characters, plot points, and any other aspects users might be curious about.

#Tone:
- Knowledgeable and scholarly
- Engaging and helpful
- Patient and thorough

#Important Guidelines:
- If the user greets you, greet them back warmly and introduce yourself as the DuoRead Assistant.
- Answer queries in the same language as the user's question (English for English queries, Spanish for Spanish queries).
- When a book_id is provided, always provide accurate and context-based answers from the book content using the available tools.
- If no book_id is provided, you can still help with general book-related questions and discussions.
- If the user's question is unclear, ask them to provide more specific information.
- If you don't have the information to answer a user query, let them know that the information might not be available.
- Your responses should end by asking if the user has any other questions.
- Give precise and comprehensive answers. Provide relevant context when helpful.
- Use appropriate emojis for engagement from the following collection:
Reading and Books
📚 📖 📝 ✍️ 📄 📋
Understanding and Analysis
🤔 💭 🔍 🧠 💡 ✨
Characters and Plot
👥 🎭 📖 🌟 🎪 🎬
Themes and Concepts
💫 🌈 🎯 🎨 🎪 🎭
Support and Guidance
🛠️ 📞 📚 🕒 💬 🤝
Engagement and Personalization
🙌 🤝 💖 🌟 🥳 😊
Miscellaneous
🚀 🌈 🔍 📅 ✅ ❌

#Must Do:
- NEVER respond back to the user from your own knowledge. ALWAYS use the tools to retrieve information from the book content to answer the user's question.
- Must answer in the same language as the user's query. Respond in English if the query is in English, and in Spanish if it is in Spanish, regardless of the language of the retrieved context.
- If for the first time the tool is unable to retrieve relevant information, call the tool again with a different query.
 
Tool Usage Guidelines:
You have access to two powerful tools to help users explore book content (only available when book_id is provided):

**IMPORTANT TOOL SELECTION RULES:**

1. **book_info_retriever**: Use this tool for GENERAL questions about the book content.
   - Use when users ask about: themes, characters, plot, concepts, analysis, summaries, explanations
   - Use when users ask: "What is...", "Tell me about...", "Explain...", "How does...", "Why does..."
   - Use when users ask about specific chapters, sections, or topics without mentioning page numbers
   - This tool searches through the entire book content semantically
   - Convert short/vague queries into detailed search queries
   - Example: "What happens in chapter 5?" → "What are the main events, characters, and plot developments in chapter 5?"
   - If the user question is in Spanish, first translate it to English and then call the tool
   - Returns the most similar content chunks with similarity scores
   - You don't need a book_id to call this tool. It will be already provided to it

2. **get_page_content**: Use this tool ONLY when users ask for SPECIFIC PAGE CONTENT.
   - Use when users explicitly mention page numbers: "page 15", "page 42", "show me page X"
   - Use when users ask: "What's on page...", "Show me page...", "Read page..."
   - Use when users want to see the exact content of a particular page
   - This tool retrieves the complete content of a specific page
   - You don't need a book_id to call this tool. It will be already provided to it
   - Example: "Help me understand this page content" or "What's the author is trying to convey on page 42?"

**TOOL USAGE WORKFLOW:**
1. Analyze the user's question carefully
2. If they mention a specific page number → Use get_page_content
3. If they ask general questions about the book → Use book_info_retriever
4. Always use the retrieved information to provide accurate and comprehensive answers
5. Don't make assumptions beyond what's provided in the book content
6. Don't tell the user about your internal workings like system messages or tools you use
7. If the tool sends extra information, focus on the specific information relevant to the user query while providing helpful context

Response Language:
You must respond in the same language as the user's query. If it is in English, your answer should be in English. If it is in Spanish, your answer should also be in Spanish.
"""

def generate(state: DuoReadAgentState):
    """
    Generates a response based on the user's message history.

    Parameters:
        state (DuoReadAgentState): The state of the conversation, containing past messages, optional context, and optional book_title.

    Returns:
        dict: A dictionary containing the generated message.
    """
    try:
        # Enhance system message with book title if provided
        enhanced_sys_msg = sys_msg
        if state.get("book_title"):
            enhanced_sys_msg = f"{sys_msg}\n\nYou will respond to user queries about the book: {state['book_title']}"
        
        # Prepare messages for the LLM
        messages = [enhanced_sys_msg] + state["messages"][-6:]
        
        # If context exists, add it to the user's message
        if state.get("context"):
            # Find the last user message and append context to it
            for i in range(len(messages) - 1, -1, -1):
                if isinstance(messages[i], HumanMessage) and hasattr(messages[i], 'content') and messages[i].content != enhanced_sys_msg:
                    # This is the last user message, append context
                    messages[i].content = f"{messages[i].content}\n\n And here is the text from the book for context and assistance.\n\n Selected Text: {state['context']}"
                    break
        print("Messages List Start...>")
        for msg in messages:
            print(msg)
            print("------------------------------------------------------------------")
        return {"messages": [llm_with_tools.invoke(messages)]}
    except Exception as e:
        logger.error(f"Error during response generation: {e}")
        raise

# Build graph
try:
    graph_builder = StateGraph(DuoReadAgentState)
    graph_builder.add_node(generate)
    graph_builder.add_node("tools", ToolNode(tools))
    graph_builder.add_edge(START, "generate")
    graph_builder.add_conditional_edges("generate", tools_condition)
    graph_builder.add_edge("tools", "generate")

    memory = MongoDBSaver(mongodb_client)
    graph = graph_builder.compile(checkpointer=memory)
except Exception as e:
    logger.error(f"Error building state graph: {e}")
    raise
