"""Install only the reviewed Python 5 binding using the shared C2 installer."""

import os
from pathlib import Path
import sys


if __name__ == '__main__':
    if os.geteuid() != 0 or not sys.flags.isolated or not __debug__:
        sys.exit('Use an administrator-owned verified release with Python -I -B')
    root = Path(__file__).resolve().parents[1]
    for path in (root, *root.parents):
        info = path.lstat()
        if info.st_uid != 0 or info.st_mode & 0o022:
            sys.exit('Release directory and parents must be protected')
    sys.path.insert(0, str(root))
    from deploy.add_python04 import BANDPASS, main

    main(BANDPASS)
