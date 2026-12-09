---
name: Travel planner
description: A multi-agent trip planner whose specialists report in on a split-flap departure board.
colors:
  board: "#111214"
  board-row: "#18191c"
  board-live: "#1f2125"
  flap-cell: "#24262a"
  board-rule: "#2a2c31"
  board-dim: "#8d8f94"
  amber: "#f2c230"
  running-white: "#f4f4f0"
  done-green: "#3cc37a"
  error-red: "#f0644a"
  hall: "#e5e4e1"
  paper: "#ffffff"
  ink: "#111214"
  ink-2: "#3b3c40"
  ink-3: "#626368"
  rule: "#cbc9c4"
typography:
  display:
    fontFamily: "Barlow, system-ui, sans-serif"
    fontSize: "40px"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "Barlow, system-ui, sans-serif"
    fontSize: "30px"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.01em"
  title:
    fontFamily: "Barlow, system-ui, sans-serif"
    fontSize: "24px"
    fontWeight: 700
    lineHeight: 1.2
  board-title:
    fontFamily: "Barlow, system-ui, sans-serif"
    fontSize: "22px"
    fontWeight: 700
    letterSpacing: "0.06em"
  body:
    fontFamily: "Barlow, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.55
    fontFeature: "tnum"
  label:
    fontFamily: "Barlow, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 600
    letterSpacing: "0.14em"
  flap:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "18px"
    fontWeight: 700
    lineHeight: 1
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "13px"
    fontWeight: 400
rounded:
  cell: "2px"
  tag: "3px"
  sm: "4px"
  md: "6px"
spacing:
  cell-gap: "3px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  thread: "28px"
  page: "48px"
components:
  button-primary:
    backgroundColor: "{colors.board}"
    textColor: "{colors.amber}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: "10px 22px"
  button-primary-hover:
    backgroundColor: "#26282c"
  button-primary-disabled:
    backgroundColor: "#4a4b4f"
    textColor: "#c9cacd"
  button-new-trip:
    backgroundColor: "{colors.board}"
    textColor: "{colors.amber}"
    rounded: "{rounded.sm}"
    padding: "10px 14px"
  composer:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "8px 8px 8px 16px"
  flap-cell:
    backgroundColor: "{colors.flap-cell}"
    textColor: "{colors.amber}"
    typography: "{typography.flap}"
    rounded: "{rounded.cell}"
    width: "22px"
    height: "30px"
  board-row:
    backgroundColor: "{colors.board-row}"
    textColor: "{colors.running-white}"
    rounded: "{rounded.sm}"
    padding: "4px 12px"
  board-row-running:
    backgroundColor: "{colors.board-live}"
  message-user:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "12px 16px"
  example-card:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "12px 14px"
  specialist-tag:
    backgroundColor: "{colors.board}"
    textColor: "{colors.running-white}"
    rounded: "{rounded.tag}"
    padding: "4px 9px"
  interest-chip:
    backgroundColor: "#f0efec"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "1px 8px"
---

# Design System: Travel planner

## Overview

**Creative North Star: "The Departure Board"**

The interface is a station hall. Across the top hangs a black split-flap board; below it sits a warm concrete-grey floor where the conversation happens. The specialist agents (weather, transport, travel advisor, bookings) are departures: each has a row on the board, and its status flips from standby to running to done, with its real elapsed time, while the supervisor plans. The board is the one loud object. Everything on the hall floor is quiet, paper-white and ink, so the plan reads as a printed itinerary handed over at the desk.

Density is high on the board and calm below it. The board packs four rows of fixed-width flap cells, table columns and small tracked labels into one band; the hall gives long-form plans a 72ch measure and generous 28px gaps between turns. The system rejects the category default of grey chat bubbles over a collapsed "thinking" accordion: agent activity is a visible, physical display, never a hidden disclosure.

**Key Characteristics:**
- One black board band, full width, always at the top; the hall below is light.
- Amber is the board's ink; white, green and red-orange are status tones on the board only.
- Barlow for every word of UI and plan; JetBrains Mono only inside flap cells, times and IDs.
- Square flap cells (2px), small radii elsewhere (3 to 6px), and a hard 2px ink border on the composer.
- Motion is mechanical: flaps flip in 90ms steps, the running status blinks like a boarding gate.

