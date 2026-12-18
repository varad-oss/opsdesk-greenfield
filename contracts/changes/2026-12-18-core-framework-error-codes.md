# core: two framework error codes

**Type:** additive · **Owner:** M2 · **Contract section:** 6.2

| Code | Status | When |
|---|---|---|
| `method_not_allowed` | 405 | The path exists but not for this HTTP method |
| `internal_error` | 500 | An unhandled exception; details go to the log only |

Section 6.1 requires every error to be problem+json with a `code`, and the registry had none for these two.
Modules should not raise them. Consumers can treat `internal_error` like any other failed request.
