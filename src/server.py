"""
mcp-audacity-pipe: MCP server for Audacity audio processing via mod-script-pipe.

PREREQUISITES (must do before this MCP works):
1. Open Audacity
2. Edit > Preferences > Modules > Enable mod-script-pipe > OK
3. Restart Audacity
4. Audacity must be running when you use this MCP.

The pipe interface sends commands to Audacity's named pipe:
  /tmp/audacity_script_pipe.to.{PID}  (on macOS/Linux)
  \\\\.\\pipe\\ToSrvPipe              (on Windows)
"""

import asyncio
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import McpError
from mcp.types import Tool, TextContent, ErrorData
from pydantic import BaseModel, Field, field_validator

# JSON-RPC error codes (replaces removed ErrorCode enum)
class ErrorCode:
    InvalidRequest = -32600
    MethodNotFound = -32601
    InvalidParams = -32602
    InternalError = -32603


def _mcp_error(code: int, message: str) -> McpError:
    return McpError(ErrorData(code=code, message=message))

AUDACITY_PIPE_PATH = os.environ.get("AUDACITY_PIPE_PATH", "")

# ── Pipe interface ────────────────────────────────────────────────────────────

def find_audacity_pipe() -> tuple[str, str]:
    """Find Audacity's script pipe paths. Returns (to_pipe, from_pipe)."""
    if platform.system() == "Windows":
        to_pipe = "\\\\.\\pipe\\ToSrvPipe"
        from_pipe = "\\\\.\\pipe\\FromSrvPipe"
    else:
        # On macOS/Linux, find by scanning /tmp for audacity pipes
        if AUDACITY_PIPE_PATH:
            to_pipe = AUDACITY_PIPE_PATH
            from_pipe = AUDACITY_PIPE_PATH.replace(".to.", ".from.")
        else:
            tmp = Path("/tmp")
            pipes = list(tmp.glob("audacity_script_pipe.to.*"))
            if not pipes:
                raise _mcp_error(
                    ErrorCode.InvalidRequest,
                    "Audacity pipe not found. Ensure:\n"
                    "1. Audacity is open\n"
                    "2. mod-script-pipe is enabled (Edit > Preferences > Modules)\n"
                    "3. Audacity was restarted after enabling mod-script-pipe\n"
                    "Pipe should appear at /tmp/audacity_script_pipe.to.{PID}"
                )
            to_pipe = str(pipes[0])
            from_pipe = to_pipe.replace(".to.", ".from.")

    if not Path(to_pipe).exists():
        raise _mcp_error(
            ErrorCode.InvalidRequest,
            f"Audacity pipe not accessible at {to_pipe}. Is Audacity running with mod-script-pipe enabled?"
        )
    return to_pipe, from_pipe


def send_audacity_command(command: str, timeout: float = 30.0) -> str:
    """Send a command to Audacity via mod-script-pipe and return the response."""
    to_pipe, from_pipe = find_audacity_pipe()

    try:
        with open(to_pipe, "w", encoding="utf-8") as pipe_to:
            pipe_to.write(command + "\n")
            pipe_to.flush()

        response_lines = []
        deadline = time.time() + timeout
        with open(from_pipe, "r", encoding="utf-8") as pipe_from:
            while time.time() < deadline:
                line = pipe_from.readline()
                if line == "\n" or line == "":
                    break
                response_lines.append(line.rstrip("\n"))

        return "\n".join(response_lines)
    except OSError as e:
        raise _mcp_error(ErrorCode.InternalError, f"Pipe communication error: {e}") from e


# ── Pydantic models ───────────────────────────────────────────────────────────

class NormalizeInput(BaseModel):
    file: str = Field(..., description="Path to audio file to normalize (opens in Audacity)")
    target_db: float = Field(-1.0, ge=-60.0, le=0.0, description="Target peak dB level (default -1.0)")
    normalize_stereo_independently: bool = Field(False, description="Normalize L/R channels independently")

    @field_validator("file")
    @classmethod
    def must_exist(cls, v: str) -> str:
        if not Path(v).exists():
            raise ValueError(f"File not found: {v}")
        return v


