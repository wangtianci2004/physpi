"""physpi_runtime — host-side job executor for PhysPi.

Subcommands (see `physpi-runtime --help`):
    exec      run a job.json to full artifacts under runs/<run_id>/
    validate  static check + dry run of a script (cheap pre-flight)
    query     TraceQuery DSL / read-only SQL over a run's parquet traces
    probe     extract video frames as PNGs for the agent to look at
    gc        clean old runs
"""

__version__ = "0.1.0"
