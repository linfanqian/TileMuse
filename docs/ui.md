# UI draft and mockup

Main user flow and screen layout for the MVP (issue #8). The mockups are a direction, not a pixel spec.

## User flow

```mermaid
flowchart LR
    idea([Vague idea]) --> interview[Interview<br/>one question at a time,<br/>2-4 suggested answers]
    interview -->|field filled| spec[(Design spec<br/>live summary + fields)]
    spec -->|a field is missing or vague| interview
    spec -->|all fields ready:<br/>Generate map| editor[Editor<br/>map + issues]
    editor -->|paint / move tiles and objects| check{Validate}
    check -->|breaks a hard rule| revert[Revert edit<br/>toast explains why] --> editor
    check -->|ok, or only spec-rule issues| editor
    editor -->|edit spec fields| regen[Regenerate<br/>same seed] --> editor
    editor --> export([Export for Tiled])
    editor -.->|stretch: new idea or feedback| interview
```

1. **Idea.** The user types a rough idea into the chat.
2. **Interview.** The agent asks about the most important missing or vague field. Each question has 2-4 suggested answers, a one-line reason in plain language, and a free-text option. The design spec panel fills in live.
3. **Generate.** "Generate map" unlocks once every field is ready. The backend generates with a seed and validates. Once a map is made, Generate map asks first, since the map and its edits are replaced.
4. **Edit.** The user paints tiles and places objects. Validation runs after every edit. Changing spec fields regenerates the map with the same seed.
5. **Export.** "Export for Tiled" downloads a zip with a `.tmj` file and its tile sheet, for Tiled, Phaser, or Godot.

## Screens

### 1. Interview

![Interview screen](ui/interview.png)

- **Chat (left).** Agent questions show suggested-answer chips. The chosen chip is echoed as the user's reply. "Something else…" or the composer lets the user answer in their own words.
- **Design spec (right).** A plain-English summary at the top, then one row per required field with a status: `ready`, `asking`, or `next`. The progress bar shows how close the interview is to done.
- **Generate map** stays disabled until every field is ready. "Edit JSON" opens the raw spec for power users.

### 2. Editor

![Editor screen](ui/editor.png)

- **Top bar.** The seed and Regenerate (a new seed means a new layout for the same spec), and the primary **Export for Tiled** action.
- **Left rail.** Tabs for Chat and Spec. The Spec tab shows the whole spec and edits its size, shape, decor, doors, objects and zones (counts, and which kinds), and layout rules. The other fields show as text. Add zone offers the zones the spec's kit fills in. Apply asks first, since the map's edits are lost, then regenerates the map with the same seed. The backend checks the change, and an error shows next to the field to change, with the map kept as it was. The interview and the Spec tab share one spec. Once applied, a change is the spec the interview continues from. A spec the interview changes after the map was made opens in the Spec tab as changes to apply, with a note saying so. Reset goes back to the map's spec.
- **Center.** A tool palette (select, erase, Undo, Redo, ungroup, Grow, Shrink, door, and one tool per object kind), the map canvas, and a one-line status bar with the hovered tile and the zoom. The zoom steps with − and +, scrolls with Ctrl or Cmd and the wheel, fits the whole map, or takes a typed percent, rounded to the nearest cell size the map can draw in whole pixels. A notice saying why a move or placement did nothing floats over the bottom of the map, so the map never shifts. It fades out after 4 seconds, or goes at once on the next click, tool, or map; clicks pass through it. A right click on the map with any tool but select picks select, placing, painting, or erasing nothing and opening no menu; in the middle of a drag it drops the drag first, so nothing is kept. With select on, it opens the browser's menu as before, and a Control-click on a Mac still clicks. Undo, or Ctrl+Z (Cmd+Z on macOS), steps back through the kept edits one at a time: a drag that paints or erases, or one move or erase of a selection, is one step. Redo, or Ctrl+Shift+Z (Cmd+Shift+Z on macOS) or Ctrl+Y, steps forward again through what Undo stepped back from, until a new edit is kept. A new map clears both, and neither is kept across a reload. The map is its room, the floor, and the ring of wall around it, one cell thick, as the generator draws it. Grow and Shrink go over the box a drag spans, shown live and kept on release, so dragging back makes the box smaller; a click is a one-cell box. Grow takes the box's cells next to the room into it, inside the map's rectangle, and Shrink takes them out; the ring then goes around the new room, so a Shrink narrower than 3 cells on a straight edge widens along it to 3, around the cells it was on, a drag growing from those 3, and a corner shrinks a cell at a time. Hovering or dragging outlines the cells it would change, blue where the map gains them and hatched where the room loses them, or outlines in red the cell and what's in the way, with the reason in the status bar. A door follows its edge, and one on a straight run of wall stays on one, so its ends never cover a corner; Shrink doesn't take a cell with anything on it or cut the room in two. The ground brushes paint only inside the outline, and Erase on a door closes it to wall. A door goes only on a straight run of the edge's wall, as the generator puts doors, so its frame never covers a corner or another door's; hovering anywhere else outlines the cell in red. Hovering with Erase dims what a click would remove, over every cell it covers, all of a prop or building, and the status bar names it, or says there's nothing to erase. A zone is a group of things with a purpose, such as a shrine's well and traps or a pen and its sheep, kept in the map with the cells it covers, in any shape, and the cells the player must be able to reach, one of which is enough. The generator keeps every zone it fills in, a house or pen too, and the validator counts zones and checks their reach by these alone, so a stray well is no shrine. The place panel lists the kit's zones after its buildings and animals, each laid out by the generator at its size with a fixed seed, so it looks the same each time, and a kit may round one, as a grove or plaza is, leaving out its box's four corners, or pave its cells, as a plaza's are, and the paving moves and erases with it; a zone the kit gives sizes to is dragged out to a size between them, and laid out again at that size. A house or pen from the panel is a zone of its own cells. Above the kit's zones, under Suggested zones, the panel lists up to 4 zones the LLM suggests for the scene once its spec is ready, made only of the kit's props and laid out as the kit's are, at a fixed size. They're kept with the spec, asked for again only when its kit, theme, or mood changes, and place, move, erase, and ungroup as the kit's zones do; a generated map holds none of them. Without an API key, or when the LLM fails, the panel lists only the kit's zones. A zone places only on open floor with nothing on its cells, crossing no house or fence: all in another zone's cells, where it nests and stays a zone of its own, or out of every zone. A click on anything in a zone, or on a cell it covers, picks the innermost zone, with everything in it and the zones nested in it; it moves and erases as one, keeping to the same rule, a box holds it only whole, and Erase hover dims all its cells and names it. A thing moved or placed wholly into a zone's cells joins it, and one partly in is refused. Grow and Shrink don't change a zone's cells. ungroup ("ungroup: will break the zone") breaks the outermost zone in the selection: everything in it, a building too, stands on its own, the zones nested in it stay, and it can't be grouped again, only placed anew from the panel; the validator reports the zone missing if the spec asks for it.
- **Issues (right).** One card per violation, with the rule, the explanation from the explainer, and a suggested fix. "Show on map" highlights the tile (the red outline on the guard). Passing rules are listed below so the user knows what was checked.
- **Toast.** An edit that would break a hard rule is reverted immediately and explained. The toast fades out after 6 seconds, or goes at once on the next edit or map; clicks pass through it. Here, a bookshelf (shown dashed) would have sealed off the door.

## Design decisions

- **Two kinds of problems, two treatments.** Hard rules (every door and object reachable, no object inside a wall, required objects present) make an unplayable map, so a breaking edit is reverted with a toast, as the proposal's "reject invalid changes and revert" asks. A problem the map already had doesn't block edits. Spec rules (`door_count`, `min_distance`, `max_density`) are listed as issues the user can fix or accept, since fixing them may take several moves, like moving a door. Built in #17.
- **The spec stays visible.** It is a side panel in the interview and a tab in the editor, so it is the single source of truth the user can always see and edit.
- **Choices over open questions.** Every interview question offers 2-4 concrete answers, for users without design training.
- **Explanations come from the explainer.** Issue text and fixes come from its templates, so the UI never invents violations.

## Open questions

- Should "Apply fix" exist for spec-rule issues, or only "Show on map"? An automatic fix would need a new deterministic fixer and is likely post-MVP.
- Does editing the map (for example, adding a third guard) update the spec's object counts, or only flag a mismatch? The proposal says "change spec settings accordingly".
- Export step: a direct download (as drawn) or a small dialog with format notes and a Phaser snippet?

## Updating the mockups

The PNGs are rendered from [`ui/mockup.html`](ui/mockup.html). Edit it, open `mockup.html?screen=interview` or `?screen=editor` in a browser, and take a 1440×900 screenshot. With Chrome headless:

```sh
chrome --headless=new --window-size=1440,900 --hide-scrollbars \
  --screenshot=docs/ui/editor.png "file://$PWD/docs/ui/mockup.html?screen=editor"
```