## Colors

Two material zones: a black board lit in amber and status tones, over a warm concrete hall printed in ink.

### Primary
- **Flap Amber** (amber): the board's default figure colour. Specialist names, times, call counts, the clock and turn number, the Plan and New trip button labels, and the underline on plan links. On the hall it appears only as link underline, text selection and the composer's focus glow.

### Secondary (status tones, board only)
- **Running White** (running-white): a specialist that is working right now, and the planner's PLANNING state. Also the board's base text colour for titles and tasks.
- **Platform Green** (done-green): DONE and READY.
- **Signal Red-Orange** (error-red): ERROR. Brightened from the planned #e0533a so it holds contrast on the black board and inside dark flap cells.
- **Board Dim** (board-dim): STANDBY and NOT USED statuses, empty time cells, and the tracked column and meta labels.

### Neutral
- **Board Black** (board): the board band, primary buttons and specialist tags. The darkest surface.
- **Board Row** (board-row) and **Board Row Live** (board-live): the resting and running fills of a specialist row; the running row lifts one step lighter.
- **Flap Cell** (flap-cell): the face of every split-flap cell, and the New trip button when it sits on the board.
- **Board Rule** (board-rule): dividers inside the board.
- **Concrete Hall** (hall): the page ground below the board. Warm grey, deliberately not white, so paper surfaces read as objects on it. Shipped one step darker than the planned #ecebe6.
- **Ticket Paper** (paper): user messages, example prompts, the composer and plan tables.
- **Ink** (ink), **Ink 2** (ink-2), **Ink 3** (ink-3): headings and strong text; plan body copy; secondary notes, list markers and hall section labels.
- **Hall Rule** (rule): 1px borders on paper surfaces, the side column divider and plan rules.

### Named Rules
**The Status Tone Rule.** White, green, red-orange and dim each mean exactly one status (running, done, error, idle). Never use them decoratively, and never put a status tone on the hall.

**The One Board Rule.** Black is a board material. On the hall it appears only on small objects that belong to the board: the Plan and New trip buttons and the specialist tags under each plan.

## Typography

**Display Font:** Barlow (with system-ui, sans-serif)
**Label/Mono Font:** JetBrains Mono (with ui-monospace, monospace)

**Character:** Barlow is a grotesk drawn from road and rail signage, so it reads as wayfinding at heading sizes and stays plain in long plans. JetBrains Mono gives the flap cells their fixed-pitch, mechanical figures. All text uses tabular numerals.

### Hierarchy
- **Display** (700, 40px, 1.1, -0.02em): the empty-state question only. 32px under 860px.
- **Headline** (700, 30px, 1.2): a plan's top heading.
- **Title** (700, 24px, 1.2): plan section headings; h3 drops to 600 at 19px, h4 to 600 at 16px.
- **Board Title** (700, 22px, 0.06em, uppercase): the product name on the board. 15px on narrow screens.
- **Body** (400, 16px, 1.55): plan copy at a 72ch measure. User messages and the composer run at 17px.
- **Label** (600, 12px, 0.14em, uppercase): board column headers, board meta labels, hall section names and plan table headers (0.1em there). Each labels a real column or group of data.
- **Flap** (JetBrains Mono 700, 18px, 1, uppercase): flap cell figures. Scales to 11px in example prompts and 10px on narrow screens.
- **Mono** (JetBrains Mono 400, 13px): thread IDs, call counts and inline code.

### Named Rules
**The Mono-Means-Machine Rule.** JetBrains Mono is reserved for what a machine prints: flap figures, times, counts and IDs. Words a person reads as prose are always Barlow.

## Layout

The page is a two-row grid: the board as an auto-height header, then the hall filling the rest of the viewport. The hall is a 260px side column (New trip, city guides, interests, thread ID) beside the conversation column; the thread scrolls on its own and the composer is pinned at its foot. Thread content, examples and the composer cap at 880px, user messages at 720px, plan prose at 72ch.

Horizontal page padding is 48px, 28px at 1100px and below (side column 220px), and 16px at 860px and below. Under 860px the side column disappears, its content repeats at the end of the thread, New trip moves onto the board, and the board drops its task column, clock and turn number so the four specialist rows still fit with shrunken flap cells (12 by 18px).

