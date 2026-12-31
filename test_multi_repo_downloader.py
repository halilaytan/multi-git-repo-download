import importlib.util
import os
import tempfile
import unittest
from pathlib import Path


SPEC = importlib.util.spec_from_file_location(
    "multi_repo_downloader",
    Path(__file__).with_name("multi-repo-downloader.py"),
)
DOWNLOADER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DOWNLOADER)


class NormalizeGitHubUrlTests(unittest.TestCase):
    def test_valid_repository_url(self):
        self.assertEqual(
            DOWNLOADER.normalize_github_url("https://github.com/octocat/Hello-World"),
            ("repo", "octocat/Hello-World"),
        )

    def test_git_suffix_is_removed_compatibly(self):
        self.assertEqual(
            DOWNLOADER.normalize_github_url("https://github.com/octocat/Hello-World.git"),
            ("repo", "octocat/Hello-World"),
        )

    def test_org_repository_url_is_supported(self):
        self.assertEqual(
            DOWNLOADER.normalize_github_url(
                "https://github.com/orgs/github/repositories"
            ),
            ("org", "github"),
        )

    def test_traversal_segments_are_rejected(self):
        self.assertIsNone(
            DOWNLOADER.normalize_github_url("https://github.com/../outside")
        )
        self.assertIsNone(
            DOWNLOADER.normalize_github_url("https://github.com/octocat/..")
        )

    def test_invalid_hostname_is_rejected(self):
        self.assertIsNone(
            DOWNLOADER.normalize_github_url("https://example.com/octocat/Hello-World")
        )


class SafeDestinationTests(unittest.TestCase):
    def test_destination_must_remain_inside_download_directory(self):
        original_dest = DOWNLOADER.DEST
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            DOWNLOADER.DEST = temp_path / "git-repos"
            DOWNLOADER.DEST.mkdir()
            try:
                self.assertTrue(
                    DOWNLOADER.is_safe_destination(DOWNLOADER.DEST / "owner/repo")
                )
                outside = temp_path / "outside"
                outside.mkdir()
                (DOWNLOADER.DEST / "owner").symlink_to(outside, target_is_directory=True)
                self.assertFalse(
                    DOWNLOADER.is_safe_destination(DOWNLOADER.DEST / "owner/repo")
                )
            finally:
                DOWNLOADER.DEST = original_dest


if __name__ == "__main__":
    unittest.main()
