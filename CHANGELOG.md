## v0.7.0
- Regenerate the active HTTP tool catalog from the current official documentation and Skill on every build.
- Publish tested, content-addressed AMD64 and ARM64 snapshots automatically when the inputs change.
- Preserve the existing write policy and require confirmation before submitting an unclassified new request.

## v0.6.1
- Include the official Skill HTTP catalog module in the Docker build context.

## v0.6.0
- Cover the official Skill's 13 auxiliary HTTP endpoints and its historical data path.
- Verify both official HTTP inventories during CI, release builds and scheduled checks.
- Require explicit confirmation for feedback submission and never retry a submitted write automatically.

## v0.5.1
- Use the official iFinD Skill refresh-token environment variable in the server and container catalog while preserving existing deployments.

## v0.5.0
- Bundle the official iFinD API Skill during CI and release builds.
- Publish it over the MCP Skills extension with a read-only `ifind_get_skill_guide` fallback.

## v0.4.0
- Standardize source and container startup on the `IFIND_REFRESH_TOKEN` environment variable.
- Remove the machine-specific launcher and document the public MCP entry point.

## v0.3.0
- Add the credential-free `ifind_read_official_docs` tool for official online manual sections and HTTP API manual page references.
- Put the MUST-read instruction in MCP initialization and at the start of every other tool description. Authentication and existing tool schemas are unchanged.

## v0.2.0
- Generate tool descriptions, request schemas and documented response properties from the official iFinD manual.
- Advertise output schemas for all 20 MCP tools, including pagination and authentication status. Undocumented wire fields and types stay unrestricted rather than being guessed from examples.
- Regenerate metadata in CI and the release workflow, and fail on API documentation drift.

## v0.1.0
- First release of the iFinD HTTP API MCP adapter: 19 documented HTTP endpoints and 20 MCP tools.
- Refresh tokens are passed at runtime, never included in the images.
- Provides a multi-platform OCI image and a Docker MCP Gateway catalog descriptor.
