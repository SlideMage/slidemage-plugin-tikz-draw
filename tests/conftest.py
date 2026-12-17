# SPDX-FileCopyrightText: 2026 Stefan Palan
# SPDX-License-Identifier: GPL-3.0-or-later
"""Qt runs offscreen in the tests, with a clipboard of its own.

On the desktop's own platform the copy and paste tests would overwrite the user's clipboard, and fail on Windows: Qt
hands the text over only when asked for it, so Windows' clipboard service, which reads every copy, keeps the clipboard
open until this process handles events again, and the next copies find it locked. Set QT_QPA_PLATFORM to run on
another platform on purpose."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")       # before any test module makes the QApplication
