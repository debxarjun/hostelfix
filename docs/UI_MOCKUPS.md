# HostelFix UI storyboard mockups

These lightweight wireframes document the screens used in the live application. They complement the responsive pages under `templates/` and can be used while explaining the workflows in a lab viva.

## Student overview

```text
┌───────────────────────┬─────────────────────────────────────────────────────┐
│ H hostel fix          │ Workspace / Student overview        🔔  Aarav  ↪    │
│                       ├─────────────────────────────────────────────────────┤
│  WORKSPACE            │ YOUR HOSTEL                                      │
│  ▣ Overview           │ Student overview                  [＋ New complaint]│
│  ＋ New complaint      │                                                     │
│  ♧ Notifications      │ ┌ Total requests ┐ ┌ In progress ┐ ┌ Resolved ┐    │
│  ◉ My profile         │ │        5       │ │      2      │ │    2     │    │
│                       │ └────────────────┘ └─────────────┘ └──────────┘    │
│                       │                                                     │
│  Need a hand?         │ Your recent requests                               │
│  Contact your warden  │ #0042 Sink pipe leak    High     In Progress   →   │
│                       │ #0041 Wi-Fi in room     Medium   Assigned      →   │
│                       │ #0039 Loose desk drawer Low      Resolved      →   │
└───────────────────────┴─────────────────────────────────────────────────────┘
```

## New complaint

```text
┌───────────────────────┬─────────────────────────────────────────────────────┐
│ HOSTELFIX             │ Report an issue                                    │
│                       │                                                     │
│  What needs attention?│ Issue category  [ Plumbing                     ▾ ] │
│  Category             │ Short title     [ Water leaking under sink       ] │
│  Title                │ Describe problem [                              ] │
│  Description          │                                                     │
│  Where is the issue?  │ Hostel block   [ B Block ] Location [ Common area ]│
│  Block and location   │ Common area    [ Laundry area ] Severity [Severe ▾]│
│                       │ ✦ Priority is assigned automatically               │
│  Add a photo          │                                                     │
│  Optional attachment  │ [↑ Choose an image · PNG/JPG/WEBP · Up to 5 MB]   │
│                       │                                                     │
│                       │                   [Cancel] [Submit complaint →]    │
└───────────────────────┴─────────────────────────────────────────────────────┘
```

## Warden overview

```text
┌───────────────────────┬─────────────────────────────────────────────────────┐
│ HOSTELFIX             │ Warden overview                    🔔  Warden  ↪   │
│  Overview             │ OPEN 12   OVERDUE 2   RESOLVED 8   STUDENTS 142    │
│  Notifications        │                                                     │
│  People                │ ┌ Problem categories ──────┐ ┌ Live snapshot ┐    │
│  Escalation rules      │ │ Electricity  ███████  4  │ │ 2 possible    │    │
│  Export report         │ │ Plumbing     █████    3  │ │ duplicates    │    │
│                       │ └───────────────────────────┘ └───────────────┘    │
│                       │ All complaints                                    │
│                       │ [Search____________] [Status ▾] [Category ▾]      │
│                       │ [Priority ▾] [From date] [To date] [Filter]       │
│                       │ #0042 Sparking light Aarav High Submitted Overdue │
│                       │ #0041 Laundry leak Mira  High In Progress Neha   │
└───────────────────────┴─────────────────────────────────────────────────────┘
```

## Technician work queue and resolution

```text
┌───────────────────────┬─────────────────────────────────────────────────────┐
│ HOSTELFIX             │ My work                           🔔  Rohan  ↪    │
│  Overview             │ ACTIVE ASSIGNMENTS 2   COMPLETED JOBS 9            │
│  Notifications        │                                                     │
│  My profile           │ My active work                                    │
│                       │ #0041 Laundry-area leak  B Block · Laundry   High │
│                       │ Status: Assigned                [Accept and start]│
│                       │                                                     │
│                       │ Complaint detail                                  │
│                       │ Current status: In Progress                       │
│                       │ Resolution notes [ Replaced the pipe connector ]  │
│                       │                                [Mark resolved ✓]  │
└───────────────────────┴─────────────────────────────────────────────────────┘
```

## Complaint lifecycle storyboard

1. Student signs in and selects **New complaint**.
2. Student chooses a category, severity, and room/common-area location, then submits.
3. HostelFix creates a numbered ticket, computes priority, checks for similar active tickets, and notifies the warden.
4. Warden reviews the detail page and assigns or reassigns a technician; an exact-location duplicate warning links related tickets for human review.
5. Technician accepts work, updates progress, and submits resolution notes.
6. Student sees the final history entry and submits a service rating.

On a narrow screen the sidebar becomes a toggle, form columns stack, cards become single-column, and tables scroll horizontally. The visual style is implemented in `static/styles.css`.
