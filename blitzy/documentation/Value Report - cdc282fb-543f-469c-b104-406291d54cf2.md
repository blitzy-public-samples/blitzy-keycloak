# 1. Value Delivered

You can now decide what to change first in Keycloak’s proposed move to post-quantum cryptography, which is designed to resist attacks by quantum computers. The blueprint connects what Keycloak’s source shows today to proposed replacements, a rollout sequence and the evidence you would require before signing off. Building that blueprint would have occupied one of your engineers for 17.2 working weeks. Your engineers were free for other work while Blitzy built it.

```mermaid
%%{init: {"theme": "base", "fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "layout": "dagre", "htmlLabels": true, "flowchart": {"theme": "base", "look": "classic", "htmlLabels": true, "padding": 3, "nodeSpacing": 16, "rankSpacing": 22, "diagramPadding": 2, "wrappingWidth": 200}, "themeVariables": {"fontSize": "15px", "primaryColor": "#F4F1FE", "primaryTextColor": "#333333", "primaryBorderColor": "#F4F1FE", "lineColor": "#5B39F3"}, "themeCSS": ".nodeLabel { display: block; box-sizing: border-box; width: 172px; padding: 10px 0 } .nodeLabel b { display: block; font-size: 28px; line-height: 34px; font-weight: 600; color: #5B39F3 }"}}%%
flowchart LR
    tile0["<b>687</b>engineer-hours"] ~~~ tile1["<b>$68,700</b>cost avoided"] ~~~ tile2["<b>57 hours</b>Blitzy run time"]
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
    section Blitzy, 2.4 days
    none of your engineers :active, 2001-01-01, 57.5h
    section 10 engineers, 12.0 days
    held :2001-01-01, 168h; held :2001-01-08, 119.9h; held :2001-01-01, 168h; held :2001-01-08, 119.9h; held :2001-01-01, 168h; held :2001-01-08, 119.9h; held :2001-01-01, 168h; held :2001-01-08, 119.9h; held :2001-01-01, 168h; held :2001-01-08, 119.9h; held :2001-01-01, 168h; held :2001-01-08, 119.9h; held :2001-01-01, 168h; held :2001-01-08, 119.9h; held :2001-01-01, 168h; held :2001-01-08, 119.9h; held :2001-01-01, 168h; held :2001-01-08, 119.9h; held :2001-01-01, 168h; held :2001-01-08, 119.9h
    section 5 engineers, 24.0 days
    held :2001-01-01, 168h; held :2001-01-08, 168h; held :2001-01-15, 168h; held :2001-01-22, 71.9h; held :2001-01-01, 168h; held :2001-01-08, 168h; held :2001-01-15, 168h; held :2001-01-22, 71.9h; held :2001-01-01, 168h; held :2001-01-08, 168h; held :2001-01-15, 168h; held :2001-01-22, 71.9h; held :2001-01-01, 168h; held :2001-01-08, 168h; held :2001-01-15, 168h; held :2001-01-22, 71.9h; held :2001-01-01, 168h; held :2001-01-08, 168h; held :2001-01-15, 168h; held :2001-01-22, 71.9h
    section 2 engineers, 60.1 days
    held :2001-01-01, 168h; held :2001-01-08, 168h; held :2001-01-15, 168h; held :2001-01-22, 168h; held :2001-01-29, 168h; held :2001-02-05, 168h; held :2001-02-12, 168h; held :2001-02-19, 168h; held :2001-02-26, 98.3h; held :2001-01-01, 168h; held :2001-01-08, 168h; held :2001-01-15, 168h; held :2001-01-22, 168h; held :2001-01-29, 168h; held :2001-02-05, 168h; held :2001-02-12, 168h; held :2001-02-19, 168h; held :2001-02-26, 98.3h
```

With an AI coding assistant, your engineer would have to start each piece of work, steer it and check the result. With Blitzy, your team approves the plan up front and reviews the proposed changes in the pull request afterward. Your other priorities don’t have to wait for an engineer to finish building the blueprint.

# 2. What You Can Do Now

Your security and engineering leads can work from the same evidence instead of retracing the source, configuration and dependencies separately to decide what the migration should change and what it should preserve.

**Completed hours by capability.**

```mermaid
%%{init: {"theme": "base", "fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "xyChart": {"width": 600, "height": 190, "showDataLabel": true, "showDataLabelOutsideBar": true, "plotReservedSpacePercent": 45, "xAxis": {"labelFontSize": 15, "labelPadding": 8, "showTick": false, "axisLineWidth": 1}, "yAxis": {"showLabel": false, "showTick": false, "showTitle": false, "showAxisLine": false}}, "themeVariables": {"xyChart": {"backgroundColor": "#FFFFFF", "plotColorPalette": "#5B39F3", "xAxisLabelColor": "#333333", "xAxisLineColor": "#C9C2E8", "dataLabelColor": "#333333"}}, "themeCSS": ".left-axis text { font-size-adjust: 0.52 } .bar-plot-0 text { font-size: 15px; font-weight: 600 } .bar-plot-0 rect { rx: 2px }"}}%%
xychart-beta horizontal
    x-axis ["Plan staffing and rollout", "Check the blueprint before sharing", "Set design and acceptance criteria", "Trace today's cryptography", "Rebuild and share the blueprint"]
    y-axis 0 --> 197
    bar [164, 162, 149, 114, 98]
```

