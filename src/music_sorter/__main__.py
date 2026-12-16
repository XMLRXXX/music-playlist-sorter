from __future__ import annotations

import traceback


def _entry() -> int:
    try:
        from .app import main
        return main()
    except SystemExit:
        raise
    except BaseException:
        try:
            from .config import app_data_dir
            (app_data_dir() / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        raise


if __name__ == "__main__":
    raise SystemExit(_entry())