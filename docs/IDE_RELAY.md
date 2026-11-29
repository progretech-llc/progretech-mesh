# Connect an OpenAI-compatible client to your Mesh account

Copy **API relay** from the account toolbar or any enrolled agent. Both provide the same account-wide relay at `https://mesh.progretech.com/v1`; each generated key grants access to the current agents enrolled in your own account. The selected agent only sets the recommended model. It does not narrow the key to that agent or its gateway.

In PyCharm or another OpenAI-compatible Chat Completions client, set the Base URL and API key from that setup and refresh the provider's model list. Authenticated `GET /v1/models` discovers your current agents across all enrolled gateways. Unique safe display names such as `lyra`, `mak`, `progre`, and `codex` are convenient model aliases. Canonical enrolled IDs also remain available; duplicate display names use their canonical IDs. Use the exact model ID returned by Mesh for `POST /v1/chat/completions`. The relay never silently substitutes another agent.

New enrollment appears to an existing account key on the next model refresh. Removing, archiving, untrusting, or transferring an agent removes its route immediately. A saved enrolled agent can remain visible while its gateway is offline; calling it reports `gateway_not_connected` rather than selecting another host. Restored child identities must match the gateway's live roster before forwarding. Neither another customer's agents nor office-only workers appear in your relay catalog.

Relay keys expire after the configured token lifetime (seven days by default). Copy a fresh account key when needed. Production shared-account keys also carry the canonical account security version: locking the account or changing that version revokes them. Never place a key in a public project, URL, screenshot, or browser storage. Mesh sends generated keys only in a `no-store` response.

Previously issued agent-scoped keys remain compatible with their original, narrower scope until expiry or loss of their enrolled binding. Existing imported `-code` aliases remain bound to the same native role. New account copies use canonical IDs and unique display-name aliases, without requiring gateway-specific keys.

Mesh forwards a selected model to that agent's verified native host. Tools, memory, model providers, and fallbacks stay on the host. Installing Mesh does not require replacing those provider settings with Mesh itself: pointing a serving agent back to its own relay can create recursive routing. This endpoint implements OpenAI-compatible Chat Completions, not the Anthropic Messages protocol.

The cloud relay waits up to 600 seconds; the gateway cancels native work after 590 seconds. Use a client request timeout of at least 610 seconds for large local models. Streaming is single-completion SSE compatibility. Requests are bounded; cancellation does not automatically replay an agent turn. A visible model catalog proves discovery; verify a small real request separately.

Account setup: `POST /api/account/ide/token` (also `/api/ide/token`). Existing `POST /api/agents/<id>/ide/token` now creates the same account scope after verifying the selected agent belongs to the signed-in account. These setup endpoints require browser authentication, same-origin requests, and an empty JSON body.