| Capability | What it gives you | Hours | Value |
|---|---|---:|---:|
| Plan staffing and rollout | Delivery leads can sequence the migration around a proposed pilot for the certificates Keycloak servers use to verify each other’s identity, with dependencies, open questions and exceptions visible from the start. They can adjust assumptions and compare planning ranges and expected values for effort, milestone timing and staffing under traditional delivery and delivery with Blitzy, with each affected file counted once. | 164 | $16,400 |
| Check the blueprint before sharing | Maintainers can check that the inventory totals, design references and published plan still agree after an edit, without reconciling them by hand. | 162 | $16,200 |
| Set design and acceptance criteria | Security and engineering leads can review where cryptographic choices would become configurable and see where partner support and message-size limits shape the proposed design. They can use proposed tests and sign-off criteria to agree which behaviors, such as sign-in, must stay the same and what evidence will show that they do. | 149 | $14,900 |
| Trace today's cryptography | Security reviewers can start from a shared inventory and trace recorded cryptographic uses and library dependencies to the source revision the blueprint analyzes. They can review the rules and security findings alongside the protections the migration proposes. | 114 | $11,400 |
| Rebuild and share the blueprint | Maintainers can regenerate a linked publication from editable sources using the same tool versions. Readers can follow a recommendation to its supporting evidence without matching up separate documents by hand. | 98 | $9,800 |

# 3. What Is On Your Branch

Your maintainers can update and rebuild the Keycloak blueprint without assembling the publication by hand. The production code is the tooling that regenerates its estimates, figures and published documents. The tests help maintainers check that an update carries through the package consistently. The documentation gives reviewers a readable plan with its supporting evidence.

**Billed lines by category.**

```mermaid
%%{init: {"theme": "base", "fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "sankey": {"width": 380, "height": 114, "nodeWidth": 8, "nodePadding": 22, "showValues": false, "labelStyle": "outlined", "nodeAlignment": "justify", "linkColor": "#5B39F3"}, "themeVariables": {"mainBkg": "#FFFFFF"}, "themeCSS": ".node:first-child rect { paint-order: stroke; stroke: #FFFFFF; stroke-width: 3000px } .node rect { fill: #5B39F3 } .link { mix-blend-mode: normal !important } .link path { stroke-opacity: 0.35 } .node-labels text { font-size: 15px } .node-labels .sankey-label-bg { font-size: 17px; opacity: 0 }"}}%%
sankey-beta
"26,146 billed lines","Production code, 2,972",2972
"26,146 billed lines","Tests, 11,713",11713
"26,146 billed lines","Documentation, 11,461",11461
```

The delivery totals 26,146 billed lines. Billing counts code, comments and removed lines, but not blank lines.

| Category | Files | Code | Comments | Removed | Blank |
|---|---|---|---|---|---|
| Production code | 17 | 2,853 | 119 | 0 | 377 |
| Tests | 34 | 11,480 | 233 | 0 | 1,244 |
| Documentation | 32 | 11,461 | 0 | 0 | 681 |

# 4. How It Was Proven

You received a blueprint whose figures and published documents can be rebuilt with the same results. The completed hours include the testing, review and corrections your engineers would otherwise have done.

**How the work was checked.**

```mermaid
%%{init: {"theme": "base", "fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "layout": "dagre", "htmlLabels": true, "flowchart": {"theme": "base", "look": "classic", "htmlLabels": true, "padding": 3, "nodeSpacing": 16, "rankSpacing": 22, "diagramPadding": 2, "wrappingWidth": 200}, "themeVariables": {"fontSize": "15px", "primaryColor": "#F4F1FE", "primaryTextColor": "#333333", "primaryBorderColor": "#F4F1FE", "lineColor": "#5B39F3"}, "themeCSS": ".nodeLabel { display: block; box-sizing: border-box; width: 120px; padding: 10px 0 } .nodeLabel b { display: block; font-size: 28px; line-height: 34px; font-weight: 600; color: #5B39F3 }"}}%%
flowchart LR
    tile0["<b>83</b>reviews"] --> tile1["<b>23</b>test runs"] --> tile2["<b>869</b>issues found"] --> tile3["<b>126</b>tests passing"]
```

The 83 reviews checked the delivered work against the plan and Keycloak’s rules. The 23 test runs exercised the blueprint the way maintainers and their tools use it. The 869 issues found were fixed before delivery except where the Project Guide records them as remaining or as a departure from the plan.

The blueprint passed 126 of 126 unit tests and 16 of 16 package checks. The checks confirmed that inventory totals match across the package, that links between the design and the proposed tests resolve, and that the figures and PDFs rebuild identically. These results establish that the blueprint holds together, not that the proposed migration works in a deployment.

# 5. How We Calculated This

- **Engineering effort.** The Project Guide credits 687 completed engineer-hours. That is the time an engineer working with an AI coding assistant would need to deliver the same blueprint work, including testing, review and corrections.
- **Cost avoided.** At $100 an hour, 687 engineer-hours represent $68,700 in engineering cost avoided before the price of Blitzy. Use your own hourly rate to recalculate it.
- **Working time.** One engineer works 8 hours a day, 40 hours a week and 2,080 hours a year. Working time excludes weekends; calendar time includes them.
- **Team comparison.** Each team divides the same work evenly, with each engineer working 8 hours a day on 5 of every 7 calendar days. This favors teams of two or more because it does not count the time engineers spend handing work to one another.
- **Your engineers’ time.** The build does not tie up an engineer from your team while Blitzy is working. The figures do not count the time your team spends approving the plan beforehand or reviewing the pull request afterward.
- **Blitzy run time.** The 57 hours count clock hours spent working, not hours spent waiting. Blitzy works around the clock, so 24 active hours make one calendar day.
- **Billed lines.** The line figures cover the delivery at commit `ef0b8c70839848a261cb1ff62eede3560ec128bb`. The bill also counts the current Project Guide and the current Value Report once each; neither is included in the line figures here.
