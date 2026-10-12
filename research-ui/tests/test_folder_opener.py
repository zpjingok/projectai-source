import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import server


class FolderOpenerTests(unittest.TestCase):
    def test_platform_commands_are_mocked_and_never_open_a_real_window(self):
        folder = Path("synthetic strategy folder")
        cases = (
            ("nt", "win32", ["explorer.exe", str(folder)]),
            ("posix", "darwin", ["open", str(folder)]),
            ("posix", "linux", ["xdg-open", str(folder)]),
        )
        for os_name, platform_name, command in cases:
            with self.subTest(platform=platform_name), patch.object(server.subprocess, "Popen") as popen:
                server._open_strategy_folder(folder, os_name=os_name, platform_name=platform_name)
                popen.assert_called_once_with(command, close_fds=True)


if __name__ == "__main__":
    unittest.main()
