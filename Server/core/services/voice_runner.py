"""Keeps the voice analysis tool loaded for one live session's windows.
VoiceRunner (core/services/VoiceAnalysis.py) starts it, on the tool's own
Python (VOICE_ANALYSIS_PYTHON), from the tool's folder, so it finds its setup
and log there as when it runs by hand. Standard library only: the tool's
Python has no Django.

    <VOICE_ANALYSIS_PYTHON> voice_runner.py <the tool's .py file>

The tool is imported once, with everything it imports, so only the first
window pays for that. Then for every line on stdin, a WAV's path, it calls
ProcessSingleFile(path, LOG_NAME, SETUP_FILE) the way the tool's own
__main__ does, which writes <path>.txt next to the WAV. For every path one
JSON line goes back on stdout:

    {"ok": true}                    it ran; the caller reads <path>.txt
    {"ok": false, "error": "..."}   it raised; the end of the traceback

Whatever the tool prints, and anything a library or ffmpeg writes to stdout,
goes to stderr (the live process's log), so stdout only carries these lines.
stdin closing (the session finished) ends it.
"""
import json
import os
import runpy
import sys
import traceback

# What the tool's __main__ passes to ProcessSingleFile.
LOG_NAME = "featureExtractor.log"
SETUP_FILE = "FE_Setup.json"
# How much of a traceback goes back in an error.
ERROR_TAIL = 2000

if __name__ == "__main__":
    script = os.path.abspath(sys.argv[1])
    # The answers go on a copy of stdout; stdout itself (file descriptor 1,
    # also for C code and the processes the tool starts) then goes to stderr.
    sys.stdout.flush()
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.stdin.reconfigure(encoding="utf-8")
    # Its own folder on the import path, as when it runs by hand. Imported
    # under another name than __main__, so its __main__ block doesn't run.
    sys.path.insert(0, os.path.dirname(script))
    process_single_file = runpy.run_path(script, run_name="voice_tool")["ProcessSingleFile"]

    while True:
        line = sys.stdin.readline()
        if not line:
            break
        path = line.strip()
        if not path:
            continue
        try:
            process_single_file(path, LOG_NAME, SETUP_FILE)
            answer = {"ok": True}
        except Exception:
            answer = {"ok": False, "error": traceback.format_exc()[-ERROR_TAIL:]}
        answers.write(json.dumps(answer) + "\n")
        answers.flush()
