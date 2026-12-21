# `knowledge`

**Owner:** M3

Versioned policy knowledge base and policy rules (contract §8.8).

Other modules import only `opsdesk.knowledge.public`.

## Agent tools

The default tool list now includes `knowledge.search` and `knowledge.get_policy_rule`. Both read the scoped policy store. The two results are policy evidence.

### Optional web research

`opsdesk.knowledge.public.WEB_SEARCH` is the read-only `research.web_search` spec. The agent can pass it through its explicit tool map. Default discovery requires M1 to allow that exact name in the registry because the fixed module list lacks a research namespace. See [#54](https://github.com/varad-oss/opsdesk-greenfield/issues/54).

The tool reports “Web research is not enabled” by default and performs no HTTP request. To exercise the adapter, set `OPSDESK_WEB_RESEARCH_ENABLED=true` and supply `OPSDESK_BRAVE_SEARCH_API_KEY` through the backend process environment. Keep the key out of logs and the browser. Queries use the [Brave Web Search API](https://api-dashboard.search.brave.com/documentation/services/web-search).

Input consists of an uppercase three-letter airport code and one public topic, such as `{"airport":"DXB","topic":"airspace closure"}`. The other topics are `airport disruption` and `travel advisory`. Arbitrary text, booking references and ticket attachments are excluded. The adapter returns up to five distinct HTTPS links, without following them or forwarding provider snippets. Each result has web authority and the output is always flagged as unverified. Confirm facts with an authoritative source before taking action.

Run `uv run pytest -q tests/knowledge/test_research.py` from the backend directory. The tests use an in-memory HTTP transport and require no provider account.
