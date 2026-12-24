"""Command line control for the controller service."""

from __future__ import annotations

import json
import sys

from . import service_control


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print("用法: smart-com-ctl start|stop|restart|status")
        return 0
    action = args[0]
    try:
        if action == "start":
            result = service_control.start()
        elif action == "stop":
            result = service_control.stop()
        elif action == "restart":
            result = service_control.restart()
        elif action == "status":
            result = service_control.status()
        else:
            print("未知命令: %s" % action)
            return 2
    except Exception as exc:
        print(str(exc))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
