"""
Language detection utilities for books
"""

import logging
from typing import Optional
from langdetect import detect, DetectorFactory, LangDetectException
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

logger = logging.getLogger(__name__)

# Set seed for consistent results
DetectorFactory.seed = 0

def detect_book_language(pdf_path: str, sample_size: int = 1000) -> Optional[str]:
    """
    Detect the language of a book from its PDF content.
    
    Args:
        pdf_path: Path to the PDF file
        sample_size: Number of characters to sample for detection (default: 1000)
    
    Returns:
        Detected language code (e.g., 'en', 'es', 'fr') or None if detection fails
    """
    try:
        logger.info(f"🔍 Detecting language for book: {pdf_path}")
        
        # Load PDF and extract text
        loader = PyPDFLoader(pdf_path)
        documents = loader.load()
        
        if not documents:
            logger.warning("No documents found in PDF")
            return None
        
        # Combine all text content
        full_text = ""
        for doc in documents:
            full_text += doc.page_content + " "
        
        # Clean and prepare text for detection
        full_text = full_text.strip()
        
        if not full_text:
            logger.warning("No text content found in PDF")
            return None
        
        # Take a sample of the text for detection (first part is usually most representative)
        sample_text = full_text[:sample_size]
        
        # Remove extra whitespace and newlines
        sample_text = " ".join(sample_text.split())
        
        if len(sample_text) < 50:  # Need minimum text for detection
            logger.warning("Insufficient text for language detection")
            return None
        
        # Detect language
        detected_language = detect(sample_text)
        
        logger.info(f"✅ Detected language: {detected_language}")
        return detected_language
        
    except LangDetectException as e:
        logger.error(f"Language detection failed: {e}")
        return None
    except Exception as e:
        logger.error(f"Error during language detection: {e}")
        return None

def get_language_name(language_code: str) -> str:
    """
    Convert language code to full language name.
    
    Args:
        language_code: ISO 639-1 language code (e.g., 'en', 'es', 'fr')
    
    Returns:
        Full language name (e.g., 'English', 'Spanish', 'French')
    """
    language_map = {
        'en': 'English',
        'es': 'Spanish',
        'fr': 'French',
        'de': 'German',
        'it': 'Italian',
        'pt': 'Portuguese',
        'ru': 'Russian',
        'ja': 'Japanese',
        'ko': 'Korean',
        'zh': 'Chinese',
        'ar': 'Arabic',
        'hi': 'Hindi',
        'nl': 'Dutch',
        'sv': 'Swedish',
        'da': 'Danish',
        'no': 'Norwegian',
        'fi': 'Finnish',
        'pl': 'Polish',
        'tr': 'Turkish',
        'he': 'Hebrew',
        'th': 'Thai',
        'vi': 'Vietnamese',
        'id': 'Indonesian',
        'ms': 'Malay',
        'tl': 'Filipino',
        'uk': 'Ukrainian',
        'cs': 'Czech',
        'hu': 'Hungarian',
        'ro': 'Romanian',
        'bg': 'Bulgarian',
        'hr': 'Croatian',
        'sk': 'Slovak',
        'sl': 'Slovenian',
        'et': 'Estonian',
        'lv': 'Latvian',
        'lt': 'Lithuanian',
        'el': 'Greek',
        'is': 'Icelandic',
        'ga': 'Irish',
        'cy': 'Welsh',
        'mt': 'Maltese',
        'eu': 'Basque',
        'ca': 'Catalan',
        'gl': 'Galician',
        'af': 'Afrikaans',
        'sw': 'Swahili',
        'zu': 'Zulu',
        'xh': 'Xhosa',
        'yo': 'Yoruba',
        'ig': 'Igbo',
        'ha': 'Hausa',
        'am': 'Amharic',
        'bn': 'Bengali',
        'gu': 'Gujarati',
        'kn': 'Kannada',
        'ml': 'Malayalam',
        'mr': 'Marathi',
        'ne': 'Nepali',
        'pa': 'Punjabi',
        'si': 'Sinhala',
        'ta': 'Tamil',
        'te': 'Telugu',
        'ur': 'Urdu'
    }
    
    return language_map.get(language_code.lower(), language_code.title())
