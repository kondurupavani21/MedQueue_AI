# Stage 12 — Security, Privacy and Role Access Review

## Changes made
- Production startup validates that DEBUG is disabled, SECRET_KEY is replaced with a strong value, and CORS does not use wildcard origins. OpenAI provider configuration also requires an API key.
- Development/test-only account seeding is disabled outside development/dev/test environments.
- Public signup endpoint is blocked in production; staff provisioning should be administrator-controlled.
- Added `.env.example` as a setup guide; it contains placeholders only.

## Static review observations (not resolved or certified)
- The frontend currently reads Bearer tokens from browser `localStorage`; this can expose tokens to script injection. Consider server-managed Secure, HttpOnly, SameSite cookies and a CSRF strategy after architecture review.
- Public waiting-room announcement screen appears to use patient names in speech/text in some paths. Prefer token-only announcements and minimize display history.
- `require_role` grants Admin as a universal bypass. Validate whether this is appropriate for each clinical action; least privilege should be enforced.
- JWT logout currently acknowledges client token removal; server-side revocation is not evidenced. Short token lifetimes and revocation strategy are needed.
- Upload/document endpoints require a separate review of access controls, retention, encryption, malware scanning and file access boundaries.
- Audit logging and patient-data access events require coverage review, retention policy and tamper-resistant storage.

## Deployment requirements
- HTTPS/TLS, firewall and network isolation, managed database access, encryption at rest/backups, secrets management, monitoring and incident response.
- Configure production CORS to exact trusted origins only.
- No shared/default staff credentials; provision accounts securely and require password changes/MFA where possible.
- Validate role access and data isolation with automated tests.
- Conduct privacy impact review and clinical/hospital authorization before real patient use.

## Validation
- Python syntax compilation is the only executable check completed in this stage.
- Full backend tests and frontend build were not run; dependency/setup blockers remain as noted in Stage 11.
- This is a software hardening pass, not a penetration test, security certification or clinical deployment approval.
