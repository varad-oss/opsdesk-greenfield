# Policy tools and optional public web sources

Machine 3 · #9 and #54

The existing `knowledge.search` and `knowledge.get_policy_rule` specifications are now in the default tool list. The agent's M3 adapters consume `SearchOutput.hits` and `PolicyRule.rule`. No endpoint, event, database or policy schema changed.

The [research adapter](../../backend/opsdesk/knowledge/README.md#optional-web-research) exports `opsdesk.knowledge.public.WEB_SEARCH`. M1 can supply it to the agent executor as an explicit mapping entry under `research.web_search`. Default registry discovery currently requires tool prefixes to match a module. The request for a narrowly scoped registration is on [#54](https://github.com/varad-oss/opsdesk-greenfield/issues/54#issuecomment-7926129651).

Inputs are an airport code and a travel topic. The output contains flagged, unverified `web` references. The tool is read-only. A disabled call returns a forbidden problem before looking up any credential. A configured deployment needs both the existing enable flag and a provider key in the backend process environment.

OpenAI Codex assisted with implementation and tests.
