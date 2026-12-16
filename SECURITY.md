# Security policy

Report Log handles bug reports and private attachments, so security issues are taken seriously.

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

Report vulnerabilities privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability** ([direct link](https://github.com/haneefojay/Report-Log-app/security/advisories/new)).

Include, where you can:

- what the issue is and where it lives (route, file, SQL function);
- steps to reproduce or a proof of concept;
- the impact you expect (data exposure, privilege escalation, cross-organization access, …).

You should get an acknowledgement within a few days. Once a fix is ready, it will be released and, with your permission, you'll be credited in the advisory.

## Scope

In scope:

- this repository's application code and SQL migrations;
- the public demo at https://report-log-app.fastapicloud.dev (test only with accounts and organizations you create, and never access other people's data).

Out of scope: denial-of-service and volumetric testing, social engineering, and issues in third-party services (Supabase, FastAPI Cloud, email providers) that should be reported to those vendors.

## Supported versions

Only the latest release on the `master` branch receives security fixes.
