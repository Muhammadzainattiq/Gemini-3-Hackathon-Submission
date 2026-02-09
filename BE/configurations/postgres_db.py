from sqlmodel import SQLModel, create_engine, Session
from .config import config
import logging

logger = logging.getLogger(__name__)

# Create PostgreSQL engine
try:
    print("🔗 Connecting to PostgreSQL database...")
    # Ensure we use psycopg2-binary driver
    postgres_url = config.POSTGRESQL_URI
    print(f"📡 Database URL: {postgres_url[:20]}...")  # Show first 20 chars for security
    
    if not postgres_url.startswith("postgresql+psycopg2://"):
        postgres_url = postgres_url.replace("postgresql://", "postgresql+psycopg2://")
    
    engine = create_engine(
        postgres_url,
        pool_pre_ping=True,
        pool_recycle=300,
        echo=False,  # Set to True for SQL query logging
        connect_args={"options": "-c timezone=utc"}
    )
    
    print("✅ PostgreSQL database connection established successfully")
    logger.info("PostgreSQL database connection established successfully")
    
except Exception as e:
    print(f"❌ Failed to establish PostgreSQL database connection: {e}")
    logger.error(f"Failed to establish PostgreSQL database connection: {e}")
    raise

def create_tables():
    """Create all database tables."""
    try:
        print("📋 Importing database models...")
        # Import all models to ensure they are registered with SQLModel
        from models.database_models import User, Book, BookEmbedding
        print("✅ Models imported successfully")
        
        print("🔨 Creating database tables...")
        # Create all tables
        SQLModel.metadata.create_all(engine)
        print("✅ Database tables created successfully")
        logger.info("Database tables created successfully")
        
    except Exception as e:
        print(f"❌ Error creating database tables: {e}")
        logger.error(f"Error creating database tables: {e}")
        raise

# Dependency to get database session
def get_db():
    with Session(engine) as session:
        yield session
