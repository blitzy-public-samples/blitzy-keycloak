# 1. Value Delivered

You can now plan Keycloak’s move to cryptography designed to withstand attacks by quantum computers, using source evidence to decide what to change first and which sign-in and security behaviors to preserve. With an AI coding assistant, building and checking that blueprint would have held one of your engineers for 8.5 working weeks: they would have had to start each piece, steer it and check the result. Your engineers were free for other work while Blitzy built the blueprint.

```mermaid
%%{init: {"theme": "base", "fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "layout": "dagre", "htmlLabels": true, "flowchart": {"theme": "base", "look": "classic", "htmlLabels": true, "padding": 3, "nodeSpacing": 16, "rankSpacing": 22, "diagramPadding": 2, "wrappingWidth": 200}, "themeVariables": {"fontSize": "15px", "primaryColor": "#F4F1FE", "primaryTextColor": "#333333", "primaryBorderColor": "#F4F1FE", "lineColor": "#5B39F3"}, "themeCSS": ".nodeLabel { display: block; box-sizing: border-box; width: 172px; padding: 10px 0 } .nodeLabel b { display: block; font-size: 28px; line-height: 34px; font-weight: 600; color: #5B39F3 }"}}%%
flowchart LR
    tile0["<b>339</b>engineer-hours"] ~~~ tile1["<b>$33,900</b>cost avoided"] ~~~ tile2["<b>36 hours</b>Blitzy run time"]
```

**Who the work holds, and for how long.** One block is one engineer for one calendar week.

```mermaid
%%{init: {"theme": "base", "fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "gantt": {"displayMode": "compact", "useWidth": 600, "barHeight": 16, "barGap": 0, "topPadding": 28, "leftPadding": 184, "rightPadding": 28, "gridLineStartPadding": 4, "fontSize": 15, "sectionFontSize": 15, "topAxis": true}, "themeVariables": {"taskBkgColor": "#2D1C77", "activeTaskBkgColor": "#5B39F3", "taskTextOutsideColor": "#333333", "taskTextDarkColor": "#333333", "sectionBkgColor": "#FFFFFF", "altSectionBkgColor": "#FFFFFF", "sectionBkgColor2": "#FFFFFF", "titleColor": "#333333", "textColor": "#666666"}, "themeCSS": ".task { stroke: #FFFFFF; stroke-width: 2px; rx: 3px } .active0 { stroke-width: 0 } .taskText, .taskTextOutsideRight, .taskTextOutsideLeft, .grid .tick, .grid ~ .grid .domain { display: none } .grid .domain { display: block; stroke: #FFFFFF; stroke-width: 3000px } .grid ~ .grid .tick { display: block } .grid .tick line { stroke: #E4DEFD } .grid .tick text { font-size: 12px; transform: translateY(-5px) } .activeText0 { display: block } .activeText0:not(.taskTextOutsideRight) { fill: #FFFFFF !important } .sectionTitle0 { transform: translateX(-10px) } .task1 { transform: translateY(8px) } .task2 { transform: translateY(16px) } .task3 { transform: translateY(24px) } .sectionTitle1 { transform: translate(-10px, 8px) } .sectionTitle2 { transform: translate(-10px, 16px) } .sectionTitle3 { transform: translate(-10px, 24px) }"}}%%
gantt
    dateFormat YYYY-MM-DD
    axisFormat Week %-W
    tickInterval 2week
    weekday monday
    todayMarker off
    section Blitzy, 1.5 days
    none of your engineers :active, 2001-01-01, 35.9h
    section 5 engineers, 11.9 days
    held :2001-01-01, 168h; held :2001-01-08, 117.5h; held :2001-01-01, 168h; held :2001-01-08, 117.5h; held :2001-01-01, 168h; held :2001-01-08, 117.5h; held :2001-01-01, 168h; held :2001-01-08, 117.5h; held :2001-01-01, 168h; held :2001-01-08, 117.5h
    section 2 engineers, 29.7 days
    held :2001-01-01, 168h; held :2001-01-08, 168h; held :2001-01-15, 168h; held :2001-01-22, 168h; held :2001-01-29, 40.7h; held :2001-01-01, 168h; held :2001-01-08, 168h; held :2001-01-15, 168h; held :2001-01-22, 168h; held :2001-01-29, 40.7h
    section 1 engineer, 59.3 days
    held :2001-01-01, 168h; held :2001-01-08, 168h; held :2001-01-15, 168h; held :2001-01-22, 168h; held :2001-01-29, 168h; held :2001-02-05, 168h; held :2001-02-12, 168h; held :2001-02-19, 168h; held :2001-02-26, 79.1h
```

When other work is waiting, your team can keep control by approving the plan beforehand and reviewing the proposed changes in the pull request afterward, without having to staff the research and planning in between.

# 2. What You Can Do Now

Your security and engineering teams can start from the same evidence and make decisions about replacements, rollout order and what would count as a successful migration.

**Completed hours by capability.**

