"""Controller service entry point."""

from __future__ import annotations

import os
import signal
import sys
import threading

from .api import serve_api
from .paths import pid_path, runtime_dir
from .runtime import ServiceRuntime
from .service_log import setup_service_logger, write_service_log


def main() -> int:
    runtime_dir().mkdir(parents=True, exist_ok=True)
    setup_service_logger("controller")
    runtime = ServiceRuntime()
    host = "127.0.0.1"
    port = int(runtime.config["http"]["port"])
    server = serve_api(runtime, host, port)
    runtime.start()
    pid_path().write_text(str(os.getpid()), encoding="utf-8")
    write_service_log("controller", "Controller 服务已开启，监听 127.0.0.1:%s" % port)

    def shutdown(signum, frame) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    try:
        server.serve_forever()
    finally:
        runtime.stop()
        server.server_close()
        try:
            if pid_path().exists() and pid_path().read_text(encoding="utf-8").strip() == str(os.getpid()):
                pid_path().unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
