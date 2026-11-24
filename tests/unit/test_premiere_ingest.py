from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from wedding_editor import premiere_ingest
from wedding_editor.core.policy import build_policy


def test_premiere_multi_root_index_probes_only_exact_files(
    tmp_path: Path, monkeypatch
) -> None:
    camera_a = tmp_path / "drive-a" / "Camera A"
    camera_b = tmp_path / "drive-b" / "Camera B"
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    for folder in (camera_a, camera_b, output, tools):
        folder.mkdir(parents=True, exist_ok=True)
    clip_a = camera_a / "a.mp4"
    clip_b = camera_b / "b.mov"
    clip_a.write_bytes(b"camera-a")
    clip_b.write_bytes(b"camera-b")
    policy = build_policy(
        sources=(camera_a, camera_b),
        output_root=output,
        tools_dir=tools,
    )
    config = SimpleNamespace(
        ffmpeg_dir=tools,
        ffprobe_exe=tools / "ffprobe.exe",
        output_root=output,
    )

    class FakePinned:
        def verify(self) -> None:
            return None

    calls: list[str] = []

    def fake_run_tool(executable, args, **kwargs):
        calls.append(args[-1])
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({
                "format": {"duration": "3.0", "format_name": "mov"},
                "streams": [{
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1920,
                    "height": 1080,
                    "avg_frame_rate": "25/1",
                    "duration": "3.0",
                    "nb_frames": "75",
                    "time_base": "1/12800",
                    "duration_ts": "38400",
                }],
            }),
            stderr="",
        )

    monkeypatch.setattr(premiere_ingest, "load_pinned_tools", lambda _root: FakePinned())
    monkeypatch.setattr(premiere_ingest, "run_tool", fake_run_tool)
    index_path = output / "premiere-ingest" / "sequence.json"

    counts = premiere_ingest._write_premiere_multi_root_index(
        [clip_a, clip_b],
        index_path=index_path,
        config=config,
        policy=policy,
    )

    payload = json.loads(index_path.read_text(encoding="utf-8"))
    assert counts == {"videos": 2, "photos": 0, "audio": 0, "total": 2}
    assert set(calls) == {str(clip_a), str(clip_b)}
    assert {item["source_path"] for item in payload["files"]} == {
        str(clip_a), str(clip_b)
    }
    assert len(payload["source_roots"]) == 2
    assert payload["index_mode"] == "premiere_multi_root_ffprobe_metadata_only"
