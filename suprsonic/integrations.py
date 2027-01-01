"""Drop-in base URLs and zero-dependency agent framework wrappers for Suprsonic.

Supports LangChain, LangGraph, CrewAI, LlamaIndex, Microsoft AutoGen/AG2, Microsoft
Agent Framework, Semantic Kernel, OpenAI Agents SDK, PydanticAI, Hugging Face smolagents,
Agno, Google ADK, AWS Strands Agents, DSPy and IBM BeeAI without requiring any framework
package at import time. Framework imports
happen lazily when the corresponding helper is called.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from suprsonic._version import __version__
from suprsonic.client import Suprsonic

SUPRSONIC_DROP_IN_URLS: dict[str, str] = {
    "serpapi": "https://suprsonic.ai/v1/serpapi",
    "email_validation": "https://suprsonic.ai/v1/email-validation",
    "pdl": "https://suprsonic.ai/v1/pdl",
    "builtwith": "https://suprsonic.ai/v1/builtwith",
    "firecrawl": "https://suprsonic.ai/v1/firecrawl",
    "hunter": "https://suprsonic.ai/v1/hunter",
    "tavily": "https://suprsonic.ai/v1/tavily",
    "exa": "https://suprsonic.ai/v1/exa",
    "apify": "https://suprsonic.ai/v1/apify",
}


def _resolve_client(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
    client_name: str | None = None,
) -> Suprsonic:
    """The client every tool calls through: the one passed in, else a new one, which finds its key by itself.

    A new client names the framework it serves in its User-Agent (`client_name`, such as `suprsonic-llamaindex/0.3.9`),
    so the calls a framework's builders make are told apart from plain SDK calls."""
    if client is not None:
        return client
    return Suprsonic(api_key=api_key, base_url=base_url, client_name=client_name)


def _framework_agent(framework: str) -> str:
    """The product token an adapter's calls carry, as `suprsonic-<framework>/<sdk version>`."""
    return f"suprsonic-{framework}/{__version__}"


def _format_result(res: Any) -> str:
    payload = res.data if res.success else {"error": res.error or "Request failed"}
    return json.dumps(payload, ensure_ascii=False)


