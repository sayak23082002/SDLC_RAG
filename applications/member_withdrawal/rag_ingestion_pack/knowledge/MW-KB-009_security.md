# Identity, tenancy, role and four-eyes security

**Document ID:** MW-KB-009
**Reference status:** Synthetic reference baseline
**Application ID:** MWCMS_REF
**Knowledge category:** security

## Purpose and scope
Authenticate through server-side session; secure HttpOnly and SameSite cookies, CSRF tokens for mutations, TLS, allowlisted uploads and malicious content scan hook. Tenant/member/approver claims derive from trusted session not request parameters. Members cannot view foreign cases or approve own requests. Approvers view assigned cases read-only for nomination/reason/category. Administrator gets no implied nomination edit rights. Audit successes separately from denied requests; sensitive data masking and retention require governance sign-off.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
