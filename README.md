# mcp-audacity-pipe

MCP server for Audacity audio processing via the `mod-script-pipe` interface. Normalize levels, reduce noise, apply EQ presets, and export WAV files — all from Claude Code, without touching Audacity's UI.

## Tools

| Tool | Description |
|------|-------------|
| `normalize_audio` | Normalize to target peak dB level |
| `noise_reduce` | Apply noise reduction using a saved profile |
| `eq_preset` | Apply EQ preset (voice_clarity, podcast, broadcast, de_ess, bass_boost) |
| `export_wav` | Export current session as WAV |
| `get_track_info` | List open tracks with metadata |

## Free Tier Limits

| Component | Cost |
|-----------|------|
| Audacity | **Free, open source** |
| mod-script-pipe | **Free** — bundled with Audacity |
| API keys | None |
| Cloud usage | None — 100% local |

## CRITICAL SETUP — Read Before Using

`mod-script-pipe` must be manually enabled in Audacity preferences. It is disabled by default.

### Steps:
1. Open **Audacity**
2. Go to **Edit → Preferences → Modules** (or **Audacity → Preferences → Modules** on macOS)
3. Find **mod-script-pipe** in the list
4. Change its status from `New` or `Disabled` to **Enabled**
5. Click **OK**
6. **Completely restart Audacity**
7. After restart, Audacity creates the named pipe at `/tmp/audacity_script_pipe.to.{PID}`

This MCP will fail with a clear error message if Audacity is not running or mod-script-pipe is not enabled.

## Environment Variables

```bash
# Auto-detected from /tmp/audacity_script_pipe.to.{PID} on macOS/Linux
# Only set manually if auto-detection fails
AUDACITY_PIPE_PATH=
```

## Install

```bash
cd mcp-audacity-pipe
pip install -e .
```

## Claude Code `.mcp.json` Config

```json
{
  "mcpServers": {
    "audacity": {
      "command": "python",
      "args": ["/absolute/path/to/mcp-audacity-pipe/src/server.py"]
    }
  }
}
```

No env block needed if using auto-detection.

## Example Prompts

```
Normalize /Audio/raw_recording.wav to -1dB
```

```
Apply the podcast EQ preset to /Audio/interview.wav, save to /Audio/interview_eq.wav
```

```
Get info about the tracks currently open in Audacity
```

## EQ Presets

| Preset | Description | Use Case |
|--------|-------------|----------|
| `voice_clarity` | Boosts 3-5kHz presence, cuts mud at 200Hz | Talking head videos |
| `podcast` | Gentle V-shape, warm low-mids | Podcast-style recordings |
| `broadcast` | Tight, cuts bass below 80Hz, presence boost | News/commentary style |
| `de_ess` | Cuts 5-7kHz (sibilance frequencies) | Fixing "S" harshness |
| `bass_boost` | +6dB at 60Hz, rolling off | Music backgrounds |

## Noise Reduction Workflow

To use `noise_reduce`, you first need a noise profile from Audacity:
1. Open Audacity manually
2. Select a section of audio with **only background noise** (no speech)
3. **Effect → Noise Reduction → Get Noise Profile**
4. Save the project — the noise profile is stored in the project

Then call `noise_reduce` with your audio file and the profile file path.

## Pipe Communication Notes

The mod-script-pipe uses named pipes:
- macOS/Linux: `/tmp/audacity_script_pipe.to.{PID}` and `.from.{PID}`
- Windows: `\\.\pipe\ToSrvPipe` and `\\.\pipe\FromSrvPipe`

The MCP auto-detects the PID by scanning `/tmp/` for pipe files. If multiple Audacity instances are running, it uses the first pipe found.

## How I Built This — Channel 1 Angle

**Video idea:** *"AI-controlled audio post-processing — Claude Code + Audacity mod-script-pipe"*

The `mod-script-pipe` interface is one of Audacity's lesser-known features — most people don't know it exists because it's disabled by default and buried in preferences. But it gives you complete scripted control over Audacity's processing chain without writing any Audacity macros.

The interesting demo: record a voiceover, then have Claude Code automatically normalize it, apply the `voice_clarity` EQ preset, and export a clean WAV — in one prompt, in about 30 seconds of processing time. This is a workflow that audio professionals spend $200+/year on plugins to achieve.

## License

MIT — see [LICENSE](LICENSE)
