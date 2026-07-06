from physpi_runtime.generated_types import Job, RunManifest


def test_job_typeddict_accepts_required_fields():
    job: Job = {"schema_version": "0.1", "job_id": "abc12345", "kind": "code", "duration_s": 2.0}
    assert job["kind"] == "code"


def test_run_manifest_typeddict_accepts_required_fields():
    manifest: RunManifest = {
        "schema_version": "0.1",
        "run_id": "20260705T093000Z-abcd1234",
        "status": "completed",
        "job": "job/job-1.json",
        "artifacts": {},
    }
    assert manifest["status"] == "completed"
