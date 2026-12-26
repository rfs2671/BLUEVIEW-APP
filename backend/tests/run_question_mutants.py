"""Run every question-flow mutant (tests/question_mutants.py) against the real test files and print the table.

    cd backend && PYTHONUTF8=1 python tests/run_question_mutants.py [mutant_name ...]

For each mutant a fresh pytest process loads the mutant as a plugin (QMUTANT=<name>) and runs the question-flow test files with
the lifecycle property test at 200 seeds (one mutant needs seed 48). A mutant is CAUGHT when that run FAILS. A control run with no
mutant must pass first, or the table means nothing. Exit code 0 only when the control passes and every mutant is caught.
Not part of CI (15 pytest runs); run it after touching lib/plan_spot_questions.py or the question tests."""
import glob
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
PATTERN = re.compile(r"spot|group_lifecycle|review_113|changed_refusal|person_confirms|group_answer|not_sure_on|ask_once|"
                     r"finished_reading|question_mutant_guards|unlisted|listed_mark|never_short")


def files():
    return sorted(os.path.relpath(f, BACKEND).replace("\\", "/") for f in glob.glob(os.path.join(HERE, "test_*.py"))
                  if PATTERN.search(os.path.basename(f)))


def run(mutant=None):
    env = dict(os.environ, PYTHONUTF8="1", LIFECYCLE_SEEDS="200",
               PYTHONPATH=os.pathsep.join([HERE, BACKEND, os.environ.get("PYTHONPATH", "")]))
    for k, v in (("APP_BASE_URL", "https://app.levelog.com"), ("MONGO_URL", "mongodb://localhost:27017"),
                 ("DB_NAME", "smoke_test"), ("JWT_SECRET", "smoke_test_secret"), ("QWEN_API_KEY", "x")):
        env.setdefault(k, v)
    if mutant:
        env["QMUTANT"] = mutant
    cmd = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "--tb=line"]
    if mutant:
        cmd += ["-p", "question_mutants"]
    # at most 12 test files to a process (the machine's memory); QMUTANT_HEAVY: the job runner each process goes through
    lead = os.environ.get("QMUTANT_HEAVY")
    if lead:
        cmd = [sys.executable, lead, "--small", "--", "python"] + cmd[1:]
    fs = files()
    for i in range(0, len(fs), 12):
        r = subprocess.run(cmd + fs[i:i + 12], cwd=BACKEND, env=env, capture_output=True, text=True)
        if r.returncode not in (0, 5):
            lines = [l for l in (r.stdout + r.stderr).splitlines() if l.startswith("FAILED") or "Error" in l[:40]]
            return r.returncode, (lines[0][:110] if lines else "")
    return 0, ""


def main(argv):
    sys.path.insert(0, HERE)
    sys.path.insert(0, BACKEND)
    import question_mutants as M
    names = argv or [m.__name__ for m in M.MUTANTS]
    code, why = run(None)
    print(f"control (no mutant): {'passes' if code == 0 else 'FAILS ' + why}", flush=True)
    if code != 0:
        return 2
    caught = 0
    for n in names:
        code, why = run(n)
        ok = code != 0
        caught += ok
        print(f"{'CAUGHT    ' if ok else 'NOT CAUGHT'} {n:32s} {why}", flush=True)
    print(f"{caught}/{len(names)} caught")
    return 0 if caught == len(names) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