def make_tool_functions(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
    client_name: str | None = None,
) -> dict[str, Callable[..., str]]:
    """Build plain typed Python callables for Suprsonic's core capabilities.

    Each one has a Google-style docstring with an `Args:` section, which every framework that reads tool schemas from
    docstrings (LlamaIndex, smolagents, Google ADK, PydanticAI, Strands, Agno) turns into argument descriptions."""
    sdk = _resolve_client(api_key, client=client, base_url=base_url, client_name=client_name)

    def suprsonic_search(query: str, mode: str = "serp", vertical: str = "web", country: str = "us") -> str:
        """Search Google (web, news, scholar, shopping, Maps places or place reviews) through Suprsonic.

        Args:
            query: What to search for, as a person would type it into Google.
            mode: "serp" for raw Google results ($3 per 1,000), "ai" for a cited answer, "deep" for both.
            vertical: One of "web", "news", "scholar", "shopping", "maps" (places, $6 per 1,000) or "reviews".
            country: Two-letter country code whose Google results to return, such as "us" or "de".
        """
        return _format_result(sdk.run("search", query=query, mode=mode, vertical=vertical, country=country))

    def suprsonic_scrape(url: str, mode: str = "fast", output: str = "markdown") -> str:
        """Read a public web page and return its content as clean, LLM-ready Markdown.

        Args:
            url: The full address of the page, starting with https://.
            mode: "fast" (static HTML, $1 per 1,000), "standard" (renders JavaScript) or "thorough" (anti-bot).
            output: "markdown", "html" or "raw_html".
        """
        return _format_result(sdk.run("scrape", url=url, mode=mode, output=output))

    def suprsonic_research(query: str, depth: str = "standard", max_sources: int = 10) -> str:
        """Research a question across many web sources and return a synthesized answer with citations.

        Args:
            query: The question or topic to research.
            depth: "standard", "deep" or "comprehensive".
            max_sources: The most sources to read, from 1 to 30.
        """
        return _format_result(sdk.run("research", query=query, depth=depth, max_sources=max_sources))

    def suprsonic_find_email(first_name: str, last_name: str, domain: str) -> str:
        """Find a person's verified work email from their name and company domain (a miss costs nothing).

        Args:
            first_name: The person's first name.
            last_name: The person's last name.
            domain: The company's web domain, such as "stripe.com".
        """
        return _format_result(sdk.run("emails", first_name=first_name, last_name=last_name, domain=domain))

    def suprsonic_verify_email(email: str) -> str:
        """Check whether an email address takes mail: syntax, MX records, mailbox, disposable and role addresses.

        Args:
            email: The email address to check.
        """
        return _format_result(sdk.run("email-verify", email=email))

    def suprsonic_enrich_company(domain: str) -> str:
        """Look up a company by its domain: name, headcount, industry, headquarters and social profiles.

        Args:
            domain: The company's web domain, such as "notion.so".
        """
        return _format_result(sdk.run("companies", domain=domain))

    def suprsonic_site_intel(domain: str, mode: str = "overview") -> str:
        """Inspect a website: its technology stack, WHOIS, DNS, security headers or subdomains.

        Args:
            domain: The website's domain, such as "vercel.com".
            mode: "overview", "tech-stack", "whois", "dns", "security" or "subdomains".
        """
        return _format_result(sdk.run("site-intel", domain=domain, mode=mode))

    def suprsonic_screenshot(url: str, full_page: bool = False) -> str:
        """Capture a rendered screenshot of a web page and return a link to the image.

        Args:
            url: The full address of the page, starting with https://.
            full_page: True to capture the whole scrolling page, False for the first screen only.
        """
        return _format_result(sdk.run("screenshot", url=url, full_page=full_page))

    def suprsonic_transcribe(audio_url: str, language: str = "en", speaker_labels: bool = True) -> str:
        """Transcribe an audio file, a video file or a YouTube video, with timestamps and speaker labels.

        Args:
            audio_url: A public link to the audio or video file, or a YouTube video address.
            language: The spoken language as a code, such as "en" or "es".
            speaker_labels: True to label who speaks when.
        """
        return _format_result(
            sdk.run("transcribe", audio_url=audio_url, language=language, speaker_labels=speaker_labels)
        )

    def suprsonic_tts(text: str, voice_model: str = "", encoding: str = "mp3") -> str:
        """Turn text into natural-sounding speech and return a link to the audio.

        Args:
            text: The words to speak.
            voice_model: A voice name to use, or an empty string for the default voice.
            encoding: "mp3", or "linear16" for raw 16-bit PCM.
        """
        params: dict[str, Any] = {"text": text, "encoding": encoding}
        if voice_model:
            params["voice_model"] = voice_model
        return _format_result(sdk.run("tts", **params))

    def suprsonic_generate_image(prompt: str, aspect_ratio: str = "1:1") -> str:
        """Generate an image from a text description and return a link to it.

        Args:
            prompt: What the image should show.
            aspect_ratio: "1:1" (square), "16:9" (landscape) or "9:16" (portrait).
        """
        return _format_result(sdk.run("images", prompt=prompt, aspect_ratio=aspect_ratio))

    def suprsonic_video_download(
        url: str,
        quality: str = "720",
        format: str = "mp4",
        start_seconds: float | None = None,
        end_seconds: float | None = None,
    ) -> str:
        """Download a public YouTube, TikTok, Instagram, Facebook, X or Vimeo video (MP4) or audio (MP3/M4A).

        Works from cloud servers where yt-dlp is blocked; failed downloads cost 0 credits.

        Args:
            url: Full video URL (YouTube, TikTok, Instagram Reel/post, Facebook, X or Vimeo).
            quality: Video height for mp4: "360", "480", "720", "1080" or "best".
            format: Output format: "mp4" (3 credits), "mp3" (2 credits) or "m4a" (2 credits).
            start_seconds: Optional clip start time in seconds (up to 3-minute clip).
            end_seconds: Optional clip end time in seconds.
        """
        return _format_result(
            sdk.video_download(
                url,
                quality=quality,
                format=format,
                start_seconds=start_seconds,
                end_seconds=end_seconds,
                wait=True,
            )
        )

    def suprsonic_video_watch(
        url: str,
        start_seconds: float | None = None,
        end_seconds: float | None = None,
        frames: int | None = None,
        frame_times: list[float] | None = None,
        included_only: bool | None = None,
    ) -> str:
        """Watch a video from its URL: returns time-stamped frame descriptions, frame sheets, and transcript.

        Args:
            url: Full public video URL (YouTube, TikTok, Instagram, Facebook, X or Vimeo).
            start_seconds: Optional start time in seconds (one call covers up to 10 minutes).
            end_seconds: Optional end time in seconds.
            frames: Optional number of frames to sample.
            frame_times: Specific moments in seconds, instead of evenly spaced frames.
            included_only: Refuse a new charge. See follow_up in the previous answer for coverage.
        """
        return _format_result(
            sdk.video_watch(url, start_seconds=start_seconds, end_seconds=end_seconds, frames=frames,
                            frame_times=frame_times, included_only=included_only)
        )

    def suprsonic_video_info(
        url: str,
        captions: str | None = None,
        caption_times: bool = False,
        max_videos: int | None = None,
    ) -> str:
        """Inspect a video's metadata/captions, or list up to 200 videos from a YouTube/TikTok channel or playlist.

        Args:
            url: Video, channel, playlist or profile URL.
            captions: Set to "original" or a language code (e.g. "en") to fetch YouTube/TikTok captions.
            caption_times: True to include timestamped caption segments.
            max_videos: For a channel/playlist/profile URL, how many recent videos to list (1 to 200).
        """
        return _format_result(
            sdk.video_info(url, captions=captions, caption_times=caption_times, max_videos=max_videos)
        )

    def suprsonic_subtitle(url: str, format: str = "srt", language: str = "en") -> str:
        """Generate SRT or WebVTT subtitles directly from a video or audio URL (2 credits up to 10 minutes).

        Args:
            url: Public link to a video (YouTube, TikTok, Instagram, etc.) or audio file.
            format: Subtitle format: "srt" or "vtt".
            language: Spoken language code, such as "en" or "es".
        """
        return _format_result(sdk.run("subtitle", url=url, format=format, language=language))

    return {
        "suprsonic_search": suprsonic_search,
        "suprsonic_scrape": suprsonic_scrape,
        "suprsonic_research": suprsonic_research,
        "suprsonic_find_email": suprsonic_find_email,
        "suprsonic_verify_email": suprsonic_verify_email,
        "suprsonic_enrich_company": suprsonic_enrich_company,
        "suprsonic_site_intel": suprsonic_site_intel,
        "suprsonic_screenshot": suprsonic_screenshot,
        "suprsonic_transcribe": suprsonic_transcribe,
        "suprsonic_tts": suprsonic_tts,
        "suprsonic_generate_image": suprsonic_generate_image,
        "suprsonic_video_download": suprsonic_video_download,
        "suprsonic_video_watch": suprsonic_video_watch,
        "suprsonic_video_info": suprsonic_video_info,
        "suprsonic_subtitle": suprsonic_subtitle,
    }


