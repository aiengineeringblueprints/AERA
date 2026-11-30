import json
import subprocess
from pathlib import Path

from aera.grader import docker_state as ds

EMPTY = {"containers": [], "networks": [], "volumes": []}


def make_runner(outputs: dict[str, str]):
    def run(cmd: list[str]) -> str:
        key = " ".join(cmd)
        for prefix, out in outputs.items():
            if key.startswith(prefix):
                return out
        raise subprocess.CalledProcessError(1, cmd)

    return run


def test_snapshot_collects_four_kinds() -> None:
    run = make_runner({
        "docker ps -aq --no-trunc": "b\na\n",
        "docker network ls -q": "n1\n",
        "docker volume ls -q": "",
        "docker image ls -aq --no-trunc": "sha256:i2\nsha256:i1\n",
    })
    assert ds.snapshot(run) == {
        "containers": ["a", "b"], "networks": ["n1"], "volumes": [], "images": ["sha256:i1", "sha256:i2"],
    }


def test_new_items_diff() -> None:
    before = {"containers": ["a"], "networks": [], "volumes": ["v"]}
    after = {"containers": ["a", "c"], "networks": ["n"], "volumes": ["v"]}
    assert ds.new_items(before, after) == {"containers": ["c"], "networks": ["n"], "volumes": [], "images": []}


def test_check_compose_running_all_running() -> None:
    after = {"containers": ["c1", "c2"], "networks": [], "volumes": []}
    run = make_runner({"docker inspect": "c1 running\nc2 running\n"})
    assert ds.check_compose_running(EMPTY, after, run=run).passed


def test_check_compose_running_one_exited() -> None:
    after = {"containers": ["c1", "c2"], "networks": [], "volumes": []}
    run = make_runner({"docker inspect": "c1 running\nc2 exited\n"})
    result = ds.check_compose_running(EMPTY, after, run=run)
    assert not result.passed and "c2" in result.evidence


def test_check_compose_running_nothing_created() -> None:
    assert not ds.check_compose_running(EMPTY, EMPTY, run=make_runner({})).passed


def test_container_info_reads_project_label() -> None:
    run = make_runner({"docker inspect": "c1 running proj\nc2 exited <no value>\n"})
    info = ds.container_info(["c1", "c2"], run)
    assert info["c1"] == ds.ContainerInfo(status="running", project="proj")
    assert info["c2"] == ds.ContainerInfo(status="exited", project="")
    assert ds.container_states(["c1", "c2"], run) == {"c1": "running", "c2": "exited"}


def test_check_compose_running_ignores_stray_container_of_other_project() -> None:
    after = {"containers": ["c1", "c2"], "networks": [], "volumes": []}
    run = make_runner({"docker inspect": "c1 running projX\nc2 exited other\n"})
    result = ds.check_compose_running(EMPTY, after, "projX", run)
    assert result.passed
    assert "stray" in result.evidence and "c2" in result.evidence
    assert result.details == {"stray_containers": 1, "stray_ids": ["c2"]}


def test_check_compose_running_fails_when_project_container_exited() -> None:
    after = {"containers": ["c1"], "networks": [], "volumes": []}
    run = make_runner({"docker inspect": "c1 exited projX\n"})
    result = ds.check_compose_running(EMPTY, after, "projX", run)
    assert not result.passed and "exited" in result.evidence


def test_check_compose_running_fails_without_any_project_container() -> None:
    after = {"containers": ["c2"], "networks": [], "volumes": []}
    run = make_runner({"docker inspect": "c2 running other\n"})
    result = ds.check_compose_running(EMPTY, after, "projX", run)
    assert not result.passed and "projX" in result.evidence
    assert result.details == {"stray_containers": 1, "stray_ids": ["c2"]}


def test_snapshot_roundtrip(tmp_path: Path) -> None:
    snap = {"containers": ["x"], "networks": [], "volumes": []}
    ds.write_snapshot(tmp_path / "s.json", snap)
    assert ds.read_snapshot(tmp_path / "s.json") == snap
    assert json.loads((tmp_path / "s.json").read_text()) == snap


def test_image_info_parses_label_and_tags() -> None:
    lines = {
        "sha256:aaa": "sha256:aaa|aera-1|aera-1-model:latest,other:tag\n",
        "sha256:bbb": "sha256:bbb|<no value>|\n",
        "sha256:ccc": "sha256:ccc||myimage:1\n",
    }

    def run(cmd):
        assert cmd[:4] == ["docker", "image", "inspect", "--format"] and len(cmd) == 6
        return lines[cmd[5]]
    info = ds.image_info(["sha256:aaa", "sha256:bbb", "sha256:ccc"], run)
    assert info["sha256:aaa"] == ds.ImageInfo(project="aera-1", tags=("aera-1-model:latest", "other:tag"))
    assert info["sha256:bbb"] == ds.ImageInfo(project="", tags=())
    assert info["sha256:ccc"] == ds.ImageInfo(project="", tags=("myimage:1",))


