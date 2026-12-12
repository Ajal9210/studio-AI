from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

import pytest

from wedding_editor.cloud.connector import CloudConnector, CloudConnectorError

ROOT = Path(__file__).resolve().parents[2]
TASKS_MODULE = ROOT / "cloud-api" / "app" / "api" / "tasks.py"


def _server_validator():
    """Load the API metadata validator from AST without importing its service stack."""
    source = TASKS_MODULE.read_text(encoding="utf-8")
    tree = ast.parse(source)
    wanted = {"_validate_metadata", "_normalize_metadata_key", "_is_forbidden_metadata_key"}
    functions = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    assert {node.name for node in functions} == wanted

    constants = {}
    regex = None
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        if target.id in {"FORBIDDEN_OPTION_KEYS", "SENSITIVE_KEY_SUFFIXES"}:
            constants[target.id] = ast.literal_eval(node.value)
        elif target.id == "LOCAL_PATH":
            assert isinstance(node.value, ast.Call)
            pattern = ast.literal_eval(node.value.args[0])
            flags = re.IGNORECASE if "IGNORECASE" in ast.unparse(node.value) else 0
            regex = re.compile(pattern, flags)

    assert regex is not None
    namespace = {
        "Any": Any,
        "re": re,
        "json": __import__("json"),
        "MAX_RESULT_BYTES": 64 * 1024,
        "LOCAL_PATH": regex,
        **constants,
    }
    module = ast.Module(body=functions, type_ignores=[])
    exec(compile(module, str(TASKS_MODULE), "exec"), namespace)
    return namespace["_validate_metadata"]


@pytest.mark.parametrize(
    "key",
    ["filePath", "sourcePath", "Path", "localPath", "videoFile", "thumbnailBytes"],
)
def test_desktop_connector_rejects_camel_case_and_sensitive_suffix_keys(key: str):
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({key: "safe-looking-value"})


@pytest.mark.parametrize(
    "key",
    ["filePath", "sourcePath", "Path", "localPath", "videoFile", "thumbnailBytes"],
)
def test_cloud_api_rejects_camel_case_and_sensitive_suffix_keys(key: str):
    with pytest.raises(ValueError):
        _server_validator()({key: "safe-looking-value"})


@pytest.mark.parametrize(
    "value",
    [
        r"C:\Media\clip.mp4",
        "D:/Archive/clip.mov",
        r"\\server\share\clip.mp4",
        "file:///C:/Media/clip.mp4",
        "/private/tmp/clip.mp4",
        "/var/media/clip.mov",
        "./relative/clip.mp4",
        "../clips/clip.mp4",
        "~/Videos/clip.mp4",
        "IMG_0042.mov",
    ],
)
def test_desktop_connector_rejects_local_and_media_paths(value: str):
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({"note": value})


@pytest.mark.parametrize(
    "value",
    [
        r"C:\Media\clip.mp4",
        "D:/Archive/clip.mov",
        r"\\server\share\clip.mp4",
        "file:///C:/Media/clip.mp4",
        "/private/tmp/clip.mp4",
        "/var/media/clip.mov",
        "./relative/clip.mp4",
        "../clips/clip.mp4",
        "~/Videos/clip.mp4",
        "IMG_0042.mov",
    ],
)
def test_cloud_api_rejects_local_and_media_paths(value: str):
    with pytest.raises(ValueError):
        _server_validator()({"note": value})


@pytest.mark.parametrize(
    "value",
    [
        "https://cloud.example.com/api/v1/tasks",
        "http://127.0.0.1:8000/account",
        "profile: wedding",
        "file size is reviewed locally",
        "A lovely wedding highlight reel",
    ],
)
def test_both_layers_allow_non_path_metadata_text(value: str):
    payload = {"note": value, "file_size": 1024, "source_media_policy": "local_only"}
    assert CloudConnector._metadata_only(payload) == payload
    _server_validator()(payload)
