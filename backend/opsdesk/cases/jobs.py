"""Background jobs (contract §8.11)."""

from opsdesk.cases import duplicates
from opsdesk.cases.events import FIND_DUPLICATES
from opsdesk.core.jobs import JobSpec

JOBS: list[JobSpec] = [JobSpec(kind=FIND_DUPLICATES, handler=duplicates.run)]