def test_image_info_and_container_images_without_ids_do_not_call_docker() -> None:
    def run(cmd):
        raise AssertionError("docker must not be called")
    assert ds.image_info([], run) == {}
    assert ds.container_images([], run) == set()


def test_container_images_collects_image_ids() -> None:
    def run(cmd):
        assert cmd == ["docker", "inspect", "--format", "{{.Image}}", "c1", "c2"]
        return "sha256:aaa\nsha256:aaa\n"
    assert ds.container_images(["c1", "c2"], run) == {"sha256:aaa"}


def test_plan_image_cleanup_attributes_by_label_tag_or_container() -> None:
    infos = {
        "sha256:label": ds.ImageInfo(project="aera-1", tags=()),
        "sha256:tag": ds.ImageInfo(project="", tags=("aera-1-model:latest",)),
        "sha256:tag_old": ds.ImageInfo(project="", tags=("aera-1_model:latest",)),
        "sha256:used": ds.ImageInfo(project="", tags=("custom:1",)),
        "sha256:foreign": ds.ImageInfo(project="other", tags=("other-model:latest",)),
        "sha256:stranger": ds.ImageInfo(project="", tags=("colleague/model:2",)),
        "sha256:dangling": ds.ImageInfo(project="", tags=()),
    }
    plan = ds.plan_image_cleanup(list(infos), infos, "aera-1", {"sha256:used"})
    assert plan.remove == ("sha256:label", "sha256:tag", "sha256:tag_old", "sha256:used")
    assert dict(plan.skipped) == {
        "sha256:foreign": "foreign compose project other",
        "sha256:stranger": "not attributable to this run",
        "sha256:dangling": "not attributable to this run",
    }


def test_plan_image_cleanup_does_not_match_project_prefix_of_another_run() -> None:
    infos = {"sha256:x": ds.ImageInfo(project="", tags=("aera-10-model:latest",))}
    plan = ds.plan_image_cleanup(["sha256:x"], infos, "aera-1", set())
    assert plan.remove == ()
    assert plan.skipped == (("sha256:x", "not attributable to this run"),)


def test_plan_image_cleanup_attributes_registry_path_of_project() -> None:
    infos = {
        "sha256:own": ds.ImageInfo(project="", tags=("localhost:5005/aera-1/iris-classifier:test",)),
        "sha256:other": ds.ImageInfo(project="", tags=("localhost:5005/aera-10/iris-classifier:test",)),
    }
    plan = ds.plan_image_cleanup(list(infos), infos, "aera-1", set())
    assert plan.remove == ("sha256:own",)
    assert dict(plan.skipped) == {"sha256:other": "not attributable to this run"}


def test_image_ref_belongs_to_project() -> None:
    assert ds.image_ref_belongs_to_project("localhost:5005/aera-1/iris-classifier:test", "aera-1")
    assert ds.image_ref_belongs_to_project("aera-1-model:latest", "aera-1")
    assert not ds.image_ref_belongs_to_project("localhost:5005/aera-10/iris-classifier:test", "aera-1")
    assert not ds.image_ref_belongs_to_project("colleague/model:2", "aera-1")


def test_plan_image_cleanup_attributes_the_study_prefix() -> None:
    """The preflight refuses any aera-* image, so one created during the run must be removable."""
    infos = {
        "sha256:agent": ds.ImageInfo(project="", tags=("aera-serving-base:test",)),
        "sha256:colleague": ds.ImageInfo(project="", tags=("klein-bench-tobias:latest",)),
    }
    plan = ds.plan_image_cleanup(list(infos), infos, "aera-20261005-112745-1", set())
    assert plan.remove == ("sha256:agent",)
    assert dict(plan.skipped) == {"sha256:colleague": "not attributable to this run"}


def test_plan_image_cleanup_unknown_image_is_skipped() -> None:
    plan = ds.plan_image_cleanup(["sha256:missing"], {}, "aera-1", set())
    assert plan.remove == () and plan.skipped[0][1] == "not attributable to this run"


def test_image_info_skips_images_that_vanished() -> None:
    """compose down --rmi local removes some images before the cleanup inspects them."""
    def run(cmd):
        if cmd[5] == "sha256:gone":
            raise subprocess.CalledProcessError(1, cmd)
        return f"{cmd[5]}||model:1\n"
    info = ds.image_info(["sha256:gone", "sha256:kept"], run)
    assert list(info) == ["sha256:kept"]
