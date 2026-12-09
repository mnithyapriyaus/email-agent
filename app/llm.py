"""One place to create the model, so every agent uses the same settings.
Switch provider in .env with LLM_PROVIDER=groq or LLM_PROVIDER=gemini.
"""
import os

from dotenv import load_dotenv

load_dotenv(override=True)


def get_llm(temperature: float = 0.0):
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()

    if provider == "groq":
        from langchain_groq import ChatGroq
        if not os.getenv("GROQ_API_KEY"):
            raise RuntimeError("GROQ_API_KEY is missing - check your .env file")
        return ChatGroq(
            model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            temperature=temperature, timeout=30, max_retries=2,
        )

    from langchain_google_genai import ChatGoogleGenerativeAI
    if not os.getenv("GOOGLE_API_KEY"):
        raise RuntimeError("GOOGLE_API_KEY is missing - check your .env file")
    return ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        temperature=temperature, timeout=30, max_retries=2,
    )


def structured(llm, schema):
    """Make the model answer in the shape of a Pydantic schema.

    Groq: use 'json_schema' mode, because the default tool-calling mode fails
    when the model answers with plain JSON (error 'tool_use_failed').
    Gemini and test fakes: use the default mode.
    """
    if type(llm).__name__ == "ChatGroq":
        runnable = llm.with_structured_output(schema, method="json_schema")
    else:
        runnable = llm.with_structured_output(schema)
    # Models sometimes return the schema's description instead of filling it in.
    # Asking once more almost always fixes it. (Fakes used in tests have no with_retry.)
    if hasattr(runnable, "with_retry"):
        runnable = runnable.with_retry(stop_after_attempt=2)
    return runnable
