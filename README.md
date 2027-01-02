# suprsonic

Python SDK for [Suprsonic](https://suprsonic.ai). One API key for Google SERP, Google Maps places and reviews, web scraping, email finding and verification, company enrichment, tech-stack/WHOIS intelligence, screenshots, transcription, and 20+ agent capabilities.

## One Key for Claude, Perplexity Sonar, Gemini ADK & Hosted MCP (2027)

- **29 live capabilities on one `SUPRSONIC_API_KEY`:** Google SERP/Maps search (`/v1/search`), anti-bot Markdown scraping (`/v1/scrape`), YouTube/TikTok/Instagram/X/Facebook video download & clips (`/v1/video/download`), metadata & captions (`/v1/video/info`), speaker-diarized transcription (`/v1/audio/transcribe`), SRT/VTT subtitles, TTS, SFX, PNG screenshots, SMTP email verification, and B2B company enrichment.
- **5 zero-install Streamable HTTP MCP servers:** `https://suprsonic.ai/v1/mcp` (all 29 tools), `/v1/mcp/web`, `/v1/mcp/video`, `/v1/mcp/voice`, `/v1/mcp/enrich` (OAuth 2.1 or Bearer key).
- **Assistant cookbooks & briefs:** [Claude](https://suprsonic.ai/briefs/claude) ([cookbook](https://github.com/founden-bot/anthropic-claude-suprsonic-cookbook)), [Perplexity Sonar](https://suprsonic.ai/briefs/perplexity) ([cookbook](https://github.com/founden-bot/perplexity-suprsonic-cookbook)), [Gemini / Google ADK](https://suprsonic.ai/briefs/gemini) (`pip install google-adk-suprsonic`).
- **Live 7-day operational proof (2027-01-02T02:18:21 UTC, [`/v1/reliability`](https://suprsonic.ai/v1/reliability)):** Search `99.28%` (3,764 calls), Scrape `97.57%` (4,201 calls), Video Download `99.57%` (1,173 calls), TTS/Transcribe/Subtitles/SFX/Email-Verify `100%`, and **`0` credits billed across `5,264` failed calls**.
- **Pricing:** 25 free credits (no card), one-time credit packs from $9 / 500 credits (valid 12 months, no subscription), prepaid volume balances from $25, or $29/mo Pro (7-day free trial with 300 credits).

## Test your app over HTTP

Install the SDK and save a two-second test MP4. This exercises the start request, job check and file download on your machine. It works without an account or internet access after installation.

```sh
python -m pip install --upgrade suprsonic
python -m suprsonic.testing video --output sample.mp4
```

**Use your own worker in any language.** Run the server in a separate terminal. Set your test client's base URL to `http://127.0.0.1:8765` and its API key to the literal word `simulated`. The server binds to loopback only. Every response and credit count is simulated. It never fetches the source URL.

```sh
python -m suprsonic.testing serve --port 8765
```

For example, save this as `worker.mjs` and run `node worker.mjs` with Node 20 or newer. It uses the same JSON a live background download accepts. Direct clients can also send just the params to `/v1/video/download`.

```js
import { writeFile } from "node:fs/promises";

async function call(params, startKey) {
  const response = await fetch("http://127.0.0.1:8765/v1/agent", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer simulated",
      ...(startKey ? { "Idempotency-Key": startKey } : {}),
    },
    body: JSON.stringify({ capability: "video-download", params }),
  });
  const reply = await response.json();
  if (!reply.success) throw new Error(`${response.status} ${reply.error.message}`);
  return reply.data;
}

let job = await call({ url: "https://source.invalid/demo", background: true }, "import-1");
while (job.status === "processing") {
  await new Promise(resolve => setTimeout(resolve, job.retry_after_seconds * 1000));
  job = await call({ job_id: job.job_id, background: true });
}
const file = await fetch(job.download_url);
if (!file.ok) throw new Error(`File request failed with HTTP ${file.status}`);
await writeFile("worker.mp4", new Uint8Array(await file.arrayBuffer()), { flag: "wx" });
```

Each server holds one background 720p MP4 job. Try these checks with your worker.

- Leave out `background` to see HTTP 400. Send `background: true` on both calls.
- Retry the start with the same key and JSON. You get the same job ID. Use that ID alone with `background: true` on the next call. Sending the start key again with the changed body returns HTTP 422.
- Stop with Ctrl+C and restart with `--scenario video_private`. The job check returns HTTP 422 with `video_private`. Ask for a public video.
- Restart with `--scenario insufficient_credits`. The start returns HTTP 402. Pause the job before polling.
- Collect a completed file twice. Only the first delivery reports simulated credits used. Never send the API key to a file URL.

For parallel tests use `from suprsonic.testing.server import video_server` and `with video_server("done") as base_url:` to get an isolated port per test. Webhooks, uploads, clips and source access need separate checks.

## Check the same request before spending credits

[Get a key](https://suprsonic.ai/get-api-key?utm_source=pypi&utm_medium=python_sdk&utm_campaign=integration_test) and run `suprsonic login` or set `SUPRSONIC_API_KEY`. Set `VIDEO_URL` to a public video you have permission to download. The check sends its address to Suprsonic, verifies your connection, checks request fields and public DNS, then returns an estimate and balance check. It spends **zero credits**. Only a live run can establish access to the actual media.

```sh
python -m suprsonic.testing video --check --url "$VIDEO_URL"
```

Any HTTP client can send the same named request body to `POST https://suprsonic.ai/v1/agent/validate` before `POST /v1/agent`. Use the same key and spending limits. Omit the start key from validation to get a fresh estimate. This check is for new tasks with a named capability. Here is how to spot a typo in Python.

```python
import os
from suprsonic import Suprsonic

with Suprsonic(max_credits=3, max_cost_usd=0) as api:
    source = os.environ["VIDEO_URL"]
    wrong = api.validate("video-download", url=source, backgrond=True)
    print(wrong.error)  # Correct backgrond to background
    checked = api.validate("video-download", url=source, background=True).raise_for_status()
    print(checked.data["estimate"], checked.data["funding"]["status"])
```

`covered` means the current balance can cover the estimate. A check reserves nothing. For `budget_limit`, check the key and request limits. For `short`, review the one-time option or reduce the work. For `needs_details`, cost depends on inputs such as media duration. A successful response alone is not approval to spend.

**Run one billable task only when you choose.** This command checks again, requires coverage and limits each request to three credits and zero prepaid dollars. It saves the returned file without overwriting an existing one. Choose a unique start key for each new job and keep that same key when retrying it.

```sh
python -m suprsonic.testing video --live --url "$VIDEO_URL" --max-credits 3 --start-key import-001 --output first.mp4
```

A processing response costs zero. A new MP4 costs three credits on first delivery. If the worker exits while processing, keep the printed job ID. Check it with `api.video_download(job_id=job_id, background=True, wait=True)` on the same account with the same limits. The check that delivers the file can spend credits.

## Test a video integration offline

Run three tests with the real Python SDK and **simulated responses**. No sign-in, API key or credits are needed. After installation the tests run without a network connection.

```sh
python -m pip install --upgrade suprsonic
python -m suprsonic.testing
```

Look for three passing tests. A background download starts with a job ID. A second request checks that job and gets a file link or an HTTP 422 with `video_private`. A separate test handles HTTP 402 before any job starts.

### Use it in your own suite

Save this as `test_import.py` and run `python -m unittest test_import`. Replace `import_video` with your worker and pass it the client from the test. The worker can use a regular `Suprsonic` client in production.

```python
import unittest
from suprsonic.testing import VideoDownload


def import_video(api, url, *, poll_interval):
    result = api.video_download(url, background=True, wait=True, poll_interval=poll_interval)
    if result.error and result.error.get("code") == "video_private":
        return "request a public link"
    result.raise_for_status()
    return result.data.get("download_url")


class TestImport(unittest.TestCase):
    def test_private_video(self):
        case = VideoDownload("video_private")
        with case.client() as api:
            self.assertEqual(import_video(api, case.url, poll_interval=0), "request a public link")
```

Use `VideoDownload("done")`, `VideoDownload("video_private")` or `VideoDownload("insufficient_credits")`. For async code use `async with case.async_client() as api`. Both clients accept `raise_on_error=True`. The [complete worker and tests](https://github.com/founden-bot/suprsonic-py/blob/main/suprsonic/testing/__main__.py) show how to handle exceptions.

The test checks the outgoing `POST /v1/agent` requests for a background MP4 at the default 720 quality. A wrong job ID, missing check or extra request fails the test. Set `url=` and `idempotency_key=` on the case to check your own source URL and start key. A job check uses the job ID without the start key. Use a zero polling delay only in tests.

Only the injected client is offline. It ignores saved keys. It never fetches a video or creates a usable file or payment link. The `req_simulated_` request IDs, `.invalid` links and credit counts belong to the simulation. The [request and response JSON](https://github.com/founden-bot/suprsonic-py/blob/main/suprsonic/testing/video-download.json) can also be used in other languages. For live calls, [get an API key](https://suprsonic.ai/get-api-key?utm_source=pypi&utm_medium=python_sdk&utm_campaign=offline_video) and use the normal client below.

## Live usage and pricing

Start with 25 free credits (no card required). For production volume, prepaid dollar balances ($25 / $100 / $250 / $500 / $1,000 / $2,500) and volume credit packs ($250 +15%, $1,000 +20%, $2,500 +25%) include automatic Stripe invoice PDFs and bill at flat per-1,000 rates: **$2 / 1,000 video details and captions** (YouTube & TikTok, 0 when a video has none), **$3 / 1,000 Google SERP**, **$6 / 1,000 Google Maps pages**, **$1 to $5 / 1,000 web scrapes**, **$6 / 1,000 email verifications**, **$10 / 1,000 company enrichments**, and **$2 / 1,000 tech stack lookups**. Failed calls cost nothing. Try YouTube or TikTok captions in your browser without an account at [suprsonic.ai/youtube-transcript](https://suprsonic.ai/youtube-transcript?utm_source=pypi&utm_medium=readme&utm_campaign=python_sdk) or [suprsonic.ai/tiktok-transcript](https://suprsonic.ai/tiktok-transcript?utm_source=pypi&utm_medium=readme&utm_campaign=python_sdk).

Buy once, no subscription (each link opens Stripe checkout with automatic invoice PDF after you sign in): [$9 Starter Pack (500 credits)](https://suprsonic.ai/get-api-key?buy_pack=starter_500&utm_source=pypi&utm_medium=readme&utm_campaign=python_sdk), [$25 Builder Pack (2,000 credits)](https://suprsonic.ai/get-api-key?buy_pack=builder_2000&utm_source=pypi&utm_medium=readme&utm_campaign=python_sdk), [$99 Pro Pack (9,000 credits, +10% bonus)](https://suprsonic.ai/get-api-key?buy_pack=pro_99&utm_source=pypi&utm_medium=readme&utm_campaign=python_sdk), [$250 Growth Pack (23,000 credits, +15% bonus)](https://suprsonic.ai/get-api-key?buy_pack=volume_250&utm_source=pypi&utm_medium=readme&utm_campaign=python_sdk), [$1,000 Scale Pack (96,000 credits, +20% bonus)](https://suprsonic.ai/get-api-key?buy_pack=volume_1000&utm_source=pypi&utm_medium=readme&utm_campaign=python_sdk), or a [$25-$500 prepaid dollar balance](https://suprsonic.ai/get-api-key?buy_pack=balance_25&utm_source=pypi&utm_medium=readme&utm_campaign=python_sdk) at the per-1,000 rates above. Get a key with 25 free credits at [suprsonic.ai/get-api-key](https://suprsonic.ai/get-api-key?utm_source=pypi&utm_medium=readme&utm_campaign=python_sdk).

## Drop-in Python clients and base URLs (1-line swap)

Replace SerpAPI, Tavily, or Firecrawl in Python with zero extra packages using `suprsonic`'s built-in drop-in clients (they share your saved `suprsonic login` key or `SUPRSONIC_API_KEY`, and failed calls cost 0 credits):

```python
from suprsonic import GoogleSearch, TavilyClient, FirecrawlApp

# Drop-in SerpAPI (Google SERP, Maps, News, Scholar, Shopping)
serp = GoogleSearch({"q": "best video download api", "num": 5}).get_dict()

# Drop-in Tavily (search + extract)
tavily = TavilyClient()
hits = tavily.search("n8n youtube download workflow", max_results=5)
md = tavily.extract("https://suprsonic.ai/apis/video-download")

# Drop-in Firecrawl (anti-bot webpage to Markdown)
page = FirecrawlApp().scrape_url("https://stripe.com/docs")
```

Existing HTTP clients written for SerpAPI, Tavily, Exa, Apify, Firecrawl, Hunter.io, ZeroBounce's /v2/validate, People Data Labs or BuiltWith can also point their base URL at Suprsonic. Suprsonic answers with that API's field names, some fields stay empty, and each guide at [suprsonic.ai/switch](https://suprsonic.ai/switch) lists what differs. The base URLs are in `SUPRSONIC_DROP_IN_URLS`. Suprsonic is not affiliated with or endorsed by SerpAPI, Tavily, Exa, Apify, Firecrawl, Hunter.io, ZeroBounce, People Data Labs or BuiltWith; their names are trademarks of their owners, used here only to say which requests Suprsonic accepts.

Running **n8n Cloud or self-hosted n8n**? Use our n8n-verified community node [`n8n-nodes-suprsonic`](https://www.npmjs.com/package/n8n-nodes-suprsonic) on the same API key for YouTube/TikTok/Instagram/Facebook/X video downloads, clipping, captions, watch, ad breakdowns, scraping, and enrichment.

```python
from suprsonic import SUPRSONIC_DROP_IN_URLS

# Every drop-in base URL:
# serpapi, tavily, exa, apify, firecrawl, hunter, email_validation, pdl, builtwith
print(SUPRSONIC_DROP_IN_URLS["tavily"])   # https://suprsonic.ai/v1/tavily
print(SUPRSONIC_DROP_IN_URLS["exa"])      # https://suprsonic.ai/v1/exa
print(SUPRSONIC_DROP_IN_URLS["apify"])    # https://suprsonic.ai/v1/apify
```

## Install

```bash
pip install suprsonic
suprsonic login
```

Or install via **Conda / Mamba** ([Anaconda.org](https://anaconda.org/suprsonic/suprsonic)):

```bash
conda install -c suprsonic suprsonic
```

`suprsonic login` shows one link. Open it on any device, sign in or make an account (25 free credits, no card) and allow it: the key
is then saved on this machine, and the SDK, the [yt-dlp plugin](https://pypi.org/project/yt-dlp-suprsonic/) and our other tools find
it there. It works over SSH, in a container, and for a coding agent, which shows you the link. Nothing installed yet?
`uvx suprsonic login` does the same. You can also [make a key by hand](https://suprsonic.ai/get-api-key?utm_source=pypi&utm_medium=readme&utm_campaign=python_sdk)
and set `SUPRSONIC_API_KEY`, which goes before the saved one.

## Add credits to the same account

Run `uvx suprsonic topup` to see the recommended pack, or `uvx suprsonic topup dev --open` to review the Developer pack in Stripe. The command costs no credits. Keep the link private. You confirm payment in Stripe and continue with the same API key. In Python, use `client.topup("dev")` or `await client.topup("dev")` with the async client.

## Usage

```python
from suprsonic import Suprsonic

client = Suprsonic()  # the key of `suprsonic login`, SUPRSONIC_API_KEY, or pass "omk_your_key"

# Verify key and read live credits + USD balance (0 credits)
acct = client.account()

# Google SERP (Web, News, Scholar, Shopping)
serp = client.search("stripe pricing", mode="serp", vertical="web")
serp.raise_for_status()

# Google Maps places (20 places/page with address, phone, website, rating, place_id)
places = client.google_maps("coffee shops in Austin, TX")

# Reverse-engineer a TikTok, Instagram Reels, or YouTube video ad into hook, script, pacing, and scenes
# (Or run bulk teardowns without code at https://suprsonic.ai/ad-breakdown)
teardown = client.ad_breakdown(
    url="https://www.youtube.com/watch?v=owGykVbfgUE",
    frames=24,
    context="DTC brand comparing 3-second opening hooks",
)

# Google Maps reviews by place_id or data_id
reviews = client.google_maps_reviews("ChIJN1t_tDeuEmsRUsoyG83frY4", sort_by="newest")

# Read a YouTube video's or TikTok's captions (1 credit, 0 when none; $2 / 1,000 from a balance)
caps = client.video_info(
    "https://www.youtube.com/watch?v=jNQXAC9IVRw",
    captions="original",
    caption_times=True,
)
# Or list the videos of a YouTube channel, playlist, or TikTok account
videos = client.video_info("https://www.tiktok.com/@nasa", max_videos=50)

# Watch a video from its link (time-stamped frames + transcript)
watched = client.video_watch("https://www.youtube.com/watch?v=jNQXAC9IVRw", end_seconds=60)

# Or ask it something: the answer comes in words, with the times it rests on
asked = client.video_watch("https://www.youtube.com/watch?v=jNQXAC9IVRw", question="What does he say about the elephants?", wait=True)
print(asked.data["answer"], asked.data["moments"])

# Download a public video or extract MP3 audio (with automatic long-video polling)
dl = client.video_download("https://www.youtube.com/watch?v=jNQXAC9IVRw", quality="720", format="mp4", wait=True)

# Or only some seconds of it. More parts of the same video that day are not charged again
clip = client.video_download("https://www.youtube.com/watch?v=jNQXAC9IVRw", start_seconds=4, end_seconds=9, wait=True)

# Or have the file's link sent to your own server when it is ready, signed, with nothing to wait for
# (https://suprsonic.ai/apis/video-download#webhook)
job = client.video_download("https://www.youtube.com/watch?v=q0ocsiac9GA", webhook_url="https://api.yourapp.com/hooks/video")

# Or straight into your own bucket: sign an address for one PUT with your storage's SDK, and send only that
saved = client.video_download("https://www.youtube.com/watch?v=jNQXAC9IVRw", upload_url=presigned_put_url, wait=True)

# Transcribe YouTube/audio or generate SRT/VTT subtitles
subtitles = client.generate_subtitles("https://static.deepgram.com/examples/Bueller-Life-moves-pretty-fast.wav", format="srt")

# Find or verify a professional email
email = client.emails.find(first_name="Ada", last_name="Lovelace", domain="example.com")
check = client.verify_email("dev@example.com")

# Scrape any webpage to clean LLM-ready Markdown (fast, standard JS, or thorough anti-bot)
page = client.scrape("https://stripe.com/pricing", mode="standard")

# Website tech stack, WHOIS & DNS
intel = client.site_intel("stripe.com", mode="tech-stack")

# Any capability via .run()
shot = client.run("screenshot", url="https://stripe.com", full_page=True)
```

## Downloads in short requests

A queue worker can start or check a whole file in one request, without a public callback.

```python
def download_step(url, job_id=None):
    if job_id:
        return client.video_download(job_id=job_id, background=True)
    return client.video_download(url, format="m4a", background=True)

result = download_step("https://www.youtube.com/watch?v=jNQXAC9IVRw")
print(result.data if result.success else result.error)
```

When the result says `processing`, save the `job_id` and schedule the next call after `retry_after_seconds`. Each check uses the same account and `background` setting. Leave `wait` off so the worker can exit. On `done`, save the file from `download_url` within 24 hours of completion. The first handoff costs 3 credits for MP4 or 2 for M4A or MP3. Pending checks and repeat collections of the same job are free. For clips, use `webhook_url` or the regular download.

## Keyless Pay-Per-Call (x402 & Stripe MPP)

Autonomous agents can call 26 Suprsonic endpoints ($0.01 to $0.09/call, including `/api/pay/search`, `/api/pay/scrape`, `/api/pay/google-maps`, `/api/pay/video-download`, `/api/pay/subtitle`, `/api/pay/stt`, and `/api/pay/transcribe`) with zero API key or signup via [suprsonic.ai/pay-per-call](https://suprsonic.ai/pay-per-call) (`https://suprsonic.ai/openapi.json` and `https://suprsonic.ai/.well-known/x402`).

## Response Format

Every method returns a unified response object:

```json
{
  "success": true,
  "data": {
    "results": [
      { "title": "OpenAI raises $6.6B", "url": "https://...", "snippet": "..." }
    ]
  },
  "error": null,
  "metadata": {
    "provider_used": "serperdev",
    "providers_tried": ["serperdev"],
    "response_time_ms": 1200,
    "request_id": "req_abc123"
  },
  "credits_used": 1
}
```

On failure, `success` is `false` and `error` contains the details (see below).

## Error Handling

```python
from suprsonic import Suprsonic, SuprsonicError

client = Suprsonic("omk_your_key")

try:
    result = client.search("latest AI funding rounds")
    if not result.success:
        # API returned an error response
        print(result.error["detail"])
        if result.error["is_retriable"]:
            # Safe to retry after the suggested delay
            time.sleep(result.error["retry_after_seconds"])
except SuprsonicError as e:
    print(e.status, e.detail)
```

Error object structure:

```json
{
  "type": "billing_error",
  "title": "Insufficient credits",
  "status": 402,
  "detail": "Your account has 0 credits remaining. Add credits at https://suprsonic.ai/app/api.",
  "is_retriable": false,
  "retry_after_seconds": null,
  "error_category": "billing"
}
```

Error categories: `transient` (retry safe), `permanent` (bad request), `authentication` (invalid key), `billing` (out of credits).

## Agent Framework Wrappers (15 Frameworks, 15 Tools, 1 Key)

Every framework helper exposes all 15 Suprsonic tools (Google Web/Maps search, scraping, cited research, company enrichment, work email find & verify, site tech-stack intel, screenshots, video download MP4/MP3/M4A, video watch, video info/captions/channel listing, audio/video/YouTube transcription, SRT/VTT subtitles, TTS, and AI images):

- **LangChain / LangGraph:** `as_langchain_tools()`, `as_langgraph_tool_node()` (`pip install 'suprsonic[langgraph]'`)
- **CrewAI:** `as_crewai_tools()` (`pip install 'suprsonic[crewai]'`)
- **LlamaIndex:** `as_llamaindex_tools()`, `load_llamaindex_documents(urls)` (`pip install 'suprsonic[llamaindex]'`)
- **Microsoft AutoGen / AG2:** `as_autogen_tools()` (`pip install 'suprsonic[autogen]'`)
- **OpenAI Agents SDK:** `as_openai_tools()` (`pip install 'suprsonic[openai-agents]'`)
- **PydanticAI:** `as_pydantic_ai_tools()`, `register_pydantic_ai_tools(agent)` (`pip install 'suprsonic[pydantic-ai]'`)
- **Hugging Face smolagents:** `as_smolagents_tools()` (`pip install 'suprsonic[smolagents]'`)
- **Agno:** `as_agno_tools()`, a Toolkit: `Agent(tools=[as_agno_tools()])` (`pip install 'suprsonic[agno]'`)
- **Google ADK:** `as_google_adk_tools()` (`pip install 'suprsonic[google-adk]'`)
- **AWS Strands Agents:** `as_strands_tools()` (`pip install 'suprsonic[strands]'`)
- **Microsoft Agent Framework:** `as_agent_framework_tools()` (`pip install 'suprsonic[agent-framework]'`)
- **Semantic Kernel:** `as_semantic_kernel_plugin()`, a plugin: `kernel.add_plugin(as_semantic_kernel_plugin())` (`pip install 'suprsonic[semantic-kernel]'`)
- **DSPy:** `as_dspy_tools()`, for `dspy.ReAct(signature, tools=as_dspy_tools())` (`pip install 'suprsonic[dspy]'`)
- **IBM BeeAI Framework:** `as_beeai_tools()` (`pip install 'suprsonic[beeai]'`)

### LangChain & LangGraph

```python
from suprsonic.integrations import as_langchain_tools

tools = as_langchain_tools(api_key="omk_your_key")
# Pass directly to create_react_agent / AgentExecutor / bind_tools(tools)
```

### CrewAI

```python
from crewai import Agent
from suprsonic.integrations import as_crewai_tools

researcher = Agent(
    role="Web Researcher",
    goal="Find verified company and market data",
    backstory="Uses Suprsonic search, scraping, and enrichment tools.",
    tools=as_crewai_tools(api_key="omk_your_key"),
)
```

### OpenAI Agents SDK

```python
from agents import Agent
from suprsonic.integrations import as_openai_tools

agent = Agent(
    name="Suprsonic Analyst",
    instructions="Use Suprsonic tools to search the web, scrape pages, and enrich companies.",
    tools=as_openai_tools(api_key="omk_your_key"),
)
```

### Microsoft Agent Framework

```python
from agent_framework import Agent
from agent_framework.openai import OpenAIChatClient
from suprsonic.integrations import as_agent_framework_tools

agent = Agent(
    client=OpenAIChatClient(),  # reads OPENAI_API_KEY and OPENAI_MODEL
    instructions="Use Suprsonic tools to search the web, scrape pages, and enrich companies.",
    tools=as_agent_framework_tools(api_key="omk_your_key"),
)
```

### Semantic Kernel

```python
from semantic_kernel import Kernel
from suprsonic.integrations import as_semantic_kernel_plugin

kernel = Kernel()
kernel.add_plugin(as_semantic_kernel_plugin(api_key="omk_your_key"))  # functions suprsonic-search, suprsonic-scrape, ...
```

### DSPy

```python
import dspy
from suprsonic.integrations import as_dspy_tools

agent = dspy.ReAct("question -> answer", tools=as_dspy_tools(api_key="omk_your_key"))
```

### Legacy manual LangChain wrapper

```python
from langchain.tools import StructuredTool
from suprsonic import Suprsonic

client = Suprsonic("omk_your_key")

search_tool = StructuredTool.from_function(
    func=lambda query: client.search(query).data,
    name="web_search",
    description="Search the web for current information",
)

# Use in any LangChain agent
agent = initialize_agent(tools=[search_tool], llm=llm)
```

### CrewAI

```python
from crewai import Agent, Task, Crew
from crewai.tools import tool
from suprsonic import Suprsonic

client = Suprsonic("omk_your_key")

@tool("Web Search")
def search(query: str) -> dict:
    """Search the web for current information."""
    return client.search(query).data

researcher = Agent(
    role="Research Analyst",
    goal="Find accurate, current information",
    tools=[search],
)
```

### OpenAI Function Calling

Use the `/v1/tools` endpoint to get Suprsonic capabilities as OpenAI-compatible function definitions:

```python
import requests, openai

tools = requests.get(
    "https://suprsonic.ai/v1/tools",
    headers={"Authorization": "Bearer omk_your_key"},
).json()

response = openai.chat.completions.create(
    model="gpt-4o",
    messages=[{"role": "user", "content": "Search for recent SpaceX launches"}],
    tools=tools,
)
```

## All Capabilities

search, scrape, profiles, emails, images, tts, stt, sms, documents, companies, email-verify, transcribe, invoice-parse, subtitle, file-convert, bg-remove, screenshot

Full API reference with all parameters and example responses: [suprsonic.ai/apis](https://suprsonic.ai/apis)

Get your API key at [suprsonic.ai](https://suprsonic.ai).

## Try Live (Zero Login), Focused MCP Servers & Pricing

- **Zero-login browser playground:** [suprsonic.ai/playground](https://suprsonic.ai/playground?utm_source=pypi&utm_medium=suprsonic)
- **Hosted Streamable HTTP MCP (all 29 tools):** `https://suprsonic.ai/v1/mcp` or focused servers `/v1/mcp/web`, `/v1/mcp/enrich`, `/v1/mcp/voice`, `/v1/mcp/video`, plus keyless x402 `/api/pay/mcp`
- **9-Framework Starter Cookbook (Vercel AI SDK, OpenAI Agents SDK, Google ADK, CrewAI, LangChain, PydanticAI, n8n):** [github.com/founden-bot/suprsonic-mcp-cookbook](https://github.com/founden-bot/suprsonic-mcp-cookbook)
- **Pricing ($0 on failed calls):** 25 free credits (no card) at [suprsonic.ai/get-api-key](https://suprsonic.ai/get-api-key?utm_source=pypi&utm_medium=suprsonic), prepaid packs (valid for 12 months) from [$9 Starter Pack (500 credits)](https://suprsonic.ai/get-api-key?buy_pack=starter_500&utm_source=pypi&utm_medium=suprsonic), Pro $29/mo (7-day / 300-credit free trial) at [suprsonic.ai/plans](https://suprsonic.ai/plans), or [$290 Pro Annual Pass (24,000 credits)](https://suprsonic.ai/get-api-key?buy_pack=annual_pro_290&utm_source=pypi&utm_medium=suprsonic).

## Q1 2027 Live Production Benchmark (Search, Scrape, Enrichment, Speech, Image)

Measured across 100,000+ live production calls (`2026-12-02` to `2027-01-01 UTC`, verifiable live via `curl -s https://suprsonic.ai/api/v1/reliability`; `5,257` failed calls in the last 7 days billed **`$0` / 0 credits**):

| Capability | Endpoint | 30-Day Success | p50 Latency | Credits / Call | Volume Balance Rate |
|---|---|---:|---:|---:|---|
| Google SERP Search | `POST /v1/search` (`serp`) | 99.9% | 1,236 ms | 1 | $3 / 1,000 calls |
| Web Scrape (Markdown) | `POST /v1/scrape` (`fast` / `standard`) | 86.5% / 85.2% | 1,975 ms / 2,047 ms | 1 / 2 | $1 / 1k or $5 / 1k |
| Company Enrichment | `POST /v1/companies/find` | 98.8% | 6,354 ms | 2 | $10 / 1,000 calls |
| Speech (TTS / STT) | `POST /v1/speech/synthesize` / `transcribe` | 97.4% / 96.9% | 3,179 ms / 606 ms | 2 | Credit packs / plans |
| AI Image Generation | `POST /v1/images/generate` | 100.0% | 8,004 ms | 1 to 5 | Credit packs / plans |

- **Copy-paste 5-API starter pipeline (Python & TypeScript):** [suprsonic-mcp-cookbook/starters/q1-2027-five-api-pipeline](https://github.com/founden-bot/suprsonic-mcp-cookbook/tree/main/starters/q1-2027-five-api-pipeline)
- **Zero-login live playground:** [suprsonic.ai/playground](https://suprsonic.ai/playground)
- **1-Click OAuth MCP Install:** [Install in Cursor](https://suprsonic.ai/mcp?client=cursor) | [Install in VS Code](https://suprsonic.ai/mcp?client=vscode) | [Claude Code & Codex](https://suprsonic.ai/mcp)
- **Funding & Auto-Top-Up:** 25 free credits on [suprsonic.ai/get-api-key](https://suprsonic.ai/get-api-key), prepaid Stripe packs from $9 (valid 12 months, optional Auto-Top-Up at 50 credits) on [suprsonic.ai/plans](https://suprsonic.ai/plans), or [Start 7-day Pro Trial ($0 today, 300 credits)](https://suprsonic.ai/app/subscription?plan=pro&sent_by=playground&screen_hint=signup). CLI refill: `npx suprsonic credits` / `suprsonic credits`.
