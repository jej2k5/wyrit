# Phase 36 handoff

Start a fresh demo for each scenario. It binds to IPv4 loopback and prints the address. Stop it with Ctrl+C or SIGTERM. The process removes its temporary state.

```sh
wyrit demo
wyrit demo --port 4791 --no-open
python -S scripts/demo.py --port 4791 --no-open
```

From the checkout root, use the `demo` object from `build.yaml` as the recorder's JSON argument. Run these commands in the environment that has `buildctl_drafts.recorder` and its browser installed.

```sh
demo_json="$(python -c 'import json; print(json.dumps(json.load(open("build.yaml"))["demo"]))')"
python -m buildctl_drafts.recorder --demo "$demo_json" --scenario docs/demo/scenario.json --out demo-output/console-tour
python -m buildctl_drafts.recorder --demo "$demo_json" --scenario docs/demo/worklet-review.json --out demo-output/worklet-review
python -m buildctl_drafts.recorder --demo "$demo_json" --scenario docs/demo/recording.json --out demo-output/recording
```

Save the resulting GIFs under `docs/media/` as `console-tour.gif`, `worklet-review.gif`, and `recording.gif`.

Run the offline checks.

```sh
python -m unittest discover -s tests
```
