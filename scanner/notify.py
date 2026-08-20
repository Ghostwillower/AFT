"""Desktop notifications with a console fallback that always fires.

Platform is auto-detected and the native mechanism is used:
  * Linux   -> notify-send (libnotify)
  * macOS    -> osascript 'display notification'
  * Windows  -> PowerShell toast (BurntToast-free, uses WinRT)

If the native command is missing or fails, we still print the alert to the
log/console, so a notification is never silently lost.
"""

from __future__ import annotations

import logging
import platform
import shutil
import subprocess
from typing import List

from .models import Finding

log = logging.getLogger("scanner.notify")


class Notifier:
    def __init__(self, max_notifications: int = 5):
        self.max_notifications = max_notifications
        self.system = platform.system()  # 'Linux', 'Darwin', 'Windows'

    # -- public API ---------------------------------------------------------

    def notify_findings(self, findings: List[Finding]) -> None:
        """Alert on a batch of new findings, collapsing overflow to a summary."""
        if not findings:
            return

        head = findings[: self.max_notifications]
        overflow = findings[self.max_notifications:]

        for f in head:
            title = f"\U0001F6A8 {f.severity}: {f.cve_id}"
            body = f"{f.title}\n{f.url}"
            log.warning("ALERT %s", f.summary_line())
            self._send(title, body)

        if overflow:
            title = f"\U0001F6A8 +{len(overflow)} more new vulnerabilities"
            body = ", ".join(f.cve_id for f in overflow[:20])
            if len(overflow) > 20:
                body += ", ..."
            log.warning("ALERT (+%d more) %s", len(overflow), body)
            self._send(title, body)

    def test(self) -> bool:
        """Fire a sample notification to prove the channel works."""
        ok = self._send(
            "\U0001F6A8 zeroday-scanner test",
            "If you can see this, desktop notifications are working.",
        )
        if ok:
            log.info("Test notification dispatched via %s backend.", self.system)
        else:
            log.warning(
                "Native notification backend unavailable on %s; "
                "alerts will still print to this console/log.",
                self.system,
            )
        return ok

    # -- backends -----------------------------------------------------------

    def _send(self, title: str, body: str) -> bool:
        try:
            if self.system == "Linux":
                return self._send_linux(title, body)
            if self.system == "Darwin":
                return self._send_macos(title, body)
            if self.system == "Windows":
                return self._send_windows(title, body)
        except Exception as exc:  # never let a notifier failure crash a poll
            log.debug("Notification backend error: %s", exc)
        return False

    def _send_linux(self, title: str, body: str) -> bool:
        if not shutil.which("notify-send"):
            return False
        subprocess.run(
            ["notify-send", "--app-name=zeroday-scanner", "--urgency=critical", title, body],
            check=False,
        )
        return True

    def _send_macos(self, title: str, body: str) -> bool:
        if not shutil.which("osascript"):
            return False
        # Escape double quotes for the AppleScript string literals.
        safe_title = title.replace('"', '\\"')
        safe_body = body.replace('"', '\\"').replace("\n", " ")
        script = f'display notification "{safe_body}" with title "{safe_title}"'
        subprocess.run(["osascript", "-e", script], check=False)
        return True

    def _send_windows(self, title: str, body: str) -> bool:
        if not shutil.which("powershell"):
            return False
        safe_title = title.replace("'", "''")
        safe_body = body.replace("'", "''").replace("\n", " ")
        ps = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
            "ContentType = WindowsRuntime] > $null;"
            "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
            "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
            f"$t.GetElementsByTagName('text')[0].AppendChild($t.CreateTextNode('{safe_title}')) > $null;"
            f"$t.GetElementsByTagName('text')[1].AppendChild($t.CreateTextNode('{safe_body}')) > $null;"
            "$n = [Windows.UI.Notifications.ToastNotification]::new($t);"
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
            "'zeroday-scanner').Show($n);"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False)
        return True
