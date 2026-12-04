# Limits & roadmap

## Limitations and non-goals

- Not a rank tracker or keyword-volume tool: volumes, traffic and backlinks are UNKNOWN without your own data.
- It sees what an unauthenticated fetcher sees. A site can treat real AI crawlers differently from Answerable.
- It doesn't render JavaScript; text that only appears after scripts run is reported as missing (as some AI
  fetchers would see it).
- Consumer AI apps can't be queried automatically; the matrix records answers a person pastes, or asks an API,
  which can answer differently from the app.
- The crawler registry and rule sources are dated. Vendors change their bots; check `answerable bots --list` and
  the changelog.

## Roadmap

- More checks for images and video, and hreflang.
- A history view for audit reports over time.
- An MCP server exposing the checks to agents.
