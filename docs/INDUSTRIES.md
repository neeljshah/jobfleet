# Tuning it for your field

Nothing in jobfleet is specific to software. Discovery builds its searches from
your own `titles:`, `keywords:`, `industry:`, and `boards:` — a nurse's profile
produces nursing searches on nursing boards.

The one thing the system cannot work out on its own is **where your field
actually posts**. Every industry has its own channels, and no generic list would
cover them. That is what `boards:` is for, and filling it in is the single
highest-leverage change you can make.

## The four fields that matter

```yaml
industry: nursing              # gives every search the right context
titles:                        # where you are GOING, not where you have been
  - ICU nurse
  - critical care nurse
keywords: [ACLS, sepsis protocol, charge nurse, level I trauma]
boards:                        # where your field actually posts
  - Nurse.com
  - Health eCareers
  - state hospital association job board
```

`titles:` deserves a second look. Most people fill it in with their current job
title, which is exactly the roles they are trying to leave. Put the next step
there.

## Starting points by field

These are starting points, not gospel. Ask people in your field what they
actually watch, and put that in `boards:` instead.

### Healthcare and nursing
```yaml
industry: nursing
boards: [Nurse.com, Health eCareers, HealthJobsNationwide, state hospital association]
keywords: [BLS, ACLS, PALS, charge nurse, EPIC, Meditech, magnet hospital]
answers:
  license number: "RN123456"
  license state: "Texas"
  compact license: "Yes"
  BLS certification: "Current, expires 03/2027"
```
Licences and certifications are asked on nearly every form. Put them in
`answers:` and most applications go through untouched.

### Teaching and education
```yaml
industry: K-12 education
boards: [SchoolSpring, EdJoin, Teachers-Teachers, district careers pages]
keywords: [state certification, IEP, differentiated instruction, Title I]
answers:
  teaching certificate: "Texas Standard Certificate, EC-6, expires 2028"
  background check: "Cleared, current"
```

### Design, creative, and marketing
```yaml
industry: product design
boards: [Dribbble jobs, Behance, AIGA, Working Not Working, Mediabistro]
sources:                        # portfolio matters more than resume here
  - https://yourname.dribbble.com
  - https://yourportfolio.com
keywords: [design systems, Figma, user research, brand identity]
```
Run `jobfleet enrich`. In creative fields the portfolio is the evidence, and
folding real project names into emails is most of what makes them land.

### Finance and accounting
```yaml
industry: corporate finance
boards: [eFinancialCareers, AICPA career center, state CPA society]
keywords: [FP&A, month-end close, GAAP, SOX, NetSuite, variance analysis]
answers:
  CPA: "Licensed, Texas, 2021"
  series 7: "No"
```

### Skilled trades and field work
```yaml
industry: commercial electrical
boards: [local IBEW hall, ServiceTitan jobs, contractor association boards]
keywords: [journeyman license, conduit bending, three-phase, OSHA 30]
remote_ok: false                # matters more here than anywhere
locations: [Austin TX, Round Rock TX, San Marcos TX]
answers:
  license: "Journeyman Electrician, TX #12345"
  own tools: "Yes"
  valid driver license: "Yes"
```
Turn `remote_ok` off and list real commutable towns. A remote-friendly default
wastes searches on jobs that cannot exist.

### Nonprofit and public sector
```yaml
industry: nonprofit program management
boards: [Idealist, Work for Good, USAJOBS, state government careers portal]
keywords: [grant reporting, program evaluation, stakeholder engagement, 501c3]
```
Government applications are long and highly structured. `auto_submit: false` is
often the better setting — fill everything, review, then submit yourself.

### Legal
```yaml
industry: legal
boards: [state bar career center, Lawjobs, LawCrossing, firm careers pages]
keywords: [bar admitted, contract review, e-discovery, deposition]
answers:
  bar admission: "Texas, 2020"
  bar number: "24012345"
```

### Science and research
```yaml
industry: molecular biology
boards: [Nature Careers, Science Careers, HigherEdJobs, university HR portals]
sources:                        # publications are the evidence
  - https://scholar.google.com/citations?user=YOURID
  - https://orcid.org/0000-0000-0000-0000
keywords: [CRISPR, flow cytometry, R, first-author publication]
```
Academic applications often want a cover letter, statement, and references.
`auto_submit: false` and treat this as a very good drafting assistant.

## When the generic path is not enough

Almost always it is. Before writing code, try in this order:

1. **Better `boards:`.** Most "it cannot find jobs in my field" problems are
   this and only this.
2. **Sharper `titles:`.** Three specific titles beat eight vague ones.
3. **A tighter `story:`.** Vague background produces vague scoring, because the
   scorer has nothing concrete to compare a posting against.
4. **More in `answers:`.** Every field-specific credential you add is an
   application that no longer stops halfway.

If you have done all four and it still misses, that is worth reporting — and
worth fixing generically rather than special-casing one industry.

## A note on regulated fields

Some professions have rules about how applications and credentials may be
submitted, and some employers ask you to confirm the application is your own
work. Applying with a tailored resume you reviewed is ordinary. Auto-submitting
an attestation you have not read is not. In licensed fields, `auto_submit: false`
is the sane default.
