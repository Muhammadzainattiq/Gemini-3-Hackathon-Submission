from pydantic_settings import BaseSettings
import os
from dotenv import load_dotenv
load_dotenv()


class Config(BaseSettings):
    """It will automatically read environment variables into fields.
    """

    # API Keys
    GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY","")
    MONGODB_URI: str = os.getenv("MONGODB_URI","")
    POSTGRESQL_URI: str = os.getenv("POSTGRESQL_URI","")
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY","")
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM","")
    
    # Embedding and Chunking Configuration
    DEFAULT_CHUNK_SIZE: int = int(os.getenv("DEFAULT_CHUNK_SIZE", "800"))
    DEFAULT_CHUNK_OVERLAP: int = int(os.getenv("DEFAULT_CHUNK_OVERLAP", "80"))
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-mpnet-base-v2")
    EMBEDDING_DIMENSIONS: int = int(os.getenv("EMBEDDING_DIMENSIONS", "768"))
    


config = Config()
