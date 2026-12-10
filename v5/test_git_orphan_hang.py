"""2026-11-30 사고 재현: git이 남긴 하위 프로그램이 출력 통로를 쥐고 있어도 실행권 확인이 멈추지 않아야 한다."""
import subprocess
import sys
import time
import unittest

from session_guard import run_detached_output

# 손자 프로그램을 출력 통로를 물려준 채 띄워 두고 부모는 바로 끝난다(git push → credential-manager store 상황)
LEAVE_ORPHAN = ("import subprocess,sys;"
                "subprocess.Popen([sys.executable,'-c','import time;time.sleep(40)']);"
                "print('ok');sys.stderr.write('warn')")
# 부모도 끝나지 않는 경우: 시간 초과로 끊겨야 한다
HANG_WITH_ORPHAN = ("import subprocess,sys,time;"
                    "subprocess.Popen([sys.executable,'-c','import time;time.sleep(40)']);"
                    "time.sleep(40)")


class OrphanPipeTests(unittest.TestCase):
    def test_returns_when_parent_exits_even_if_child_lingers(self):
        t = time.monotonic()
        r = run_detached_output([sys.executable, '-c', LEAVE_ORPHAN], None, None, 20)
        self.assertLess(time.monotonic() - t, 10)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), b'ok')
        self.assertEqual(r.stderr, b'warn')

    def test_timeout_does_not_block_on_lingering_child(self):
        t = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            run_detached_output([sys.executable, '-c', HANG_WITH_ORPHAN], None, None, 2)
        self.assertLess(time.monotonic() - t, 10)

    def test_input_is_passed(self):
        r = run_detached_output([sys.executable, '-c', 'import sys;sys.stdout.write(sys.stdin.read().upper())'], b'abc', None, 20)
        self.assertEqual(r.stdout, b'ABC')


if __name__ == '__main__':
    unittest.main()
