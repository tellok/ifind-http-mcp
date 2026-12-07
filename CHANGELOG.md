## v0.2.0
- Generate tool descriptions, request schemas and documented response properties from the official iFinD manual.
- Advertise output schemas for all 20 MCP tools, including pagination and authentication status. Undocumented wire fields and types stay unrestricted rather than being guessed from examples.
- Regenerate metadata in CI and the release workflow, and fail on API documentation drift.

## v0.1.0
- First release of the iFinD HTTP API MCP adapter: 19 documented HTTP endpoints and 20 MCP tools.
- Refresh tokens are passed at runtime, never included in the images.
- Provides a multi-platform OCI image and a Docker MCP Gateway catalog descriptor.
