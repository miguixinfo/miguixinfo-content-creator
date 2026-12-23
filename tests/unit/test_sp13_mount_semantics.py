import json
from pathlib import Path

import pytest

from scripts.spikes import sp13_mount_semantics as spike


def test_reports_the_three_measurements_on_a_local_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = [str(tmp_path), "--reads=20", "--repetitions=2", "--lines=5", "--settle=0"]

    assert spike.main(arguments) == 0

    figures = json.loads(capsys.readouterr().out)
    assert figures["atomic"]["complete"] == 20
    assert figures["visibility"]["repetitions"] == 2
    assert figures["appends"]["file_per_process"]["lost"] == 0


def test_refuses_a_folder_with_files(tmp_path: Path) -> None:
    (tmp_path / "other").touch()

    with pytest.raises(SystemExit):
        spike.main([str(tmp_path)])

    assert [path.name for path in tmp_path.iterdir()] == ["other"]
