"""찾기를 지키는 작은 프로세스: 명령 하나를 자기 묶음에서 띄우고, konuri web이 사라지면 묶음째 끈다.

`python guard.py <이어진 파이프의 fd> <명령...>`. konuri web이 그 파이프의 반대쪽을 쥐고 있어서, 멈추기로 닫든
Ctrl+C나 강제 종료로 죽든 여기서는 똑같이 파이프가 끊긴 것으로 보인다. 다른 konuri 코드를 불러오지 않는다.
"""

import os
import select
import signal
import subprocess
import sys

GRACE = 5.0
"""스스로 끝나기를 기다리는 시간(초). 넘으면 강제로 끈다."""


def _stay(*_: object) -> None:
    """묶음에 보낸 신호에 먼저 죽지 않는다. SIG_IGN과 달리 자식이 물려받지 않는다."""


def main() -> None:
    lifeline = int(sys.argv[1])
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, _stay)
    child = subprocess.Popen(sys.argv[2:])
    while child.poll() is None:
        if select.select([lifeline], [], [], 0.2)[0]:
            os.killpg(0, signal.SIGTERM)
            try:
                child.wait(GRACE)
            except subprocess.TimeoutExpired:
                pass
            os.killpg(0, signal.SIGKILL)  # 남은 자식과 이 프로세스까지
    code = child.returncode
    sys.exit(code if code >= 0 else 128 - code)


if __name__ == "__main__":
    main()
