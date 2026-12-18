# Module: services

> Status: **Waiting for service information from the owner** · Owners: TBD · Panels: admin + vendor
> · Depends on: none (so far)

Planned after Authentication (D-55). Purpose (from `01-overview/vision.md`): test new services
end to end across admin and vendor panels before they go live, in several browsers, with DB checks.

Sections below will be filled once the owner explains how services work.

## 1. What this module covers
TBD

## 2. Business rules
| # | Rule | Oracle method | Source / confirmed by |
|---|---|---|---|
| | TBD | | |

## 3. Pages
| Panel | Page | Route | Page object | Notes |
|---|---|---|---|---|
| admin | TBD | | | |
| vendor | TBD | | | |

## 4. Flows
| Actor | Flow | Steps | Produces |
|---|---|---|---|
| | TBD | | |

## 5. Database tables (read-only)
| Table | Model | Key columns | Status values (enum) |
|---|---|---|---|
| | TBD | | |

## 6. Test coverage
TBD

## 7. Bugs
No list here (D-58): a bug fails its test and is kept in the bug register
(`artifacts/bugs/BUGS.md`; `python -m sgauto bugs --module services`).

## 8. Test data and accounts
TBD

## 9. Questions for the owner
1. What is a "service" here, and what are the services called?
2. Admin panel: which pages and steps create, configure, turn on (go live) or turn off a service?
3. Vendor panel: where does the vendor see the service and what do they do with it?
4. Expected result after each step, in the UI and in the DB?
5. Which DB tables hold service data?
6. Does a second admin (approver) need to approve before go-live?
7. Rules: who sees which service, pricing, limits, dates?
8. Does anything send emails or notifications?
