---
name: "赛博分身"
description: "观星问命：以夜色、金线命盘与真实年份星轨组织个人道路推演。"
colors:
  bg: "#0c1519"
  card: "#131f23"
  card2: "#19282a"
  ink: "#ede6d6"
  dim: "#b1b3a9"
  gold: "#d4b77b"
  gold2: "#e9cb92"
  blue: "#99c4b4"
  green: "#a3cfb4"
  red: "#f0a29b"
  line: "#34403d"
  nav-bg: "#0a1215"
  nav-ink: "#b1b3a9"
  nav-active: "#24312e"
  accent-soft: "#29302a"
  accent-line: "#756a4a"
  success-bg: "#1d302a"
  warning: "#d8be85"
  warning-bg: "#332e22"
  error-bg: "#3b2527"
  focus: "#d4b77b"
  muted: "#b1b3a9"
  white: "#131f23"
typography:
  display:
    fontFamily: '"Avatar Serif", "Songti SC", "SimSun", serif'
    fontSize: "32px"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "0.025em"
  headline:
    fontFamily: '"Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'
    fontSize: "18px"
    fontWeight: 650
    lineHeight: 1.5
  title:
    fontFamily: '"Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'
    fontSize: "15px"
    fontWeight: 650
    lineHeight: 1.6
  body:
    fontFamily: '"Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: '"Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'
    fontSize: "13px"
    fontWeight: 500
    lineHeight: 1.6
rounded:
  control: "7px"
  panel: "12px"
  node: "12px"
  tag: "4px"
spacing:
  "8": "8px"
  "10": "10px"
  "12": "12px"
  "16": "16px"
  "20": "20px"
  "24": "24px"
  "28": "28px"
  "32": "32px"
components:
  button-primary:
    backgroundColor: "{colors.gold}"
    textColor: "{colors.card}"
    rounded: "{rounded.control}"
    padding: "10px 19px"
  button-primary-hover:
    backgroundColor: "{colors.gold2}"
  button-secondary:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "10px 19px"
  button-ghost:
    backgroundColor: "{colors.card}"
    textColor: "{colors.dim}"
    rounded: "{rounded.control}"
    padding: "10px 19px"
  input:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "10px 12px"
  navigation:
    backgroundColor: "{colors.nav-bg}"
    textColor: "{colors.nav-ink}"
    padding: "11px 13px"
    rounded: "{rounded.control}"
  tag:
    backgroundColor: "{colors.warning-bg}"
    textColor: "{colors.warning}"
    rounded: "{rounded.tag}"
    padding: "3px 7px"
  panel:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
  path-node:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.ink}"
    rounded: "{rounded.node}"
    padding: "17px"
    width: "264px"
---

# Design System: 赛博分身

## Overview

**Creative North Star: "观星问命"**

This system applies to the independent avatar workspace at `web/static/avatar.html`, its stylesheet `web/static/avatar-theme.css`, and avatar-scoped output in `avatar.js` and `auth.js`. The main council site at `web/static/index.html` has its own visual system and scope.

Ink-dark surroundings, deep teal working surfaces, antique-gold actions and moon-white text make the workspace feel like an observatory for personal choices. Chinese serif titles establish the cultural atmosphere; familiar form controls and quiet UI typography support dense reading. Fine inline geometry gives the astral dial its character, and the finite star path maps actual recorded years to their events.

**Key Characteristics**

- Persistent orientation through the navigation rail, current-page label and current-step state.
- Antique gold marks actions and chosen routes; jade provides a restrained companion accent.
- Chinese serif titles paired with compact UI typography and spacious long-form result text.
- Real-year star paths and responsive route graphs with explicit labels and expandable evidence.

## Colors

The palette combines ink-dark surroundings, antique gold, jade and warm reading text; tonal differences establish working surfaces.

### Primary

- **Antique Gold** uses `gold` for primary actions, current steps, profile bars and main-path connectors. **Lit Gold** uses `gold2` for hover, selected text, links and detail controls.
- **Gold Wash** and **Gold Edge** use `accent-soft` and `accent-line` for selected options, chosen nodes and supporting outlines.
- **Focus Gold** uses `focus` for visible keyboard focus.

### Secondary

- **Astral Jade** uses the retained `blue` name for the dial's inclined orbit.
- **Success Jade** and **Success Depth** use `green` and `success-bg` for positive assessment states.
- **Caution Gold** and **Caution Depth** use `warning` and `warning-bg` for intermediate grades, notices and badges.
- **Error Coral** and **Error Depth** use `red` and `error-bg` for failed operations and low assessment states.

### Neutral

