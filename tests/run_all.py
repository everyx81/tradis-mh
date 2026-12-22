"""모든 테스트를 파일별로 동시에 실행한다: python tests/run_all.py"""
import glob
import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')
jobs = [(os.path.basename(p), subprocess.Popen(
            [sys.executable, p], cwd=here, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT))
        for p in sorted(glob.glob(os.path.join(here, 'test_*.py')))]
bad = 0
for name, job in jobs:
    out = job.communicate()[0].decode('utf-8', 'replace')
    ran = next((ln for ln in out.splitlines() if ln.startswith('Ran ')), '실행되지 않음')
    print(f"{'통과' if job.returncode == 0 else '실패'}  {name}  {ran}")
    if job.returncode:
        bad += 1
        print(out)
sys.exit(1 if bad else 0)
