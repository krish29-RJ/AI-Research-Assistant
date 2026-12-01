import json
import threading
import time
from pathlib import Path
from urllib.request import Request

import pytest

from core.ollama_runtime.model_manager import ModelDownloadError, OllamaModelManager
from core.device_assessment.models import HardwareSnapshot


DIGEST = "sha256:" + "a" * 64


class FakeResponse:
    def __init__(self, body=b"", lines=None):
        self.body = body
        self.lines = list(lines or [])
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def read(self):
        return self.body

    def __iter__(self):
        yield from self.lines

    def close(self):
        self.closed = True


def json_response(value):
    return FakeResponse(body=json.dumps(value).encode())


def tags_response(models=None):
    return json_response({"models": models or []})


def success_pull_lines():
    events = [
        {"status": "pulling manifest"},
        {"status": "downloading layer", "digest": DIGEST, "total": 1000, "completed": 250},
        {"status": "downloading layer", "digest": DIGEST, "total": 1000, "completed": 1000},
        {"status": "verifying sha256 digest"},
        {"status": "writing manifest"},
        {"status": "success"},
    ]
    return [(json.dumps(event) + "\n").encode() for event in events]


def installed_record(name="qwen3.5:2b"):
    return {"name": name, "size": 2_900_000_000, "digest": DIGEST, "details": {}}


def manager_with_responses(tmp_path, responses, **kwargs):
    calls = []

    def opener(request, timeout=30):
        calls.append(request)
        response = responses.pop(0)
        return response

    hardware_probe = kwargs.pop("hardware_probe", lambda: HardwareSnapshot(
        os_name="macOS", architecture="arm64",
        total_memory_bytes=16 * 1024**3,
        available_memory_bytes=16 * 1024**3,
        free_disk_bytes=100 * 1024**3,
    ))
    manager = OllamaModelManager(
        environ={"OLLAMA_HOST": "127.0.0.1:11434"},
        opener=opener,
        storage_dir=tmp_path / "models",
        hardware_probe=hardware_probe,
        **kwargs,
    )
    return manager, calls


def test_catalogue_includes_qwen_model_metadata_and_installed_status(tmp_path):
    manager, calls = manager_with_responses(
        tmp_path,
        [tags_response([installed_record()])],
    )
    catalogue = manager.catalogue()
    assert catalogue["ollama_api_online"] is True
    assert catalogue["storage_path"] == str((tmp_path / "models").resolve())
    assert {item["tag"] for item in catalogue["models"]} == {
        "qwen3.5:0.8b", "qwen3.5:2b", "qwen3.5:4b", "qwen3.5:9b"
    }
    matching = next(item for item in catalogue["models"] if item["tag"] == "qwen3.5:2b")
    assert matching["installed"] is True
    assert matching["digest"] == DIGEST
    assert len(calls) == 1


def test_pull_requires_explicit_approval_before_any_api_request(tmp_path):
    manager, calls = manager_with_responses(tmp_path, [])
    with pytest.raises(ModelDownloadError, match="approval"):
        manager.start_pull("qwen3.5:2b", approved=False)
    assert calls == []


def test_pull_only_accepts_exact_allowlisted_catalogue_tags(tmp_path):
    manager, calls = manager_with_responses(tmp_path, [])
    with pytest.raises(ModelDownloadError, match="catalogue"):
        manager.start_pull("../../custom-model", approved=True)
    assert calls == []


def test_already_installed_model_is_reused_without_pull(tmp_path):
    manager, calls = manager_with_responses(
        tmp_path,
        [tags_response([installed_record()])],
    )
    result = manager.start_pull("qwen3.5:2b", approved=True)
    assert result["action"] == "already_installed"
    assert result["installed"] is True
    assert len(calls) == 1
    assert calls[0].full_url.endswith("/api/tags")


def test_insufficient_disk_space_refuses_before_pull(tmp_path, monkeypatch):
    manager, calls = manager_with_responses(
        tmp_path,
        [tags_response()],
    )
    usage = type("Usage", (), {"free": 1 * 1024**3})
    monkeypatch.setattr("core.ollama_runtime.model_manager.shutil.disk_usage", lambda _: usage)
    with pytest.raises(ModelDownloadError, match="Not enough free disk space"):
        manager.start_pull("qwen3.5:2b", approved=True)
    assert len(calls) == 1
    assert calls[0].full_url.endswith("/api/tags")


def test_download_stream_reports_progress_then_verifies_installed_digest(tmp_path):
    manager, calls = manager_with_responses(
        tmp_path,
        [
            tags_response(),
            FakeResponse(lines=success_pull_lines()),
            tags_response([installed_record()]),
        ],
    )
    started = manager.start_pull("qwen3.5:2b", approved=True)
    assert started["action"] == "started"
    job_id = started["job"]["job_id"]
    manager._thread.join(timeout=3)
    status = manager.job_status(job_id)
    assert status["state"] == "completed"
    assert status["verification"] == "verified_by_ollama"
    assert status["installed"] is True
    assert status["final_digest"] == DIGEST
    assert status["layer_progress_percent"] == 100.0
    pull_request = next(request for request in calls if request.full_url.endswith("/api/pull"))
    body = json.loads(pull_request.data.decode())
    assert body == {"model": "qwen3.5:2b", "stream": True}


def test_success_without_digest_verification_is_not_reported_as_verified(tmp_path):
    manager, _ = manager_with_responses(
        tmp_path,
        [
            tags_response(),
            FakeResponse(lines=[(json.dumps({"status": "success"}) + "\n").encode()]),
            tags_response([installed_record()]),
        ],
    )
    started = manager.start_pull("qwen3.5:2b", approved=True)
    manager._thread.join(timeout=3)
    status = manager.job_status(started["job"]["job_id"])
    assert status["state"] == "failed"
    assert status["verification"] == "pending"
    assert "SHA-256" in status["error"]


