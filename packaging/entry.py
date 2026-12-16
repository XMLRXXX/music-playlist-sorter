"""PyInstaller 入口：不依赖包的相对导入路径。"""

from __future__ import annotations

import traceback


def _run() -> int:
    try:
        from music_sorter.app import main
        return main()
    except SystemExit:
        raise
    except BaseException:
        try:
            from music_sorter.config import app_data_dir
            (app_data_dir() / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        raise


if __name__ == "__main__":
    raise SystemExit(_run())