"""Run these tests offline with python -m suprsonic.testing, or copy them into your suite."""

import sys
import unittest

from suprsonic import Suprsonic, SuprsonicError
from suprsonic.testing import VideoDownload


def import_video(api: Suprsonic, url: str, *, poll_interval: float = 20) -> str:
    """Example worker. Save the file link only after the job finishes."""
    try:
        result = api.video_download(url, background=True, wait=True, poll_interval=poll_interval)
        result.raise_for_status()
    except SuprsonicError as error:
        if error.code == "video_private":
            return "ask for a public video"
        if error.status == 402:
            return "pause until credits are available"
        raise
    if result.data and result.data["status"] == "done":
        return result.data["download_url"]
    return "still processing"


class SimulatedVideoTests(unittest.TestCase):
    def test_completed_job_returns_the_file_link(self):
        case = VideoDownload("done")
        with case.client() as api:
            self.assertEqual(import_video(api, case.url, poll_interval=0), "https://files.invalid/simulated.mp4")

    def test_private_video_after_poll_asks_for_another_link(self):
        case = VideoDownload("video_private")
        with case.client() as api:
            self.assertEqual(import_video(api, case.url, poll_interval=0), "ask for a public video")

    def test_credit_refusal_pauses_without_polling(self):
        case = VideoDownload("insufficient_credits")
        with case.client() as api:
            self.assertEqual(import_video(api, case.url, poll_interval=0), "pause until credits are available")


if __name__ == "__main__":
    if sys.argv[1:] and sys.argv[1] in ("serve", "video", "-h", "--help"):
        from .video import main
        sys.exit(main(sys.argv[1:]))
    print("SIMULATED video responses. No network, provider calls or credits spent.", flush=True)
    unittest.main(verbosity=2)