def test_cancel_closes_pull_stream_and_marks_job_paused_for_resume(tmp_path):
    closed = threading.Event()

    class BlockingResponse(FakeResponse):
        def __iter__(self):
            yield (json.dumps({"status": "downloading layer", "total": 100, "completed": 10}) + "\n").encode()
            closed.wait(timeout=3)

        def close(self):
            super().close()
            closed.set()

    manager, _ = manager_with_responses(
        tmp_path,
        [tags_response(), BlockingResponse()],
    )
    started = manager.start_pull("qwen3.5:2b", approved=True)
    job_id = started["job"]["job_id"]
    manager.cancel(job_id)
    manager._thread.join(timeout=3)
    status = manager.job_status(job_id)
    assert status["state"] == "cancelled"
    assert "resume" in status["status"].lower()


def test_only_one_download_can_run_at_a_time(tmp_path):
    closed = threading.Event()

    class BlockingResponse(FakeResponse):
        def __iter__(self):
            yield (json.dumps({"status": "downloading layer"}) + "\n").encode()
            closed.wait(timeout=3)

        def close(self):
            super().close()
            closed.set()

    manager, _ = manager_with_responses(tmp_path, [tags_response(), BlockingResponse()])
    started = manager.start_pull("qwen3.5:2b", approved=True)
    with pytest.raises(ModelDownloadError, match="already in progress"):
        manager.start_pull("qwen3.5:4b", approved=True)
    manager.cancel(started["job"]["job_id"])
    manager._thread.join(timeout=3)


def test_job_lookup_rejects_unknown_job_id(tmp_path):
    manager, _ = manager_with_responses(tmp_path, [])
    with pytest.raises(ModelDownloadError, match="not found"):
        manager.job_status("not-a-job")


def test_cancel_rejects_unknown_job_id(tmp_path):
    manager, _ = manager_with_responses(tmp_path, [])
    with pytest.raises(ModelDownloadError, match="not found"):
        manager.cancel("not-a-job")


def test_cancel_after_completion_does_not_change_completed_state(tmp_path):
    manager, _ = manager_with_responses(
        tmp_path,
        [tags_response(), FakeResponse(lines=success_pull_lines()), tags_response([installed_record()])],
    )
    started = manager.start_pull("qwen3.5:2b", approved=True)
    manager._thread.join(timeout=3)
    result = manager.cancel(started["job"]["job_id"])
    assert result["state"] == "completed"


def test_catalogue_can_be_read_without_an_available_ollama_service(tmp_path):
    def unavailable(request, timeout=30):
        raise OSError("connection refused")

    manager = OllamaModelManager(
        environ={"OLLAMA_HOST": "127.0.0.1:11434"},
        opener=unavailable,
        storage_dir=tmp_path / "models",
    )
    result = manager.catalogue()
    assert result["ollama_api_online"] is False
    assert result["installed_models"] == []
    assert len(result["models"]) == 4


def test_download_is_refused_when_current_available_ram_is_too_low(tmp_path):
    manager, calls = manager_with_responses(
        tmp_path,
        [tags_response()],
        hardware_probe=lambda: HardwareSnapshot(
            os_name="Windows", architecture="x86_64",
            total_memory_bytes=8 * 1024**3,
            available_memory_bytes=3 * 1024**3,
            free_disk_bytes=100 * 1024**3,
        ),
    )
    with pytest.raises(ModelDownloadError, match="memory requirements"):
        manager.start_pull("qwen3.5:2b", approved=True)
    assert len(calls) == 1
    assert calls[0].full_url.endswith("/api/tags")


def test_catalogue_marks_only_memory_eligible_models_for_current_device(tmp_path):
    manager, _ = manager_with_responses(
        tmp_path,
        [tags_response()],
        hardware_probe=lambda: HardwareSnapshot(
            os_name="macOS", architecture="arm64",
            total_memory_bytes=16 * 1024**3,
            available_memory_bytes=5 * 1024**3,
            free_disk_bytes=100 * 1024**3,
        ),
    )
    result = manager.catalogue()
    eligible = {item["tag"] for item in result["models"] if item["recommended_for_current_device"]}
    assert eligible == {"qwen3.5:0.8b", "qwen3.5:2b"}


def test_cancelled_pull_can_be_requested_again_for_ollama_resume(tmp_path):
    closed = threading.Event()

    class FirstPullResponse(FakeResponse):
        def __iter__(self):
            yield (json.dumps({"status": "downloading layer", "total": 100, "completed": 25}) + "\n").encode()
            closed.wait(timeout=3)

        def close(self):
            super().close()
            closed.set()

    manager, calls = manager_with_responses(
        tmp_path,
        [
            tags_response(),
            FirstPullResponse(),
            tags_response(),
            FakeResponse(lines=success_pull_lines()),
            tags_response([installed_record()]),
        ],
    )
    first = manager.start_pull("qwen3.5:2b", approved=True)
    manager.cancel(first["job"]["job_id"])
    manager._thread.join(timeout=3)
    assert manager.job_status(first["job"]["job_id"])["state"] == "cancelled"

    second = manager.start_pull("qwen3.5:2b", approved=True)
    manager._thread.join(timeout=3)
    assert second["action"] == "started"
    assert manager.job_status(second["job"]["job_id"])["state"] == "completed"
    pull_requests = [request for request in calls if request.full_url.endswith("/api/pull")]
    assert len(pull_requests) == 2
    assert [json.loads(request.data.decode())["model"] for request in pull_requests] == [
        "qwen3.5:2b", "qwen3.5:2b"
    ]
