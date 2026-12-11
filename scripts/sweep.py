# Probe: run the new readers (gem, jibe, oracle, amazon, phenom) from GitHub's servers
import io, os, sys, contextlib, runpy
os.makedirs("out-test", exist_ok=True)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    try:
        runpy.run_path("scripts/sweep_body.py", run_name="__main__")
    except Exception as e:
        print("PROBE CRASH:", repr(e))
open("out-test/sweep.md", "w").write("# Probe of new readers\n\n```\n" + buf.getvalue() + "```\n")
print(buf.getvalue())
