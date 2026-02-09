from langchain_google_genai import ChatGoogleGenerativeAI
import os


def get_chat_llm(
    temperature: float = 0.7,
    max_tokens: int = 2000,
    model: str = "gemini-3.0-pro",
    **kwargs
):
    """
    Initialize and return a LangChain Google Generative AI chat model instance,
    allowing temperature, max_tokens, model, and other parameters to be set.

    Args:
        temperature (float, optional): Sampling temperature for the model. Defaults to 0.7.
        max_tokens (int, optional): Maximum tokens to generate. Defaults to None.
        model (str, optional): Google Generative AI model name. Defaults to "gemini-3.0-pro".
        **kwargs: Additional optional parameters to pass to the model constructor.

    Returns:
        An instance of the Google Generative AI chat model.
    """
    # Ensure GOOGLE_API_KEY is set in environment variables before calling this function
    llm = ChatGoogleGenerativeAI(
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        **kwargs
    )
    return llm

def get_llm(
    temperature: float = 0.7,
    max_tokens: int = 2000,
    model: str = "gemini-3.0-pro",
    **kwargs
):
    """
    Initialize and return a LangChain Google Generative AI chat model instance,
    allowing temperature, max_tokens, model, and other parameters to be set.

    Args:
        temperature (float, optional): Sampling temperature for the model. Defaults to 0.7.
        max_tokens (int, optional): Maximum tokens to generate. Defaults to None.
        model (str, optional): Google Generative AI model name. Defaults to "gemini-3.0-pro".
        **kwargs: Additional optional parameters to pass to the model constructor.

    Returns:
        An instance of the Google Generative AI chat model.
    """
    # Ensure GOOGLE_API_KEY is set in environment variables before calling this function
    llm = ChatGoogleGenerativeAI(
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        **kwargs
    )
    return llm



def get_chat_llm_with_tools(
    temperature: float = 0.7,
    tools: list = [],
    **kwargs
):
    llm = get_chat_llm(temperature=temperature, **kwargs)
    return llm.bind_tools(tools)