Spacing steps are 8, 12, 16 and 24px, with 28px between turns and 3px between flap cells. Board rows stack with 6px of separation.

## Elevation & Depth

The system is flat. Depth is carried by material contrast, black board over light hall, and by one-step tonal lifts inside the board (row to running row). The only shadows are physical details of the flap cell, a 1px dark lower edge and an inner bottom line, and the composer's amber focus glow.

### Shadow Vocabulary
- **Flap edge** (`box-shadow: 0 1px 0 #0a0a0b, inset 0 -1px 0 #00000040`): flap cells only, with a 1px hinge line across the middle.
- **Composer focus** (`box-shadow: 0 0 0 3px #f2c23066`): the composer while its field has focus.

### Named Rules
**The Flat Hall Rule.** Nothing on the hall floats. Paper surfaces sit on the concrete with a 1px rule border and no shadow.

## Shapes

Corners are small and get rounder as objects get larger. Flap cells are nearly square (2px), specialist tags and inline code 3px, buttons, board rows and chips 4px, and messages, example cards and the composer 6px. Borders are 1px hall rules on paper surfaces; the composer alone carries a hard 2px ink border, marking it as the one place the traveller writes.

## Components

### Buttons
- **Character:** small slabs of board, black with amber type.
- **Primary (Plan):** board black, amber label, 700 at 16px with 0.04em tracking, 4px radius, 10px 22px padding.
- **Hover / Disabled:** hover lifts to #26282c; while planning it greys to #4a4b4f with #c9cacd text and reads "Planning...".
- **New trip:** same material at 15px with a stroked plus icon; on the board it switches to the flap-cell face.

### Chips
- **Interest chips:** #f0efec fill, 1px hall rule, 4px radius, 14px Barlow. Informational, not interactive.

### Cards / Containers
- **User message:** ticket paper, 1px rule, 6px radius, 12px 16px padding, 17px text.
- **Example prompt:** paper card with a small flap label (the city) beside the prompt text; hover darkens the border to ink.
- **Plan:** no container. Markdown on the hall, with tables on paper behind a 1px rule.
- **Error message:** pale red-orange tint (#fbe7e2) with a #e9b3a7 border and dark red-brown text.

### Inputs / Fields
- **Composer:** paper, 2px ink border, 6px radius, borderless auto-growing textarea (to 180px) at 17px, with the Plan button inside on the right.
- **Focus:** a 3px amber glow outside the border. Elsewhere focus is a 2px ink outline, amber on the board.

### Split-flap Display (signature)
Fixed-width rows of 22 by 30px cells with 3px gaps, padded to a set width so blank cells stay visible. When a value changes, each cell steps through characters in a 90ms flip (rotateX from -80deg), staggered 28ms per cell. The tone class colours a whole word: amber for names and times, white for running, green for done, red-orange for errors, dim for idle.

### Specialist Board
A full-width table of four rows: specialist name in flap cells with an amber call count, the task with its data source underneath, elapsed time, and status. A running row lifts to the live fill and its status blinks on a 1.6s stepped cycle. A screen-reader live region announces changes.

### Specialist Tags
Under each plan, a 1px rule and a row of miniature board tags (board black, white name, amber mono elapsed time, 3px radius). When no specialist ran, a single outlined tag says so.

## Do's and Don'ts

### Do:
- **Do** keep the board black (board) at full width at the top of every surface, with amber as its default figure colour.
- **Do** show agent status as flap cells in exactly one tone each: white running, green done, red-orange error, dim idle.
- **Do** set every value a machine reports (times, counts, IDs) in JetBrains Mono, and everything else in Barlow.
- **Do** keep the hall flat: paper on concrete with 1px rules, no shadows.
- **Do** honour reduced motion: flips, blinks and transitions all switch off.

### Don't:
- **Don't** hide agent activity in a collapsed "thinking" accordion or grey chat bubbles.
- **Don't** use status tones on the hall, or amber as a hall fill.
- **Don't** set prose, headings or button labels in the mono face.
- **Don't** round flap cells beyond 2px or give them gradients; they are physical flaps with a hinge line.
