import unittest
from unittest.mock import patch

from app.main import _scheduled_refresh_loop


class ScheduledRefreshTests(unittest.TestCase):
    def test_refreshes_once_on_startup_when_enabled(self):
        with patch("app.main._run_scheduled_refresh") as refresh:
            with patch("app.main._refresh_stop") as stop_event:
                stop_event.wait.return_value = True
                _scheduled_refresh_loop(360, refresh_on_startup=True)

        refresh.assert_called_once_with()
        stop_event.wait.assert_called_once_with(360 * 60)


if __name__ == "__main__":
    unittest.main()
