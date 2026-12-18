# iam: 422 responses are documented as Problem

**Type:** breaking in the document only (CCR #65, accepted by the integration owner) · **Owner:** M2 · **Contract sections:** 6.1, 9.1

`POST /auth/login`, `GET /agencies`, `GET /users` and `PUT /presence/me` listed FastAPI's `HTTPValidationError` for
422. They have always returned `Problem`, and the document now says so. No consumer needs to change.
