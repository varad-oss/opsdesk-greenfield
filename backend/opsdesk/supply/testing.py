"""Read-only supplier fixtures for consumers. Each fake represents a single agency."""

from opsdesk.core import tenancy
from opsdesk.core.errors import not_found
from opsdesk.supply.schemas import ReconfirmResult, WaiverRequest
from opsdesk.supply.threads import require_service


class FakeSupply:
    def __init__(
        self,
        agency_id: str,
        *,
        waivers: tuple[WaiverRequest, ...] = (),
        confirmations: dict[str, ReconfirmResult] | None = None,
    ) -> None:
        self.agency_id = agency_id
        self.waivers = {w.id: w.model_copy(deep=True) for w in waivers}
        self.confirmations = {ref: value.model_copy(deep=True) for ref, value in (confirmations or {}).items()}

    def _visible(self) -> bool:
        require_service()
        ctx = tenancy.current()
        return ctx.is_staff or ctx.agency_id == self.agency_id

    async def get_waiver(self, waiver_id: str) -> WaiverRequest:
        if not self._visible() or waiver_id not in self.waivers:
            raise not_found("waiver")
        return self.waivers[waiver_id].model_copy(deep=True)

    async def reconfirm(self, booking_ref: str) -> ReconfirmResult:
        if not self._visible() or booking_ref not in self.confirmations:
            raise not_found("booking")
        return self.confirmations[booking_ref].model_copy(deep=True)
