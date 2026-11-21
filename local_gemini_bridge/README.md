# Local Gemini Responses Bridge

Codex currently sends the Responses API protocol. Gemini's OpenAI-compatible endpoint accepts Chat Completions, so this local bridge converts Codex text requests before forwarding them to Gemini.

## Start

From the project root, run:

```sh
python3 local_gemini_bridge/server.py
```

Keep this process running while Codex uses Gemini. The bridge listens only on `127.0.0.1:8787` and reads `GEMINI_API_KEY` from the environment. It does not write the key to disk.

The Codex provider in `~/.codex/config.toml` points at this local address. To restore the previous direct Gemini endpoint, copy `~/.codex/config.toml.bak-20261121-gemini-bridge` over `~/.codex/config.toml`.

## Scope

Verified: plain text Codex Responses requests, converted to Gemini Chat Completions, with a text response returned to Codex.

Not verified: function/tool call round trips, images, audio, refusal handling, conversation continuation, and all Responses-specific controls. This is a compatibility prototype, not a complete Responses API implementation.
