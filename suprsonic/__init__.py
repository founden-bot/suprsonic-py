"""
Suprsonic Python SDK.

Usage:
    from suprsonic import Suprsonic

    client = Suprsonic("omk_your_key_here")

    # Individual capabilities
    result = client.search("latest AI funding rounds")
    result = client.scrape("https://example.com")
    result = client.emails.find(first_name="Yuma", last_name="Heymans", domain="o-mega.ai")
    result = client.profiles.find(first_name="John", last_name="Doe", company="Stripe")

    # Or use the meta API for any capability
    result = client.run("search", query="latest AI news", mode="ai")
"""

from suprsonic._version import __version__ as __version__
from suprsonic.client import AsyncSuprsonic, Suprsonic, SuprsonicError, SuprsonicResult
from suprsonic.dropin import FirecrawlApp, GoogleSearch, TavilyClient
from suprsonic.integrations import (
    SUPRSONIC_DROP_IN_URLS,
    as_agent_framework_tools,
    as_agno_tools,
    as_autogen_tools,
    as_beeai_tools,
    as_crewai_tools,
    as_dspy_tools,
    as_google_adk_tools,
    as_langchain_tools,
    as_langgraph_tool_node,
    as_llamaindex_tools,
    as_openai_tools,
    as_pydantic_ai_tools,
    as_semantic_kernel_plugin,
    as_smolagents_tools,
    as_strands_tools,
    load_llamaindex_documents,
    make_tool_functions,
    register_pydantic_ai_tools,
)

__all__ = [
    "AsyncSuprsonic",
    "FirecrawlApp",
    "GoogleSearch",
    "SUPRSONIC_DROP_IN_URLS",
    "Suprsonic",
    "SuprsonicError",
    "SuprsonicResult",
    "TavilyClient",
    "as_agent_framework_tools",
    "as_agno_tools",
    "as_autogen_tools",
    "as_beeai_tools",
    "as_crewai_tools",
    "as_dspy_tools",
    "as_google_adk_tools",
    "as_langchain_tools",
    "as_langgraph_tool_node",
    "as_llamaindex_tools",
    "as_openai_tools",
    "as_pydantic_ai_tools",
    "as_semantic_kernel_plugin",
    "as_smolagents_tools",
    "as_strands_tools",
    "load_llamaindex_documents",
    "make_tool_functions",
    "register_pydantic_ai_tools",
]
