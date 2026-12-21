# SPDX-License-Identifier: MIT
"""The message of the last rang-core release."""

import sys

MESSAGE = """rang-core is now snelkat, and this release holds only this notice.
Uninstall rang-core first (older versions and snelkat both install gemclean):

    pip uninstall rang-core
    pip install snelkat

`import rang` becomes `import snel`; `rang-core run` becomes `snel run`.
To stay on the old version: pip install rang-core==0.6.0
"""


def main():
    sys.stderr.write(MESSAGE)
    return 1
