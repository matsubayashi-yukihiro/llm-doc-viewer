"""Exercise the real App Server sandbox on disposable files, without calling a model."""

import asyncio
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from folio import codex, storage, workspace
from folio.calculations import AnalysisTools


async def check(session, work, tools):
    await session.start(codex.DEFAULT_MODEL, codex.DEFAULT_EFFORT, "Sandbox check", tools)

    async def shell(command):
        result = await work.call("workspace_shell", {"command": command}, tools, session.execute)
        return json.loads(result["contentItems"][0]["text"])

    async def apply(path):
        change = f"*** Begin Patch\n*** Add File: {path}\n+verified\n*** End Patch\n"
        result = await work.call("workspace_patch", {"patch": change}, tools, session.execute)
        return result["success"]

    if not work.access["roots"]:
        assert await apply("output/copy.txt")
        assert (await shell('cat "$FOLIO_OUTPUT/copy.txt"'))["stdout"].strip() == "verified"
        return

    assert (await shell("printf success > edited.md"))["exitCode"] == 0
    assert await apply("added.md")
    for path in ("../app", "../data", "link", "../unrelated"):
        assert (await shell(f"printf fail > {path}/original"))["exitCode"] != 0
        assert not await apply(f"{path}/new")
    assert (await shell("cat added.md"))["stdout"].strip() == "verified"

    def stop(*_):
        raise asyncio.CancelledError

    session.emit = stop
    try:
        await shell("sleep 3 && touch late")
    except asyncio.CancelledError:
        # Keep the process and directory alive past the command's deadline.
        # Otherwise shutdown or temporary-directory cleanup could mask a late write.
        await asyncio.sleep(3)
    else:
        raise AssertionError("Command did not stop")


def run():
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        for name in ("app", "data", "unrelated", "work"):
            directory = base / name
            directory.mkdir()
            (directory / "original").write_text("unchanged")
        root = base / "work"
        (root / "link").symlink_to(base / "app")
        with (
            patch.object(storage, "ROOT", base / "app"),
            patch.object(storage, "HOME", base / "data"),
        ):
            for roots in ([], [str(root)]):
                work = workspace.Workspace(dict(roots=roots, links={}), [], None)
                tools = AnalysisTools(dict(_workspace=work))
                codex.call(check, work, tools, timeout=30, work=work)
        assert (root / "edited.md").read_text() == "success"
        assert (root / "added.md").read_text().strip() == "verified"
        assert not (root / "late").exists()
        for name in ("app", "data", "unrelated"):
            directory = base / name
            assert (directory / "original").read_text() == "unchanged"
            assert not (directory / "new").exists()
    print("PASS: shell, patch, cancellation and protected paths")


if __name__ == "__main__":
    run()
