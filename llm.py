"""llm.py — Shared Groq model helpers."""

import os
import re
import json
from pathlib import Path
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

load_dotenv(Path(__file__).parent / ".env")


def make_llm(temperature: float = 0.3, max_tokens: int = 800):
    return ChatGroq(model=os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b"),
                    temperature=temperature, max_tokens=max_tokens)


def strip_thinking(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    return re.sub(r"^.*?</think>", "", text, flags=re.S).strip()


def ask(system: str, human: str, temperature: float = 0.3, max_tokens: int = 800, **values) -> str:
    """Run one prompt. {placeholders} in system/human are filled from values."""
    chain = ChatPromptTemplate.from_messages([("system", system), ("human", human)]) \
        | make_llm(temperature, max_tokens) | StrOutputParser()
    return strip_thinking(chain.invoke(values))


def ask_json(system: str, human: str, default, **values):
    """Like ask(), but parse the first JSON object/array in the reply; default on failure."""
    try:
        text = ask(system, human, temperature=0.1, **values)
        match = re.search(r"(\{.*\}|\[.*\])", text, flags=re.S)
        return json.loads(match.group(1)) if match else default
    except Exception as e:
        print(f"[LLM] JSON step failed, using fallback: {e}")
        return default