def _summary(fn: Callable[..., str]) -> str:
    """A tool's one-line description: the first line of its docstring."""
    return (fn.__doc__ or fn.__name__).strip().splitlines()[0]


def as_langchain_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return a list of LangChain StructuredTool instances backed by Suprsonic.

    Requires `langchain-core` (or `langchain`) to be installed.
    """
    try:
        from langchain_core.tools import StructuredTool  # type: ignore[import-not-found]
    except ImportError:
        try:
            from langchain.tools import StructuredTool  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ImportError(
                "Install langchain-core to use as_langchain_tools(): pip install 'suprsonic[langchain]'"
            ) from exc

    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("langchain")
    )
    return [
        StructuredTool.from_function(
            func=fn,
            name=name,
            description=(fn.__doc__ or name).strip(),
        )
        for name, fn in funcs.items()
    ]


def as_crewai_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return a list of CrewAI BaseTool instances backed by Suprsonic.

    Requires `crewai` (or `crewai-tools`) to be installed.
    """
    try:
        from crewai.tools import BaseTool  # type: ignore[import-not-found]
    except ImportError:
        try:
            from crewai_tools import BaseTool  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ImportError(
                "Install crewai to use as_crewai_tools(): pip install 'suprsonic[crewai]'"
            ) from exc

    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("crewai")
    )

    def _make_crew_tool(tool_name: str, tool_desc: str, fn: Callable[..., str]) -> Any:
        class _SuprsonicCrewTool(BaseTool):
            name: str = tool_name
            description: str = tool_desc

            def _run(self, *args: Any, **kwargs: Any) -> str:
                return fn(*args, **kwargs)

        return _SuprsonicCrewTool()

    return [_make_crew_tool(name, (fn.__doc__ or name).strip(), fn) for name, fn in funcs.items()]


