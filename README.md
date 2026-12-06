# Failure Atlas

Failure Atlas compares the modeled impact of the same outage across two service topologies. The project runs on Python 3.10 or newer with the standard library.

```sh
python3 app.py
```

Open http://127.0.0.1:8765/. Use `--port` to choose another port if needed.

The sample compares a single-region orders database with a cross-region replica. Select a service in the comparison table to inspect its dependency rules. Use the JSON editor to replace the sample, and export the inputs, results, engine version and SHA-256 model digest. The digest identifies the serialized input and is not a signature.

Each model contains a `nodes` array and optionally a `journeys` array of service IDs. Nodes may have dependency `groups` containing a `rule` and `members`. A `quorum` rule also requires an integer `minimum`. Faults are service IDs present in both models. A satisfied group with impaired members propagates degradation; an unsatisfied group makes the dependent service unavailable.

This is a loopback prototype for fictional or sanitized models. It processes data in memory and does not have company accounts, workspace isolation, or a production server.

## Public demo build

Run `python3 build_demo.py /path/to/output` to generate the GitHub Pages version. Simulation runs in the browser and model inputs are kept in the page session. The Python backend remains available for local use.
