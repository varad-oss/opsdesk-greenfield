"""Background jobs (contract §8.11)."""

from opsdesk.agent.followups import FOLLOW_UP_JOB_KIND, run_follow_up_job
from opsdesk.core.jobs import JobSpec

JOBS: list[JobSpec] = [
    JobSpec(kind=FOLLOW_UP_JOB_KIND, handler=run_follow_up_job),
]
