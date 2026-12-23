"""Fake readers for test_interaction.py. They open no window."""
import json
import os
import sys
import time

mode, pdf = sys.argv[1:]
assert os.environ["READER_BENCH"] == "interaction"


def say(**record):
    print(json.dumps(record), flush=True)


if mode == "hang":
    time.sleep(60)
switch = 150.0 if mode == "slow" else 20.0
for number in range(29 if mode == "few-switches" else 30):
    say(event="subtab_switch", ms=switch + number)
if mode == "crash":
    sys.exit(3)
if mode == "noise":
    print("loading")
for number in range(299 if mode == "few-frames" else 300):
    # 10% of the frames of the slow reader miss the target.
    say(event="frame", ms=40.0 if mode == "slow" and number % 10 == 0 else 16.0)
for number in range({"old": 0, "few-selections": 29, "many-selections": 31}.get(mode, 30)):
    say(event="selection", ms=(150.0 if mode == "slow" else 5.0) + number)
if mode == "damage":
    with open(pdf, "ab") as file:
        file.write(b"x")
if mode != "truncated":
    say(event="done")
sys.exit(4 if mode == "late-crash" else 0)