- **Night Ink** uses `bg` for the workspace, quiet inputs and comparison nodes.
- **Deep Teal Panel** uses `card` for working surfaces, fields and dialogs. The retained `white` variable is a dark surface alias, including the ink on filled gold controls.
- **Raised Teal** uses `card2` for explanatory side panels and supporting content.
- **Moon White** uses `ink` for primary text. **Stone Text** uses `dim` and its `muted` alias for supporting text.
- **Quiet Edge** uses `line` for outlines, dividers and neutral field borders.
- **Observatory Night**, **Navigation Stone** and **Active Teal** use `nav-bg`, `nav-ink` and `nav-active` for the rail, its text and selected backgrounds.

**The Route Evidence Rule.** Express selected main routes and comparison branches with text labels and connector styles alongside their color treatment.

## Typography

**Display Font** is the locally hosted Avatar Serif face, an OFL-licensed Noto Serif SC 600 Chinese heading subset at `web/static/fonts/avatar-serif.ttf`. Its license is `web/static/fonts/NotoSerifSC-OFL.txt`. The active fallback stack uses Songti SC, SimSun and serif. The older Avatar Display font remains declared for compatibility; it is not the active display token.

**Body Font** uses the system UI stack recorded in the tokens. Controls, navigation, labels and result prose share it.

The serif face supplies the astronomical and divinatory character in titles; the sans-serif UI keeps interactions legible. Newly introduced characters fall back when absent from the local heading subset.

### Hierarchy

- **Display** carries page headings. At widths up to (1050px), page headings become (25px).
- **Headline** carries working-panel headings. Selected supporting headings use (17px).
- **Title** carries compact section headings. Field-group headings use (14px).
- **Body** carries interface text. Long result passages and guidance use line height (1.9), with guidance capped at (72ch), annual reading at (70ch) and timeline reading at (75ch) where implemented.
- **Label** carries field labels and compact controls. Metadata and badges use (12px). Dates, years and numeric measures use tabular numerals where implemented.
- Brand text uses the display family at (21px), becoming (17px) in the compact desktop rail. The star-path title uses (23px), becoming (21px) on mobile. Annual-entry titles use (22px), becoming (18px) on mobile.

**The Reading Hierarchy Rule.** Use the serif face for page, brand, selected aside, star-path and annual-entry titles; keep controls and result prose in the UI stack.

## Layout

The desktop shell has a fixed left rail (232px), a top bar (76px) and a centered main region capped at (1450px). Main-region padding is (39px 44px 32px). Working panels sit beside compact explanatory columns, with setup using a secondary column (270px) and decisions using (254px).

At widths from (1600px), top spacing and setup-panel padding expand, and the setup aside becomes (300px). At widths up to (1250px), the rail becomes (208px), horizontal main padding becomes (28px), and supporting columns contract. At widths up to (1050px), setup and decision layouts become one column and their explanatory asides are hidden.

At widths up to (720px), navigation becomes a sliding drawer (240px), the top bar becomes (65px), and main padding becomes (27px 20px 20px). Action groups stack and their direct action buttons stretch across the available width. Inputs use (16px) text. The form retains two columns until widths up to (380px), when it becomes one column and outer gutters reduce to (14px).

Desktop path results grow horizontally within a scrollable region, capped at (74vh). At widths up to (720px), nodes use available width, paths stack vertically, and connector branches retain their main-route and comparison-route treatments. Result options, profile layers and timeline comparisons also become single-column where implemented. Star-path year controls wrap on mobile so every actual year remains accessible; the current-event summary stacks above its jump action. The dial aside follows the same single-column breakpoint as other explanatory asides.

## Elevation & Depth

Working panels use Deep Teal Panel and Raised Teal, fine outlines and internal dividers to establish depth. The interface has no drop-shadow vocabulary. Tonal steps keep long text anchored in the night setting; the navigation drawer uses a translucent scrim.

State transitions use (160ms) for background, border and text color with the shared easing curve. The drawer uses (200ms). The reduced-motion media query removes transitions and animations; the star-path controller separately honors the same preference.

## Shapes

Panels use gently rounded corners through the panel token. Controls use the smaller control radius. Decision nodes and conversation bubbles use the node radius, while tags use the compact tag radius. Circular step markers, process nodes and profile monograms provide small orientation anchors.

Fine one-pixel borders and dividers structure the dense interface. Main route connectors are solid gold. Comparison connectors and node outlines are dashed, accompanied by explicit route labels.

## Components

### Buttons

