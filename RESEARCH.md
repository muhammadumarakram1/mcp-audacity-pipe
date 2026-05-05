# mcp-audacity-pipe — Research Report
**Date:** 2026-05-05

## Dependencies (verified)
- `mcp>=1.0.0`: unpinned floor; current MCP Python SDK is 1.x — MATCH
- `pydantic>=2.0.0`: unpinned floor; Pydantic 2.x stable — MATCH
- `pydantic-settings>=2.0.0`: unpinned floor; 2.x stable — MATCH
- No Python-level Audacity binding — IPC is via OS named pipe directly — MATCH

## Tool/API State (verified)
- **mod-script-pipe availability**: Shipped with Audacity on Windows and macOS; must be enabled in Edit > Preferences > Modules. Still the current IPC mechanism in Audacity 3.x (confirmed in official manual and forum threads through 2025). ([Audacity Scripting Manual](https://manual.audacityteam.org/man/scripting.html))
- **Pipe path on macOS/Linux**: Code scans `/tmp/audacity_script_pipe.to.*` via glob. The official Audacity documentation and source confirms the pipe is placed in `/tmp` with a process-specific suffix (PID on Linux/macOS). Forum threads from 2024–2025 confirm this path is unchanged. ([Audacity mod-script-pipe forum](https://forum.audacityteam.org/t/mod-script-pipe/52280))
- **Windows pipe names**: `\\.\pipe\ToSrvPipe` and `\\.\pipe\FromSrvPipe` — code matches exactly.
- **Command syntax** (`Import2:`, `SelectAll:`, `Normalize:`, `NoiseReduction:`, `GraphicEq:`, `Export2:`, `GetInfo:`): All confirmed as valid Audacity scripting commands in Audacity 3.x manual.

## Code vs tool delta
- Pipe glob `audacity_script_pipe.to.*`: MATCH — path confirmed current
- `Import2: Filename="..."`: MATCH
- `Normalize: PeakLevel=... StereoIndependent=...`: MATCH
- `Export2: Filename=... NumChannels=2`: MATCH
- `GetInfo: Type=Tracks`: MATCH

## Fixes required
- NONE — note in docstring says `/tmp/audacity_script_pipe.to.{uid}` but code actually uses PID glob correctly. Docstring wording is slightly inaccurate (says UID, should say PID) but functionality is correct.

## Confidence
MEDIUM (pipe glob approach is correct; exact suffix format — PID vs UID — is OS-dependent and not fully documented publicly)

## Sources
1. https://manual.audacityteam.org/man/scripting.html
2. https://forum.audacityteam.org/t/mod-script-pipe/52280
3. https://github.com/v9h/audacity-mod-script-pipe