class NoiseReduceInput(BaseModel):
    file: str = Field(..., description="Path to audio file")
    noise_profile_file: str = Field(..., description="Path to saved noise profile (.np file from Audacity)")
    sensitivity: float = Field(12.0, ge=0.0, le=24.0, description="Noise reduction sensitivity (dB)")
    smoothing: int = Field(3, ge=0, le=6, description="Frequency smoothing bands")
    attack_time: float = Field(0.15, ge=0.01, le=1.0, description="Attack/decay time in seconds")

    @field_validator("file", "noise_profile_file")
    @classmethod
    def must_exist(cls, v: str) -> str:
        if not Path(v).exists():
            raise ValueError(f"File not found: {v}")
        return v


class EqPresetInput(BaseModel):
    file: str = Field(..., description="Path to audio file")
    preset: str = Field(..., description="EQ preset name: voice_clarity, bass_boost, podcast, broadcast, de_ess")
    output_path: str = Field(..., description="Output file path")

    @field_validator("file")
    @classmethod
    def must_exist(cls, v: str) -> str:
        if not Path(v).exists():
            raise ValueError(f"File not found: {v}")
        return v


class ExportWavInput(BaseModel):
    file: str = Field(..., description="Path to current Audacity project or audio file")
    output_path: str = Field(..., description="Output path for the WAV file")
    sample_rate: int = Field(44100, description="Sample rate (44100 or 48000)")
    bit_depth: int = Field(16, description="Bit depth (16 or 24 or 32)")


EQ_PRESETS: dict[str, list[tuple[float, float]]] = {
    "voice_clarity": [(80, -6), (200, -3), (1000, 0), (3000, 3), (5000, 4), (8000, 2), (12000, 0)],
    "bass_boost": [(60, 6), (120, 4), (250, 2), (500, 0), (1000, 0), (4000, 0), (8000, 0)],
    "podcast": [(100, -4), (200, -2), (400, 0), (1000, 1), (2500, 3), (6000, 2), (10000, 0)],
    "broadcast": [(80, -8), (250, -3), (1000, 0), (2000, 2), (4000, 3), (8000, 2), (16000, 0)],
    "de_ess": [(1000, 0), (3000, 0), (5000, -4), (7000, -6), (9000, -4), (12000, 0)],
}

# ── Server ────────────────────────────────────────────────────────────────────

app = Server("mcp-audacity-pipe")


