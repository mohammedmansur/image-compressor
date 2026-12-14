import json
import sys

import pytest

from imgcompress.api import collect_images, parse_size
from imgcompress.cli import main
from tests.test_engine import noisy


def test_parse_size():
    assert parse_size("200KB") == 204800
    assert parse_size("1.5 mb") == 1572864
    assert parse_size(500) == 500
    assert parse_size(None) is None
    for bad in ("abc", "0KB", "5GBs"):
        with pytest.raises(ValueError):
            parse_size(bad)


def test_collect_skips_previous_outputs(tmp_path):
    for name in ("a.png", "a_compressed.png", "note.txt"):
        (tmp_path / name).write_bytes(b"x")
    assert [p.name for p in collect_images([str(tmp_path)])] == ["a.png"]


def test_compress_json(tmp_path, capsys):
    noisy((600, 400)).save(tmp_path / "صورة.png")
    code = main(["compress", str(tmp_path), "-f", "webp", "-m", "50KB", "-o", str(tmp_path / "out"), "--json"])
    report = json.loads(capsys.readouterr().out)
    assert code == 0 and report["succeeded"] == 1
    f = report["files"][0]
    assert f["output"].endswith(".webp") and f["output_bytes"] <= 51200 and f["met_max_size"]


def test_estimate_writes_nothing(tmp_path, capsys):
    noisy((300, 200)).save(tmp_path / "a.png")
    assert main(["estimate", str(tmp_path / "a.png"), "-f", "jpg", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["files"][0]["estimated_bytes"] > 0
    assert [p.name for p in tmp_path.iterdir()] == ["a.png"]


def test_exit_codes(tmp_path, capsys):
    (tmp_path / "bad.jpg").write_bytes(b"junk")
    assert main(["compress", str(tmp_path / "bad.jpg"), "--json"]) == 1
    assert main(["compress", str(tmp_path / "missing.png")]) == 2
    assert main(["compress", str(tmp_path), "-f", "gif"]) == 2


def test_mcp_server_end_to_end(tmp_path):
    """Start the real server as a subprocess and call its tool, as an agent would."""
    pytest.importorskip("mcp")
    import asyncio

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    noisy((300, 200)).save(tmp_path / "a.png")

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "imgcompress.mcp_server"])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = {t.name for t in (await session.list_tools()).tools}
                result = await session.call_tool("compress_images", {"inputs": [str(tmp_path)], "format": "jpg"})
                return tools, result

    tools, result = asyncio.run(run())
    assert tools == {"compress_images", "estimate_images"}
    assert "a_compressed.jpg" in result.content[0].text
    assert (tmp_path / "a_compressed.jpg").exists()
