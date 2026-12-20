# Policy lookup for staff and agency-scoped search

M3-09, issue #36. The knowledge module now serves both reads in contract §9.4. The new migration restricts changes to global rules to the owner. Apply all migrations and rerun the flagship seed before using this feature. Use the same embedding setting when indexing and querying. Reseed if the embedding model changes.

## Walkthrough

1. Open a staff ticket with a booking, or expand a booking in **Disruptions**. Select **Look up policy** and search for **airspace closure waiver**. The first result is `waiver.force_majeure.airspace` v1, effective 1 January 2025. It explains the evidence needed for a supplier decision.
2. Search for **refund** on 31 December 2024, then 1 January 2025. The archived guidance ends on the day the newer version takes effect. The date is optional and defaults to today in UTC.
3. An authenticated request to `GET /api/v1/knowledge/search?q=monsoon&kind=faq` returns the MNS handover for Priya and staff. It returns an empty list for Arjun and suppliers.
4. Read `GET /api/v1/knowledge/policies/refund.sla.days` for the current seven-day rule. The eight scenario rules and the Markdown sections use the same version and effective date. A disabled or missing same-rate rule prevents the booking offer, quote and execution-time price check.

## Integration

- The flagship catalog in `backend/opsdesk/seed/kb` is synthetic. Level-two headings define individual sections. A rule heading must name a unique, active global policy. Effective windows include the start and exclude the end.
- Search computes 384-dimensional cosine distance in PostgreSQL after scope, kind and date filters. This small catalog uses exact distances plus keyword coverage of headings and body text. Exact policy codes get the highest score. A result cites its section, version and effective date. The hash embedder supports offline tests.
- The two guarded handlers in `knowledge.tools.KNOWLEDGE_TOOLS` return `SearchOutput` and `PolicyRule`. The M1 investigator and reasoning code still checks private `KbSearchOutput` and `PolicyRuleSnapshot` classes. Activate the handlers in the registry together with that consumer change. The HTTP lookup and the pricing checks already use the shared implementation.
- The M1 bulk disruption plan now loads only when an authorized staff member expands the control. Opening a booking or looking up policy does not initiate a plan.