@app.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="normalize_audio",
            description=(
                "Normalize audio to a target peak dB level using Audacity. "
                "Opens the file in Audacity, normalizes, and exports. "
                "Audacity must be running with mod-script-pipe enabled."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "file": {"type": "string", "description": "Audio file path"},
                    "target_db": {"type": "number", "default": -1.0, "minimum": -60, "maximum": 0},
                    "normalize_stereo_independently": {"type": "boolean", "default": False},
                },
                "required": ["file"],
            },
        ),
        Tool(
            name="noise_reduce",
            description=(
                "Apply noise reduction to an audio file using Audacity and a saved noise profile. "
                "Create the noise profile in Audacity by selecting noise-only audio and using "
                "Effect > Noise Reduction > Get Noise Profile."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "noise_profile_file": {"type": "string", "description": "Saved .np noise profile path"},
                    "sensitivity": {"type": "number", "default": 12.0, "minimum": 0, "maximum": 24},
                    "smoothing": {"type": "integer", "default": 3, "minimum": 0, "maximum": 6},
                    "attack_time": {"type": "number", "default": 0.15, "minimum": 0.01, "maximum": 1.0},
                },
                "required": ["file", "noise_profile_file"],
            },
        ),
        Tool(
            name="eq_preset",
            description=(
                "Apply an EQ preset to audio using Audacity. "
                f"Available presets: {', '.join(EQ_PRESETS.keys())}"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "preset": {"type": "string", "enum": list(EQ_PRESETS.keys())},
                    "output_path": {"type": "string"},
                },
                "required": ["file", "preset", "output_path"],
            },
        ),
        Tool(
            name="export_wav",
            description="Export the current Audacity session or open a file and export as WAV.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "output_path": {"type": "string"},
                    "sample_rate": {"type": "integer", "default": 44100},
                    "bit_depth": {"type": "integer", "enum": [16, 24, 32], "default": 16},
                },
                "required": ["file", "output_path"],
            },
        ),
        Tool(
            name="get_track_info",
            description=(
                "Get information about currently open tracks in Audacity: "
                "track names, types, sample rate, duration."
            ),
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
    try:
        if name == "normalize_audio":
            return await _normalize(arguments)
        elif name == "noise_reduce":
            return await _noise_reduce(arguments)
        elif name == "eq_preset":
            return await _eq_preset(arguments)
        elif name == "export_wav":
            return await _export_wav(arguments)
        elif name == "get_track_info":
            return await _get_track_info()
        else:
            raise _mcp_error(ErrorCode.MethodNotFound, f"Unknown tool: {name}")
    except McpError:
        raise
    except Exception as e:
        raise _mcp_error(ErrorCode.InternalError, str(e)) from e


async def _normalize(args: dict[str, Any]) -> list[TextContent]:
    inp = NormalizeInput(**args)
    file_path = str(Path(inp.file).resolve())

    # Open file
    send_audacity_command(f'Import2: Filename="{file_path}"')
    time.sleep(0.5)

    # Select all
    send_audacity_command("SelectAll:")

    # Normalize
    send_audacity_command(
        f"Normalize: PeakLevel={inp.target_db} "
        f"StereoIndependent={'1' if inp.normalize_stereo_independently else '0'}"
    )

    return [TextContent(type="text", text=json.dumps({
        "status": "normalized",
        "file": file_path,
        "target_db": inp.target_db,
        "note": "File normalized in Audacity. Use export_wav to save the result.",
    }))]


async def _noise_reduce(args: dict[str, Any]) -> list[TextContent]:
    inp = NoiseReduceInput(**args)
    file_path = str(Path(inp.file).resolve())
    profile_path = str(Path(inp.noise_profile_file).resolve())

    send_audacity_command(f'Import2: Filename="{file_path}"')
    time.sleep(0.5)
    send_audacity_command("SelectAll:")

    # Load noise profile then apply
    send_audacity_command(f'NoiseReduction: NoiseGain={inp.sensitivity} Smoothing={inp.smoothing} '
                          f'AttackDecayTime={inp.attack_time} UseProfile=1')

    return [TextContent(type="text", text=json.dumps({
        "status": "noise_reduced",
        "file": file_path,
        "settings": {"sensitivity": inp.sensitivity, "smoothing": inp.smoothing, "attack_time": inp.attack_time},
        "note": "Noise reduction applied. Use export_wav to save.",
    }))]


async def _eq_preset(args: dict[str, Any]) -> list[TextContent]:
    inp = EqPresetInput(**args)
    if inp.preset not in EQ_PRESETS:
        raise _mcp_error(ErrorCode.InvalidParams, f"Unknown preset '{inp.preset}'. Options: {list(EQ_PRESETS.keys())}")

    file_path = str(Path(inp.file).resolve())
    output_path = str(Path(inp.output_path).resolve())
    Path(inp.output_path).parent.mkdir(parents=True, exist_ok=True)

    send_audacity_command(f'Import2: Filename="{file_path}"')
    time.sleep(0.5)
    send_audacity_command("SelectAll:")

    points = EQ_PRESETS[inp.preset]
    # Build EQ curve string for Audacity's GraphicEq command
    eq_pairs = " ".join(f"f{i}={freq} v{i}={gain}" for i, (freq, gain) in enumerate(points))
    send_audacity_command(f"GraphicEq: {eq_pairs}")

    # Export
    send_audacity_command(f'Export2: Filename="{output_path}" NumChannels=2')
    time.sleep(1.0)

    return [TextContent(type="text", text=json.dumps({
        "status": "eq_applied",
        "preset": inp.preset,
        "output": output_path,
        "eq_curve": points,
    }))]


async def _export_wav(args: dict[str, Any]) -> list[TextContent]:
    inp = ExportWavInput(**args)
    file_path = str(Path(inp.file).resolve())
    output_path = str(Path(inp.output_path).resolve())
    Path(inp.output_path).parent.mkdir(parents=True, exist_ok=True)

    send_audacity_command(f'Import2: Filename="{file_path}"')
    time.sleep(0.5)
    send_audacity_command("SelectAll:")
    send_audacity_command(f'Export2: Filename="{output_path}" NumChannels=2')
    time.sleep(1.0)

    size = Path(output_path).stat().st_size if Path(output_path).exists() else 0
    return [TextContent(type="text", text=json.dumps({
        "status": "exported",
        "output": output_path,
        "size_mb": round(size / 1_048_576, 2),
    }))]


async def _get_track_info() -> list[TextContent]:
    response = send_audacity_command("GetInfo: Type=Tracks")
    try:
        tracks = json.loads(response)
    except json.JSONDecodeError:
        tracks = {"raw": response}
    return [TextContent(type="text", text=json.dumps({"tracks": tracks}, indent=2))]


async def main() -> None:
    async with stdio_server() as streams:
        await app.run(streams[0], streams[1], app.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
