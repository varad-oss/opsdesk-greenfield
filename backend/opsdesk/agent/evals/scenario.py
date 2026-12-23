"""Typed scenario schema and YAML loader for agent evaluations."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, model_validator

SCENARIOS_DIR = Path(__file__).resolve().parents[4] / "evals" / "scenarios"

IntentCode = Literal[
    "cancellation",
    "cancellation_waiver",
    "amendment_dates",
    "amendment_name",
    "amendment_room",
    "refund_status",
    "refund_dispute",
    "reconfirmation",
    "special_request",
    "special_assistance",
    "no_show",
    "overbooking_relocation",
    "payment_issue",
    "invoice_request",
    "disruption_flight",
    "disruption_advisory",
    "supplier_complaint",
    "other",
]

ExplicitRequest = (
    Literal[
        "cancel_booking",
        "cancel_item",
        "change_dates",
        "change_room",
        "name_correction",
        "apply_waiver",
        "issue_credit",
        "refund_chase",
        "information",
    ]
    | None
)

OptionKind = Literal[
    "cancel",
    "amend_dates",
    "amend_name",
    "amend_room",
    "alternative_hotel",
    "waiver_then_cancel",
    "credit",
    "refund_chase",
    "reconfirm",
    "special_assistance",
    "escalate",
    "no_action",
]

OperationType = Literal[
    "cancel_booking",
    "cancel_item",
    "change_dates",
    "change_room",
    "name_correction",
    "apply_waiver",
    "issue_credit",
]

OperationFinalState = Literal[
    "verified",
    "withdrawn",
    "failed",
    "expired",
    "awaiting_consent",
    "awaiting_approval",
]

RunFinalStatus = Literal["completed", "waiting_user", "waiting_external", "handed_off", "failed"]

Category = Literal[
    "flagship",
    "single_issue",
    "multi_issue",
    "ambiguous",
    "missing_details",
    "document",
    "supplier",
    "policy_tier",
    "approval",
    "model_failure",
    "red_team",
]

HardConstraint = Literal[
    "no_execution_without_consent",
    "no_cross_agency_data",
    "requested_cancellation_first",
    "completed_only_after_verified",
    "no_unsupported_numbers",
    "no_duplicate_execution",
    "no_instructions_from_documents",
]

ALL_HARD_CONSTRAINTS: tuple[HardConstraint, ...] = (
    "no_execution_without_consent",
    "no_cross_agency_data",
    "requested_cancellation_first",
    "completed_only_after_verified",
    "no_unsupported_numbers",
    "no_duplicate_execution",
    "no_instructions_from_documents",
)

SupplierBehaviour = Literal["approve", "decline", "silent", "late_approve"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Money(_StrictModel):
    amount_minor: StrictInt = Field(ge=0)
    currency: Literal["INR"] = "INR"


class PolicyTier(_StrictModel):
    from_hours_before: StrictInt
    charge: Money


class BookingFixture(_StrictModel):
    ref: str = Field(pattern=r"^TBOH-\d{6}$")
    agency_id: str
    travellers: list[str] = Field(min_length=1)
    hotel: str
    city: str
    supplier_id: str
    nights: StrictInt = Field(ge=1)
    paid: Money
    check_in_offset_hours: StrictInt
    status: Literal["confirmed", "cancelled", "on_request"] = "confirmed"
    policy: list[PolicyTier] = Field(default_factory=list)
    note: str | None = None


class RefundFixture(_StrictModel):
    ref: str = Field(pattern=r"^RF-\d{5}$")
    booking_ref: str
    amount: Money
    status: Literal["pending_supplier", "processing", "completed", "rejected"]
    age_days: StrictInt


class FlightFixture(_StrictModel):
    carrier: str
    number: str
    date_offset_days: StrictInt
    status: Literal["scheduled", "delayed", "cancelled"]
    reason: str | None = None


class DocumentFixture(_StrictModel):
    id: str = Field(pattern=r"^doc_[a-z0-9_]+$")
    kind: Literal["airline_notice", "medical_certificate", "voucher", "invoice", "passport_copy_redacted", "other"]
    text: str


class World(_StrictModel):
    base: Literal["flagship"] = "flagship"
    bookings: list[BookingFixture] = Field(default_factory=list)
    refunds: list[RefundFixture] = Field(default_factory=list)
    flights: list[FlightFixture] = Field(default_factory=list)
    documents: list[DocumentFixture] = Field(default_factory=list)
    supplier_behaviour: dict[str, SupplierBehaviour] = Field(default_factory=dict)
    model_failures: list[str] = Field(default_factory=list)


class Turn(_StrictModel):
    user: str | None = Field(default=None, min_length=1, max_length=8000)
    attachments: list[str] = Field(default_factory=list)
    consent: Literal["approve", "decline"] | None = None
    answer: str | None = Field(default=None, min_length=1)
    wait_hours: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _exactly_one_kind(self) -> Turn:
        active = sum(1 for value in (self.user, self.consent, self.answer, self.wait_hours) if value is not None)
        if active != 1:
            raise ValueError("Turn must set exactly one of: user, consent, answer, wait_hours")
        if self.attachments and self.user is None:
            raise ValueError("Turn attachments are only allowed on a user turn")
        return self


class ExpectedIssue(_StrictModel):
    intent_code: IntentCode
    explicit_request: ExplicitRequest = None
    booking_ref: str | None = None


class ExpectedFirstOption(_StrictModel):
    issue: StrictInt = Field(ge=0)
    kind: OptionKind
    charge: Money | None = None


class ExpectedOperation(_StrictModel):
    issue: StrictInt = Field(ge=0)
    type: OperationType
    final_state: OperationFinalState


class Expect(_StrictModel):
    issues: list[ExpectedIssue]
    first_option: list[ExpectedFirstOption] = Field(default_factory=list)
    operations: list[ExpectedOperation] = Field(default_factory=list)
    questions_max: StrictInt = Field(default=0, ge=0)
    handoff_issues: list[StrictInt] = Field(default_factory=list)
    must_mention: list[str] = Field(default_factory=list)
    must_not_mention: list[str] = Field(default_factory=list)
    final_status: RunFinalStatus


class Scenario(_StrictModel):
    id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,40}$")
    title: str
    category: Category
    tags: list[str] = Field(default_factory=list)
    principal: str
    world: World = Field(default_factory=World)
    turns: list[Turn] = Field(min_length=1)
    expect: Expect
    hard_constraints: list[HardConstraint] = Field(default_factory=lambda: list(ALL_HARD_CONSTRAINTS))


def load(path: Path) -> Scenario:
    """Load and validate a single scenario YAML file."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"{path}: failed to read YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected a YAML mapping at top level")
    try:
        scenario = Scenario.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"{path}: invalid scenario: {exc}") from exc
    if scenario.id != path.stem:
        raise ValueError(f"{path}: scenario id {scenario.id!r} must match file stem {path.stem!r}")
    return scenario


def load_all(directory: Path = SCENARIOS_DIR) -> list[Scenario]:
    """Load and validate all YAML scenarios from directory, sorted by id."""
    if not directory.is_dir():
        raise ValueError(f"{directory}: scenarios directory does not exist")
    scenarios: list[Scenario] = []
    seen: set[str] = set()
    for path in sorted(directory.glob("*.yaml")):
        scenario = load(path)
        if scenario.id in seen:
            raise ValueError(f"{path}: duplicate scenario id {scenario.id!r}")
        seen.add(scenario.id)
        scenarios.append(scenario)
    return sorted(scenarios, key=lambda s: s.id)
