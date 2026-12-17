"""PyInstaller 진입 스크립트 (GUI / CLI 공용)."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from semantic_file_search.app import main

    sys.exit(main())