def as_openai_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return a list of OpenAI Agents SDK function tools backed by Suprsonic.

    Requires `openai-agents` (`from agents import function_tool`) to be installed.
    """
    try:
        from agents import function_tool  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install openai-agents to use as_openai_tools(): pip install 'suprsonic[openai-agents]'"
        ) from exc

    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("openai-agents")
    )
    return [function_tool(fn) for fn in funcs.values()]


def as_langgraph_tool_node(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> Any:
    """Return a ready-to-wire langgraph.prebuilt.ToolNode holding all 11 Suprsonic tools."""
    try:
        from langgraph.prebuilt import ToolNode  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install langgraph to use as_langgraph_tool_node(): pip install 'suprsonic[langgraph]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("langgraph")
    )
    from langchain_core.tools import StructuredTool  # type: ignore[import-not-found]

    return ToolNode([StructuredTool.from_function(func=fn, name=name, description=(fn.__doc__ or name).strip()) for name, fn in funcs.items()])


def as_llamaindex_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return LlamaIndex FunctionTool instances backed by Suprsonic."""
    try:
        from llama_index.core.tools import FunctionTool  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install llama-index-core to use as_llamaindex_tools(): pip install 'suprsonic[llamaindex]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("llamaindex")
    )
    return [FunctionTool.from_defaults(fn=fn, name=name, description=(fn.__doc__ or name).strip()) for name, fn in funcs.items()]


def load_llamaindex_documents(
    urls: list[str],
    api_key: str | None = None,
    *,
    mode: str = "fast",
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Scrape public URLs into LlamaIndex Document objects as clean Markdown."""
    try:
        from llama_index.core.schema import Document  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install llama-index-core to use load_llamaindex_documents(): pip install 'suprsonic[llamaindex]'"
        ) from exc
    sdk = _resolve_client(api_key, client=client, base_url=base_url, client_name=_framework_agent("llamaindex"))
    docs: list[Any] = []
    for url in urls:
        res = sdk.run("scrape", url=url, mode=mode, output="markdown")
        if res.success and res.data is not None:
            data = res.data if isinstance(res.data, dict) else {"markdown": str(res.data)}
            text = str(data.get("markdown") or data.get("content") or data.get("text") or "")
            docs.append(Document(text=text, metadata={"source_url": url, "title": data.get("title"), "request_id": res.request_id}))
    return docs


def as_autogen_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return Microsoft AutoGen (autogen-core v0.4+) FunctionTool instances backed by Suprsonic."""
    try:
        from autogen_core.tools import FunctionTool  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install autogen-core to use as_autogen_tools(): pip install 'suprsonic[autogen]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("autogen")
    )
    return [FunctionTool(fn, description=(fn.__doc__ or name).strip(), name=name) for name, fn in funcs.items()]