```mermaid
%%{init: {"theme": "base", "fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "xyChart": {"width": 600, "height": 190, "showDataLabel": true, "showDataLabelOutsideBar": true, "plotReservedSpacePercent": 45, "xAxis": {"labelFontSize": 15, "labelPadding": 8, "showTick": false, "axisLineWidth": 1}, "yAxis": {"showLabel": false, "showTick": false, "showTitle": false, "showAxisLine": false}}, "themeVariables": {"xyChart": {"backgroundColor": "#FFFFFF", "plotColorPalette": "#5B39F3", "xAxisLabelColor": "#333333", "xAxisLineColor": "#C9C2E8", "dataLabelColor": "#333333"}}, "themeCSS": ".left-axis text { font-size-adjust: 0.52 } .bar-plot-0 text { font-size: 15px; font-weight: 600 } .bar-plot-0 rect { rx: 2px }"}}%%
xychart-beta horizontal
    x-axis ["Compare replacement options", "Trace how Keycloak uses cryptography", "Choose a starting point for rollout", "Set conditions for sign-off", "Review and share the blueprint"]
    y-axis 0 --> 132
    bar [110, 101, 87, 35, 6]
```

| Capability | What it gives you | Hours | Value |
|---|---|---:|---:|
| Compare replacement options | Architects can compare proposed replacements and see where configuration choices, connected systems and message sizes affect the design. They can tell what the available evidence supports rather than assume a replacement will work everywhere. | 110 | $11,000 |
| Trace how Keycloak uses cryptography | Security reviewers can trace recorded uses and dependencies back to the source, see how cryptography enforces current rules, and compare those rules with proposed ones. They can prioritize what merits attention without starting with a fresh search. | 101 | $10,100 |
| Choose a starting point for rollout | Delivery leads can scope a first project around a proposed trial of certificates that authenticate Keycloak servers to one another. They can put the wider rollout in dependency order and see what schedule estimates would be based on, without counting a file twice when more than one phase touches it. | 87 | $8,700 |
| Set conditions for sign-off | Product and security owners can agree which sign-in and administration behaviors must stay the same, which changes are intentional, and what test evidence would justify accepting the migration. | 35 | $3,500 |
| Review and share the blueprint | Reviewers can follow the same evidence in the editable plans and their printable copies, so security and engineering can work from the same account. | 6 | $600 |

# 3. What Is On Your Branch

You own a blueprint your maintainers can update as Keycloak changes. The documentation keeps the plan, its supporting evidence and the sources for its figures together, so maintainers can revisit a decision without reconstructing the analysis from scratch.

All 11,520 billed lines are documentation and its supporting material. Billing counts code, comments and removed lines, but not blank lines.

| Category | Files | Code | Comments | Removed | Blank |
|---|---|---|---|---|---|
| Documentation | 32 | 11,520 | 0 | 0 | 636 |

# 4. How It Was Proven

You can trace decisions in the blueprint back to the evidence behind them. The checks confirmed that the inventory matched the version intended for software tools and that a reviewer could follow the worked example from a recorded use of cryptography through the proposed design, requirements and rollout.

**How the work was checked.**

```mermaid
%%{init: {"theme": "base", "fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "layout": "dagre", "htmlLabels": true, "flowchart": {"theme": "base", "look": "classic", "htmlLabels": true, "padding": 3, "nodeSpacing": 16, "rankSpacing": 22, "diagramPadding": 2, "wrappingWidth": 200}, "themeVariables": {"fontSize": "15px", "primaryColor": "#F4F1FE", "primaryTextColor": "#333333", "primaryBorderColor": "#F4F1FE", "lineColor": "#5B39F3"}, "themeCSS": ".nodeLabel { display: block; box-sizing: border-box; width: 120px; padding: 10px 0 } .nodeLabel b { display: block; font-size: 28px; line-height: 34px; font-weight: 600; color: #5B39F3 }"}}%%
flowchart LR
    tile0["<b>71</b>reviews"] --> tile1["<b>13</b>test runs"] --> tile2["<b>730</b>issues found"] --> tile3["<b>33</b>tests passing"]
```

The 71 reviews checked the delivered material against the plan and Keycloak’s rules. The 13 test runs exercised the blueprint as readers and software tools use it. The 730 issues found were fixed before delivery except as noted in the Project Guide. The Guide records **33 of 33 documentation checks** passing.

Testing, review and corrections are included in the completed hours, so that verification is part of the engineering effort you avoided.

# 5. How We Calculated This

- **Engineering effort.** The Project Guide credits 339 engineer-hours for the completed blueprint. That is the effort an engineer working with an AI coding assistant would need, including testing, review and corrections.
- **Engineering cost avoided.** At $100 an hour, 339 engineer-hours are worth $33,900 before the price of Blitzy. Use your own hourly cost to recalculate the estimate for your team.
- **Working time.** One engineer works 8 hours a day, 40 hours a week and 2,080 hours a year. That puts the work at 8.5 working weeks. Working time excludes weekends; calendar days include them.
- **Team comparison.** The comparison divides the same work evenly among engineers, each working 8 hours a day on 5 of every 7 calendar days. That favors multi-engineer teams because it omits the time engineers spend handing off work to one another. Blitzy does not tie up an engineer while it works; the comparison excludes your team’s time approving the plan and reviewing the pull request.
- **Blitzy run time.** The 36 hours count clock time spent working, not waiting. Blitzy works around the clock, so 24 active hours count as one calendar day.
- **Billed lines.** The line count covers work billed at commit `5aa709d02434770f3acfbf4cc863d52814884566`. The bill also charges the current Project Guide and Value Report once each; their lines are not included here.
