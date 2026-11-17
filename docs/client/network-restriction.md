# Network restriction: who can reach the system

Geo Tagging has two web apps:

- the **field app**, used by sales people and service engineers on their phones, in hospitals,
  usually on mobile data;
- the **dashboard**, used by administrators and client viewers, usually from an office.

## Options

| Option | Field app | Dashboard | Pros | Cons |
|---|---|---|---|---|
| **A. Dashboard allowlist (recommended)** | Open on the internet (sign-in required) | Only from your office and VPN address ranges | Strong protection for the screens that can change records; field staff are not affected | Administrators outside the office need the VPN |
| B. No restriction | Open (sign-in required) | Open (sign-in required) | Simplest | Relies on passwords and lockout alone |
| C. Everything behind VPN | VPN only | VPN only | Strongest | Field staff on mobile data would need a VPN on every phone; tags tapped without it would not open |

## Recommendation: option A

The field app cannot sensibly sit behind a VPN: engineers tap tags in hospitals on mobile data. The
dashboard can, and it is where records are changed and data is downloaded.

Option A is **already built and switched off**. To turn it on we need:

1. the address ranges of your offices and VPN exits (for example `203.0.113.0/24`);
2. if a load balancer sits in front of the server, its address range, so the visitor's real address
   is used.

Whatever you choose, these protections stay in place: strong passwords checked against common
passwords, account lockout after 5 failed attempts, sign-in rate limits, encrypted connections
(https only), and a full audit trail.

## Decision

| | |
|---|---|
| Option chosen | ☐ A ☐ B ☐ C |
| Office / VPN address ranges (option A) | |
| Load balancer address range (if any) | |
| Decided by (name, role, date) | |