def as_pydantic_ai_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return PydanticAI Tool instances backed by Suprsonic."""
    try:
        from pydantic_ai import Tool  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install pydantic-ai to use as_pydantic_ai_tools(): pip install 'suprsonic[pydantic-ai]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("pydantic-ai")
    )
    return [Tool(fn, takes_ctx=False) for fn in funcs.values()]


def register_pydantic_ai_tools(
    agent: Any,
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> Any:
    """Attach all 11 Suprsonic tools directly to a pydantic_ai.Agent via tool_plain."""
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("pydantic-ai")
    )
    for fn in funcs.values():
        agent.tool_plain(fn)
    return agent


def as_smolagents_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return Hugging Face smolagents tools decorated with smolagents.tool."""
    try:
        from smolagents import tool as smol_tool  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install smolagents to use as_smolagents_tools(): pip install 'suprsonic[smolagents]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("smolagents")
    )
    return [smol_tool(fn) for fn in funcs.values()]


def as_agno_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> Any:
    """Return an Agno Toolkit containing all 11 Suprsonic tools."""
    try:
        from agno.tools import Toolkit  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install agno to use as_agno_tools(): pip install 'suprsonic[agno]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("agno")
    )
    return Toolkit(name="suprsonic_tools", tools=list(funcs.values()))


def as_google_adk_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return Google Agent Development Kit (google-adk) FunctionTool instances."""
    try:
        from google.adk.tools import FunctionTool  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install google-adk to use as_google_adk_tools(): pip install 'suprsonic[google-adk]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("google-adk")
    )
    return [FunctionTool(func=fn) for fn in funcs.values()]


def as_strands_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return AWS Strands Agents @tool instances backed by Suprsonic."""
    try:
        from strands import tool as strands_tool  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install strands-agents to use as_strands_tools(): pip install 'suprsonic[strands]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("strands")
    )
    return [strands_tool(fn) for fn in funcs.values()]


def as_agent_framework_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return Microsoft Agent Framework (agent-framework) FunctionTool instances backed by Suprsonic."""
    try:
        from agent_framework import tool as af_tool  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install agent-framework-core to use as_agent_framework_tools(): pip install 'suprsonic[agent-framework]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("agent-framework")
    )
    return [af_tool(fn, name=name, description=(fn.__doc__ or name).strip()) for name, fn in funcs.items()]


def as_semantic_kernel_plugin(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> Any:
    """Return a Semantic Kernel KernelPlugin named `suprsonic` holding all 11 tools: `kernel.add_plugin(plugin)`.

    The plugin's name already says Suprsonic, so its functions drop the `suprsonic_` prefix (`suprsonic-search`)."""
    try:
        from semantic_kernel.functions import KernelPlugin, kernel_function  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install semantic-kernel to use as_semantic_kernel_plugin(): pip install 'suprsonic[semantic-kernel]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("semantic-kernel")
    )
    return KernelPlugin(
        name="suprsonic",
        description="Suprsonic: web search, scraping, research, company and email data, screenshots, speech and images.",
        functions=[
            kernel_function(fn, name=name.removeprefix("suprsonic_"), description=(fn.__doc__ or name).strip())
            for name, fn in funcs.items()
        ],
    )


def as_dspy_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return DSPy Tool instances backed by Suprsonic, for dspy.ReAct(signature, tools=...)."""
    try:
        import dspy  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError("Install dspy to use as_dspy_tools(): pip install 'suprsonic[dspy]'") from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("dspy")
    )
    return [dspy.Tool(fn, name=name, desc=(fn.__doc__ or name).strip()) for name, fn in funcs.items()]


def as_beeai_tools(
    api_key: str | None = None,
    *,
    client: Suprsonic | None = None,
    base_url: str = "https://suprsonic.ai",
) -> list[Any]:
    """Return IBM BeeAI Framework (beeai-framework) tools backed by Suprsonic."""
    try:
        from beeai_framework.tools import tool as bee_tool  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Install beeai-framework to use as_beeai_tools(): pip install 'suprsonic[beeai]'"
        ) from exc
    funcs = make_tool_functions(
        api_key, client=client, base_url=base_url, client_name=_framework_agent("beeai")
    )
    return [bee_tool(fn, name=name, description=(fn.__doc__ or name).strip()) for name, fn in funcs.items()]