Buttons have a compact rounded rectangle, medium-weight text (13px), minimum height (42px), and aligned inline SVG icons. Primary buttons use Antique Gold with dark surface-colored text and brighten to Lit Gold on hover. Secondary buttons use Deep Teal Panel with a neutral outline. Ghost buttons share the compact geometry with a transparent border and supporting text. Hover states add Night Ink and Gold Edge. Pressed buttons move down (1px). Compact variants use minimum height (36px) and padding (8px 13px). Mobile default buttons have minimum height (43px).

Interactive controls expose a focus outline (3px) with offset (3px). Disabled buttons retain their geometry with opacity (.55) and a wait cursor.

### Chips

Assessment tags pair a short text label with success, caution or error colors and matching dark semantic backgrounds. Tags use the compact radius and small text (12px). Path grades appear beside route labels and dates.

### Cards / Containers

Working panels combine Deep Teal Panel, Quiet Edge and the panel radius. Setup-panel padding is (28px 30px 0), and decision-panel content uses (26px 28px 28px), with responsive reductions. Explanatory side panels use Raised Teal. Repeated rows and reading sections use dividers within their parent container.

### Inputs / Fields

Fields place a visible label above a dark, outlined, rounded control with a gap (7px). Single-line inputs and selects have minimum height (42px). Hover shifts the border to Gold Edge. Keyboard focus uses the shared outline. Disabled inputs use Night Ink and Stone Text. Textareas support vertical resizing and generous line height. The decision textarea uses Night Ink at rest, then Deep Teal Panel and a gold border on focus.

### Navigation

Navigation items align a stroked SVG icon, a function label and optional state text inside the dark rail. Hover and current-page states use Active Teal. Hover uses Moon White and the current page uses Lit Gold. The current page also uses medium emphasis and `aria-current`. Mobile navigation slides from the left over a scrim, with a labeled menu control and Escape-key dismissal.

### Personal Path Graph

Chosen path nodes use Gold Wash with Gold Edge borders, and the root receives a Antique Gold outline. Comparison nodes use Night Ink and dashed outlines. Each node identifies its route role in text, followed by year, age and available grade information. Expandable details reveal supporting material. The desktop graph supports horizontal reading and keyboard focus. Mobile reflows it into a nested vertical graph with visible connectors.

### Fortune and Yearly Life

The decision flow presents each road's fortune, opportunities and risks before the user chooses. Road controls expose their selected state with a gold wash, a gold outline and an explicit text label. Selection enables a separate start action. The user chooses a duration of three, four or five years after reading the fortunes.

New simulations display one continuous annual account. Each year presents the avatar's actions, resulting experiences and end-of-year changes in career, finances, relationships and wellbeing. Dividers separate annual entries in a single reading column, with supporting fortune readings inside expandable details. Existing branching histories retain the path graph. The star-path summary appears above annual records, legacy main chains and panorama timelines; each uses its own recorded year nodes.

### Astral Dial and Year Star Path

The dial is original inline SVG geometry: fine concentric rings, cardinal ticks, an inclined jade orbit and a central four-point star. It uses gold and quiet gold edges on Raised Teal, with no bitmap dependency.

The year star path uses a thin curved SVG track with gold year stops, a traced line and a traveling point. Actual record years appear as labeled buttons below it. The selected button has Gold Wash, Gold Edge and `aria-current`; the current year, event title and summary update together.

Playback is finite, from (3200ms) to (9000ms), calculated from record count at (1600ms) per year within those limits. Users can pause, replay, select any year manually, and jump to the matching record, where the heading receives focus. Offscreen content, hidden browser tabs and navigation away pause playback. Reduced motion shows the complete path, hides playback controls and retains manual year selection and the jump action.

**The Recorded Years Rule.** Drive star-path stops, selection and event summaries from the rendered record's actual years; never imply a separate fortune measure through the curve's height.

### Local Workspace

Opening the page restores the local workspace automatically. The top bar identifies the local space while profile and history data load through the existing APIs.

## Do's and Don'ts

### Do

- **Do** apply this system within the independent avatar workspace and its avatar-scoped supporting components.
- **Do** pair route colors with route labels and solid or dashed connectors.
- **Do** preserve the distinct main text, supporting text, field labels and semantic status hierarchy.
- **Do** retain visible keyboard focus, labeled controls and the reduced-motion behavior.
- **Do** keep star-path playback finite, user-controlled and synchronized with actual year records.
- **Do** preserve responsive graph reflow and full-width direct mobile actions.

### Don't

- **Don't** propagate this avatar theme into the separate council-site visual system.
- **Don't** remove route labels when using selected or comparison colors.
- **Don't** stretch the fixed-width desktop path graph across a narrow mobile viewport.
- **Don't** assume the heading font subset covers newly introduced text.
- **Don't** restart playback indefinitely or continue it offscreen, in a hidden tab or after leaving the journey screen.
