import {
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type MouseEvent,
  type ReactNode,
  type Ref,
} from 'react'
import {
  drawMap,
  layoutZone,
  TILESHEET_URL,
  type Placeable,
  type Drawing,
  type Recipe,
  type GameMap,
  type Ground,
  type Kit,
  type ObjectKind,
  type PropSizes,
  type Tile,
  type ZoneKind,
} from '../../api/client'
import {
  blockedCell,
  boxOf,
  stretchBox,
  cellKey,
  cellsOfPieces,
  animalAt,
  decorAt,
  eraseObject,
  erasing,
  erasePieces,
  holds,
  isEmpty,
  landing,
  movePieces,
  NONE,
  pieceAt,
  piecesIn,
  union,
  without,
  type Box,
  type BlockingKinds,
  type Pieces,
  type Reshape,
  inYard,
  indexBuildings,
  indexObjects,
  indexProps,
  isDoor,
  line,
  moveBuilding,
  moveDecor,
  moveObject,
  paintGround,
  atEdge,
  doorFits,
  doorReachable,
  inOutline,
  reshape,
  doorSide,
  paintTile,
  placePiece,
  sizedBox,
  placing,
  holdsZone,
  sizable,
  zoneBox,
  zoneAt,
  ungroup,
} from './edit'
import {
  ArmchairIcon,
  EraserIcon,
  GrowIcon,
  PointerIcon,
  RedoIcon,
  UngroupIcon,
  ShrinkIcon,
  UndoIcon,
} from './icons'
import { projectDrawing, sprites, type Layers } from './sprites'
import './MapEditor.css'

// On-screen size of a cell at 100%: 16px tiles drawn at twice their size, so pixels stay sharp.
const CELL = 32
// The cell sizes the zoom buttons step through. Ctrl or Cmd with the wheel zooms smoothly
// between the ends.
const ZOOM_STEPS = [4, 6, 8, 12, 16, 24, 32, 48, 64]
const MIN_CELL = ZOOM_STEPS[0]
const MAX_CELL = ZOOM_STEPS.at(-1)!
// The most one wheel event zooms by, so a mouse wheel notch is a small step, not a jump.
const MAX_WHEEL_FACTOR = 1.25
// The map area's padding on each side, from MapEditor.css.
const AREA_PADDING = 24
// Below this size, the outline for a pointed-out cell is drawn outside it, not over it.
const SMALL_CELL = 16
// On-screen size of a tile in the tool strip.
const ICON = 24
// On-screen size of a decoration in the picker, as a whole.
const PICKER_ICON = 32

// Tile values, the tiles a tool paints, and how each tile value is named. The colors draw the
// map until the kit's tiles arrive, or if they can't be loaded. Walls and the outside aren't
// painted: they follow the outline, which Grow and Shrink move.
const TILES = { floor: 0, wall: 1, door: 2, void: 3 } as const
const TILE_TOOLS = { door: TILES.door } as const
const VOID = TILES.void
type TileTool = keyof typeof TILE_TOOLS
const RESHAPE_TOOLS = ['grow', 'shrink'] as const
// Ground brushes, offered for kits that draw ground.
const GROUND_TOOLS = { grass: 0, dirt: 1, tilled: 2, paved: 3 } as const
type GroundTool = keyof typeof GROUND_TOOLS
const GROUND_NAMES: Record<Ground, string> = {
  0: 'grass',
  1: 'dirt',
  2: 'tilled',
  3: 'paved',
}
// Floor colors by ground, while the kit's tiles aren't drawn.
const GROUND_COLORS: Record<Ground, string> = {
  0: '#9cc760',
  1: '#c49a6c',
  2: '#8a5a2b',
  3: '#b8b8ae',
}
const TILE_NAMES: Record<Tile, string> = {
  0: 'floor',
  1: 'wall',
  2: 'door',
  3: 'outside the map',
}
const TILE_COLORS: Record<Tile, string> = {
  0: '#e8e2d0',
  1: '#4a4a4a',
  2: '#b5651d',
  3: 'transparent',
}
// A house's walls, colored until its tiles are drawn. Its door takes the door color.
const HOUSE_COLOR = '#a0522d'
// A prop's cells, colored until its tiles are drawn.
const PROP_COLOR = '#8b7d6b'
// No prop sizes until a drawing gives them, so each prop covers one cell.
const NO_SIZES: PropSizes = {}
// How long a notice shows if nothing clears it first.
export const NOTICE_MS = 4_000
// How long a notice takes to fade out, at the end of NOTICE_MS. As .fades in index.css.
const FADE_MS = 300
const WAITING = "Can't edit yet: the kit's piece sizes haven't loaded."
// Undo's and Redo's keys, as a Mac or another system names them.
const MAC = /Mac|iPhone|iPad/.test(navigator.userAgent)
const UNDO_KEYS = MAC ? '⌘Z' : 'Ctrl+Z'
const REDO_KEYS = MAC ? '⇧⌘Z' : 'Ctrl+Shift+Z'

// Every object kind needs a marker; `satisfies` fails typecheck if a kind is missing.
const MARKERS = {
  player_spawn: { label: 'P', color: '#2f7de1' },
  chest: { label: 'Ch', color: '#c9a227' },
  key: { label: 'K', color: '#9b59b6' },
  enemy: { label: 'E', color: '#d64545' },
  npc: { label: 'N', color: '#2e8b57' },
} satisfies Record<ObjectKind, { label: string; color: string }>

// How the panel titles each catalog kind it groups props and decor by.
const GROUPS: Partial<Record<NonNullable<Placeable['group']>, string>> = {
  object: 'Scenery',
  item: 'Items',
  decor: 'Ground details',
}
// The panel section a placeable is listed in: gameplay objects, then buildings, animals, the
// zones suggested for the scene and the kit's, then props and decor by catalog kind.
function section(p: Placeable): string {
  if (p.layer === 'object') return 'Gameplay'
  if (p.layer === 'building') return 'Buildings'
  if (p.layer === 'animal') return 'Animals'
  if (p.layer === 'zone') return p.suggested ? 'Suggested zones' : 'Zones'
  return (p.group && GROUPS[p.group]) ?? plain(p.group ?? p.layer)
}
const samePiece = (a: Placeable | null, b: Placeable | null) =>
  a?.layer === b?.layer &&
  a?.kind === b?.kind &&
  (a?.variant ?? null) === (b?.variant ?? null)

const NO_RECIPES: Recipe[] = []

type Tool = 'select' | 'erase' | 'place' | TileTool | Reshape | GroundTool
type Cell = { x: number; y: number }
// A drawing, the kit it belongs to, and the map it was drawn for.
type Drawn = { kit: Kit; map: GameMap; drawing: Drawing }
type SetHover = (cell: Cell | null) => void

// Shift, Ctrl, or Cmd: a click or box adds to the selection.
const adds = (event: MouseEvent) =>
  event.shiftKey || event.ctrlKey || event.metaKey

const isTileTool = (tool: Tool): tool is TileTool => tool in TILE_TOOLS
const isReshapeTool = (tool: Tool): tool is Reshape =>
  (RESHAPE_TOOLS as readonly Tool[]).includes(tool)
const isGroundTool = (tool: Tool): tool is GroundTool => tool in GROUND_TOOLS

// The layer toggles, and the drawing layers each one shows.
const LAYERS = {
  ground: ['floor'],
  decor: ['decor', 'scenery'],
  structures: ['walls'],
} as const satisfies Record<string, readonly (keyof Layers)[]>
type Toggle = keyof typeof LAYERS
const TOGGLES = Object.keys(LAYERS) as Toggle[]

const clampCell = (cell: number) => Math.min(MAX_CELL, Math.max(MIN_CELL, cell))

// The largest cell that shows the whole map in the area, but no bigger than 100%. Null when
// the area has no size yet, as before layout or in tests. The area always has a bounded
// height, even on a narrow screen where it may start below the fold, so Fit uses that.
function fitCell(
  area: HTMLElement,
  width: number,
  rows: number,
): number | null {
  // The size with no scrollbars, which a fitted map doesn't need, so one fit is enough.
  const w = area.offsetWidth - 2 * AREA_PADDING
  const h = area.offsetHeight - 2 * AREA_PADDING
  if (w <= 0 || h <= 0) return null
  return clampCell(Math.min(CELL, Math.floor(Math.min(w / width, h / rows))))
}

// Code names like player_spawn, shown as words.
const plain = (name: string) => name.replaceAll('_', ' ')
const titleCase = (name: string) =>
  name
    .split('_')
    .filter(Boolean)
    .map((w) =>
      w.toLowerCase() === 'npc' ? 'NPC' : w[0].toUpperCase() + w.slice(1),
    )
    .join(' ')
const objectLabel = (kind: string, variant?: string | null) =>
  variant ? `${titleCase(kind)} ${titleCase(variant)}` : plain(kind)
const placeableLabel = (d: Placeable) => objectLabel(d.kind, d.variant)

type Props = {
  map: GameMap
  kit: Kit
  onChange: (map: GameMap) => void
  // Undoes the last kept edit, and redoes the last undone one, from the buttons next to Erase.
  onUndo?: () => void
  canUndo?: boolean
  onRedo?: () => void
  canRedo?: boolean
  // Told the zone kinds the kit fills in, once a drawing says.
  onZoneKinds?: (kinds: ZoneKind[]) => void
  // Told the object kinds the kit provides, once a drawing says.
  onObjectKinds?: (kinds: ObjectKind[]) => void
  // Zones suggested for the scene, which place as the kit's do.
  recipes?: Recipe[]
  // A cell to point out, such as an issue's place. Drawn with a red outline.
  highlight?: Cell | null
}

export default function MapEditor({
  map: saved,
  kit,
  onChange,
  onUndo,
  canUndo = false,
  onRedo,
  canRedo = false,
  onZoneKinds,
  onObjectKinds,
  recipes = NO_RECIPES,
  highlight = null,
}: Props) {
  const [tool, setTool] = useState<Tool>('select')
  // What the place tool places, picked in its panel.
  const [toPlace, setToPlace] = useState<Placeable | null>(null)
  // The one thing selected, in the map it was picked in. An edit leaves it there, so it is back
  // if App undoes the edit.
  const [pick, setPick] = useState<{ map: GameMap; cell: Cell } | null>(null)
  const selected = pick?.map === saved ? pick.cell : null
  const setSelected = (cell: Cell | null) =>
    setPick(cell && { map: saved, cell })
  // Things selected together, by a box or Shift, Ctrl, or Cmd, in the map they were picked in,
  // and the cell a move is measured from: the last one clicked into the selection. Like a single
  // selection, it is back if App undoes the edit that moved it.
  const [group, setGroup] = useState<{
    map: GameMap
    pieces: Pieces
    grab: Cell | null
  } | null>(null)
  const held = group?.map === saved ? group : null
  // Why the last move did nothing, until the next click, tool, or map, or NOTICE_MS later.
  // Each one has its own id, so the same text again shows afresh.
  const [notice, setNotice] = useState<{
    map: GameMap
    text: string
    id: number
  } | null>(null)
  const notices = useRef(0)
  const say = (map: GameMap, text: string) =>
    setNotice({ map, text, id: (notices.current += 1) })
  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(null), NOTICE_MS)
    return () => clearTimeout(timer)
  }, [notice])
  const shownNotice = notice?.map === saved ? notice : null

  // The newest drawing from the backend. A failed request keeps the last one.
  const [drawn, setDrawn] = useState<Drawn | null>(null)
  // What the canvas shows right now, set by the canvas once it has painted. Null until then,
  // or if it can't paint, and then every cell is drawn in color.
  const [art, setArt] = useState<Drawn | null>(null)
  // Whether the map shows yet: once its first drawing has painted, or the kit's tiles can't be
  // had. Until then it is hidden, so a reload doesn't flash the cells' colors before the tiles.
  const [ready, setReady] = useState(false)
  const showArt = useCallback((shown: Drawn | null) => {
    setArt(shown)
    setReady(true)
  }, [])
  // The map while a drag paints it. The drag reaches onChange as one edit, on release.
  const [stroke, setStroke] = useState<GameMap | null>(null)
  // The same map, read by pointer events that come before React redraws.
  const stroking = useRef<GameMap | null>(null)
  // The map the drag began on. If App changes the map under it, as when it undoes the edit
  // before, the drag is dropped: it holds that edit's tiles too.
  const [base, setBase] = useState<GameMap | null>(null)
  // The map App holds now, read when a request made on an earlier one answers.
  const current = useRef(saved)
  useEffect(() => {
    current.current = saved
  }, [saved])
  const live = stroke !== null && base === saved
  const map = live ? stroke : saved
  // The layers and overlay the toggles hide.
  const [hidden, setHidden] = useState<ReadonlySet<Toggle>>(new Set())
  const hide = useMemo<Layers>(
    () =>
      Object.fromEntries(
        Object.entries(LAYERS).flatMap(([toggle, layers]) =>
          layers.map((layer) => [layer, hidden.has(toggle as Toggle)]),
        ),
      ),
    [hidden],
  )
  useEffect(() => {
    let current = true
    drawMap(kit, saved, recipes).then(
      (drawing) => current && setDrawn({ kit, map: saved, drawing }),
      () => current && setReady(true),
    )
    return () => {
      current = false
    }
  }, [kit, saved, recipes])
  const shown = useMemo(
    () => (drawn && drawn.kit === kit ? projectDrawing(drawn, map) : drawn),
    [drawn, kit, map],
  )
  // The kit's zone kinds, as one string, so App is told only when they change. `?.` too, for
  // a backend from before they were listed.
  const zoneKinds = drawn && (drawn.drawing.zones?.join(' ') ?? '')
  useEffect(() => {
    if (zoneKinds != null)
      onZoneKinds?.(zoneKinds ? (zoneKinds.split(' ') as ZoneKind[]) : [])
  }, [zoneKinds, onZoneKinds])
  const objectKinds =
    drawn &&
    [
      ...new Set(
        drawn.drawing.placeables
          ?.filter((p) => p.layer === 'object')
          .map((p) => p.kind) ?? [],
      ),
    ].join(' ')
  useEffect(() => {
    if (objectKinds != null)
      onObjectKinds?.(
        objectKinds ? (objectKinds.split(' ') as ObjectKind[]) : [],
      )
  }, [objectKinds, onObjectKinds])
  // How many cells each prop kind covers in the kit, from the newest drawing.
  const sizes = drawn?.drawing.prop_sizes ?? NO_SIZES
  // What the kit can place. `?.` too, for a backend from before they were listed.
  const placeables = drawn?.drawing.placeables ?? []
  const twoRow = (drawn?.drawing.shift ?? 1) > 0
  const blocking = useMemo<BlockingKinds>(() => {
    const list = drawn?.drawing.placeables ?? []
    const objects = new Set(
      list.filter((p) => p.layer === 'object' && p.blocking).map((p) => p.kind),
    )
    if (!list.some((p) => p.layer === 'object')) objects.add('chest')
    return {
      objects,
      props: new Set(
        list.filter((p) => p.layer === 'prop' && p.blocking).map((p) => p.kind),
      ),
      decor: new Set(
        list
          .filter((p) => p.layer === 'decor' && p.blocking)
          .map((p) => p.kind),
      ),
    }
  }, [drawn?.drawing.placeables])
  const artIndex = useMemo(() => art && indexObjects(art.map), [art])
  const artBuildings = useMemo(() => art && indexBuildings(art.map), [art])
  const artProps = useMemo(
    () => art && indexProps(art.map, art.drawing.prop_sizes ?? NO_SIZES),
    [art],
  )

  // The zoom, as the size of a cell in pixels. Whole pixels, so cells line up with the tile
  // canvas.
  const [cell, setCell] = useState(CELL)
  // The newest zoom asked for, unrounded, so many small wheel steps add up. Wheel events can
  // come faster than renders, so each one builds on this rather than on the zoom last drawn.
  // A step that doesn't change the whole-pixel size doesn't redraw the grid.
  const target = useRef(CELL)
  const root = useRef<HTMLDivElement>(null)
  const area = useRef<HTMLDivElement>(null)
  const frame = useRef<HTMLDivElement>(null)
  // Rows above the map that a two-row top wall adds. Until a drawing says, room for one.
  const shift = art?.drawing.shift ?? 0
  const rows = map.height + (drawn?.drawing.shift ?? 1)

  // A point in the area to keep still while zooming: where it is in the area, where it is on
  // the map, and the cell size it was measured at.
  const anchor = useRef<{
    x: number
    y: number
    mapX: number
    mapY: number
    from: number
  } | null>(null)
  function setTarget(next: number) {
    target.current = clampCell(next)
    setCell(Math.round(target.current))
  }
  function zoomTo(next: number, at?: { x: number; y: number }) {
    const el = area.current
    const fr = frame.current
    if (el && fr) {
      const a = el.getBoundingClientRect()
      const f = fr.getBoundingClientRect()
      const point = at ?? { x: el.clientWidth / 2, y: el.clientHeight / 2 }
      // Measured from the map itself, so the area's padding and the margin that centers a
      // small map, which don't grow with the zoom, don't throw it off.
      anchor.current = {
        ...point,
        mapX: point.x - (f.left - a.left),
        mapY: point.y - (f.top - a.top),
        from: cell,
      }
    }
    setTarget(next)
  }
  // Scrolls so the anchor point shows the same part of the map after a zoom. Along a side
  // where the whole map fits, there is nothing to scroll and the map stays centered.
  useLayoutEffect(() => {
    const el = area.current
    const fr = frame.current
    const a = anchor.current
    anchor.current = null
    if (!el || !fr || !a || a.from === cell) return
    const ratio = cell / a.from
    const now = el.getBoundingClientRect()
    const f = fr.getBoundingClientRect()
    // Where that part of the map is now, and how far it must move back under the point.
    el.scrollLeft += f.left - now.left + a.mapX * ratio - a.x
    el.scrollTop += f.top - now.top + a.mapY * ratio - a.y
  }, [cell])

  function fit() {
    const el = area.current
    const next = el && fitCell(el, map.width, rows)
    if (next) setTarget(next)
  }
  // A new map opens fitted. A new map remounts the editor, so this runs once per map.
  const fitOnOpen = useRef(fit)
  useLayoutEffect(() => fitOnOpen.current(), [])

  // Ctrl or Cmd with the wheel zooms around the pointer, as does a trackpad pinch, which
  // browsers send as a wheel event with ctrlKey. Caught anywhere on the editor and not
  // passive, so the browser doesn't zoom the whole page instead.
  const wheelZoom = useRef<(e: WheelEvent) => void>(() => {})
  function onWheel(e: WheelEvent) {
    if (!e.ctrlKey && !e.metaKey) return
    e.preventDefault()
    // A mouse wheel in Firefox counts lines, not pixels.
    const delta = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY
    const factor = Math.min(
      MAX_WHEEL_FACTOR,
      Math.max(1 / MAX_WHEEL_FACTOR, Math.exp(-delta * 0.01)),
    )
    // Over the map, zoom around the pointer. Over the tools or status, around the middle.
    const rect = area.current!.getBoundingClientRect()
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top
    const inside = x >= 0 && y >= 0 && x <= rect.width && y <= rect.height
    zoomTo(target.current * factor, inside ? { x, y } : undefined)
  }
  // Updated after each render, so the listener sees the current cell size.
  useLayoutEffect(() => {
    wheelZoom.current = onWheel
  })
  useEffect(() => {
    const el = root.current
    if (!el) return
    const listener = (e: WheelEvent) => wheelZoom.current(e)
    el.addEventListener('wheel', listener, { passive: false })
    return () => el.removeEventListener('wheel', listener)
  }, [])
  const zoomIn = () => zoomTo(ZOOM_STEPS.find((c) => c > cell) ?? MAX_CELL)
  // What is typed in the zoom field, until Enter or leaving the field zooms to it. Null shows
  // the zoom.
  const [zoomDraft, setZoomDraft] = useState<string | null>(null)
  const zoomField = useRef<HTMLInputElement>(null)
  const percent = Math.round((cell / CELL) * 100)
  // Zooms to a typed percent: the nearest whole percent, then the nearest whole-pixel cell,
  // which the field then shows. Anything but a number leaves the zoom as it is.
  function typedCell(text: string): number | null {
    const typed = Number(text.trim().replace(/%$/, ''))
    if (text.trim() === '' || !Number.isFinite(typed)) return null
    return clampCell(Math.round((Math.round(typed) / 100) * CELL))
  }
  function zoomToPercent(text: string) {
    setZoomDraft(null)
    const next = typedCell(text)
    if (next !== null) zoomTo(next)
  }
  const zoomOut = () => zoomTo(ZOOM_STEPS.findLast((c) => c < cell) ?? MIN_CELL)

  // True when the canvas doesn't show this cell as the map has it: an edit not drawn yet, or
  // a door inside the room, which the kit draws as floor. Such cells are drawn in color.
  function needsColor(x: number, y: number): boolean {
    if (!art || !artIndex || !artBuildings || !artProps) return true
    const tile = map.tiles[y][x]
    // Off the grid, or void.
    const outside = (cx: number, cy: number) =>
      (map.tiles[cy]?.[cx] ?? VOID) === VOID
    const inside = ![
      [x, y - 1],
      [x, y + 1],
      [x - 1, y],
      [x + 1, y],
    ].some(([cx, cy]) => outside(cx, cy))
    // Unless structures are hidden, as the canvas draws doors.
    if (tile === TILE_TOOLS.door && inside && !hidden.has('structures'))
      return true
    const shownObj = art.map.objects[artIndex.get(cellKey(x, y)) ?? -1]
    const obj = map.objects[objectOn(x, y)]
    const shownHouse =
      art.map.buildings?.[artBuildings.get(cellKey(x, y)) ?? -1]
    const house = map.buildings?.[buildingOn(x, y)]
    const shownProp = art.map.props?.[artProps.get(cellKey(x, y)) ?? -1]
    const prop = map.props?.[propOn(x, y)]
    return (
      art.map.tiles[y]?.[x] !== tile ||
      (art.map.ground?.[y]?.[x] ?? 0) !== (map.ground?.[y]?.[x] ?? 0) ||
      shownObj?.kind !== obj?.kind ||
      (shownObj?.variant ?? null) !== (obj?.variant ?? null) ||
      JSON.stringify(shownHouse) !== JSON.stringify(house) ||
      JSON.stringify(shownProp) !== JSON.stringify(prop)
    )
  }
  // The status line owns the hovered cell, so hovering redraws only that line, not the grid.
  const setHover = useRef<SetHover>(null)
  // So does the preview of where the place tool would place.
  const setAim = useRef<SetHover>(null)

  // Brings a pointed-out cell into view at the current zoom, since a big map scrolls past
  // the screen.
  const grid = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!highlight) return
    const cell = grid.current?.children[highlight.y * map.width + highlight.x]
    cell?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  }, [highlight, map.width])

  // Built once per map, so drawing doesn't scan every object for every cell.
  const objectIndex = useMemo(() => indexObjects(map), [map])
  const objectOn = (x: number, y: number) =>
    objectIndex.get(cellKey(x, y)) ?? -1
  const buildingIndex = useMemo(() => indexBuildings(map), [map])
  const buildingOn = (x: number, y: number) =>
    buildingIndex.get(cellKey(x, y)) ?? -1
  const propIndex = useMemo(() => indexProps(map, sizes), [map, sizes])
  const propOn = (x: number, y: number) => propIndex.get(cellKey(x, y)) ?? -1

  // Picking erase with things selected together erases them.
  function chooseTool(next: Tool) {
    if (next === 'erase' && held) edit(erasePieces(map, held.pieces))
    setNotice(null)
    setTool(next)
    setSelected(null)
    setGroup(null)
  }

  function edit(next: GameMap) {
    if (next !== map) commit(next)
  }

  // Sends an edit on, unless the map has props whose sizes no drawing has given yet: until
  // then each covers one cell, and an edit could put something on the rest of one.
  const waiting = !drawn && (saved.props?.length ?? 0) > 0
  function commit(next: GameMap) {
    if (waiting) say(saved, WAITING)
    else onChange(next)
  }

  // The cells a drag has painted, each once, and the last one the pointer was on.
  const painted = useRef(new Set<string>())
  const last = useRef<Cell | null>(null)
  // Set when a drag ends, so the click that follows its release doesn't paint again.
  const stroked = useRef(false)
  const strokes =
    tool === 'erase' ||
    isTileTool(tool) ||
    isReshapeTool(tool) ||
    isGroundTool(tool)

  function brush(on: GameMap, cells: Cell[]): GameMap {
    for (const { x, y } of cells) {
      const key = cellKey(x, y)
      if (painted.current.has(key)) continue
      painted.current.add(key)
      on =
        tool === 'erase'
          ? eraseObject(on, x, y, sizes)
          : isTileTool(tool)
            ? tool === 'door' &&
              (!doorFits(on, x, y, twoRow) ||
                !doorReachable(on, x, y, sizes, blocking))
              ? on
              : paintTile(on, x, y, TILE_TOOLS[tool], twoRow)
            : isGroundTool(tool)
              ? paintGround(on, x, y, GROUND_TOOLS[tool])
              : on
    }
    return on
  }

  // Where a select drag began, and whether it adds to the selection; and the box it spans
  // once it reaches another cell.
  const boxFrom = useRef<{ cell: Cell; add: boolean } | null>(null)
  const [dragBox, setDragBox] = useState<Box | null>(null)
  const endBox = useRef<((clicks: boolean) => void) | null>(null)
  // Where a drag of the selection began, in the map it began on, the cell it is over (null off
  // the map), and whether it has left the cell it began on.
  const carryFrom = useRef<{ map: GameMap; cell: Cell } | null>(null)
  const [carry, setCarry] = useState<{
    map: GameMap
    from: Cell
    to: Cell | null
    moved: boolean
  } | null>(null)
  const carried = carry?.map === saved ? carry : null
  const endCarry = useRef<((drops: boolean, clicks: boolean) => void) | null>(
    null,
  )

  // A right click with any tool but select drops the drag, as Esc does, and picks select. It
  // comes before the menu, which Windows opens on the release, so the release ends nothing.
  const menuEnded = useRef(false)
  function backToSelect(awaitMenu: boolean) {
    if (sizeFrom.current) {
      dropSize.current?.()
      stroked.current = true
    }
    if (stroking.current) {
      stroking.current = null
      endStroke.current?.()
    }
    menuEnded.current = awaitMenu
    chooseTool('select')
  }

  // Where a drag that sizes a building began, and the cell the pointer is on.
  const sizeFrom = useRef<Cell | null>(null)
  const dropSize = useRef<(() => void) | null>(null)
  const pointed = useRef<Cell | null>(null)

  function press(event: MouseEvent, x: number, y: number) {
    if (event.button === 2 && tool !== 'select') return
    stroked.current = false
    // A press may keep focus where it is, so the zoom field is left by hand, which applies it.
    // A typed zoom resizes the grid, so that press does nothing else.
    const next = zoomDraft === null ? null : typedCell(zoomDraft)
    zoomField.current?.blur()
    if (next !== null && next !== cell) {
      event.preventDefault()
      stroked.current = true
      return
    }
    if (event.button === 0 && tool === 'select') {
      event.preventDefault()
      setNotice(null)
      if (!adds(event) && chosenCells.has(cellKey(x, y))) {
        carryFrom.current = { map: saved, cell: { x, y } }
        setCarry({ map: saved, from: { x, y }, to: { x, y }, moved: false })
      } else boxFrom.current = { cell: { x, y }, add: adds(event) }
      return
    }
    if (event.button === 0 && sizable(placingWith)) {
      event.preventDefault()
      sizeFrom.current = { x, y }
      setHover.current?.({ x, y })
      const done = () => {
        window.removeEventListener('mouseup', release)
        window.removeEventListener('keydown', key)
        dropSize.current = null
      }
      const refresh = () => {
        const at = pointed.current
        if (!at) return
        setHover.current?.({ x: at.x, y: at.y })
        setAim.current?.({ x: at.x, y: at.y })
      }
      const drop = () => {
        done()
        sizeFrom.current = null
        refresh()
      }
      const release = () => {
        done()
        endSize.current()
        refresh()
      }
      // Esc drops the drag, and the click its release brings.
      const key = (e: KeyboardEvent) => {
        if (e.key !== 'Escape') return
        drop()
        stroked.current = true
      }
      dropSize.current = drop
      window.addEventListener('mouseup', release)
      window.addEventListener('keydown', key)
      return
    }
    if (event.button !== 0 || !strokes) return
    // Keeps the drag from selecting text.
    event.preventDefault()
    painted.current = new Set()
    last.current = { x, y }
    refuse(saved, x, y)
    if (isReshapeTool(tool)) {
      reshapeFrom.current = { x, y }
      stroking.current = reshape(
        saved,
        boxOf({ x, y }, { x, y }),
        tool,
        sizes,
        twoRow,
      ).map
    } else stroking.current = brush(saved, [{ x, y }])
    setBase(saved)
    setStroke(stroking.current)
  }

  // Ends the drag, set while one runs.
  const endStroke = useRef<(() => void) | null>(null)
  // Where a Grow or Shrink drag began.
  const reshapeFrom = useRef<Cell | null>(null)

  function cross(event: MouseEvent, x: number, y: number) {
    // Released outside the window, where the release isn't seen: the sizing is dropped.
    if (sizeFrom.current && (event.buttons & 1) === 0) dropSize.current?.()
    const start = carryFrom.current
    if (start) {
      // Released outside the window, where the release isn't seen, or App changed the map
      // under the drag, as when it undoes the edit before: the drag is dropped.
      if ((event.buttons & 1) === 0 || start.map !== saved) {
        endCarry.current?.(false, false)
        carryFrom.current = null
        return
      }
      const moved =
        (carried?.moved ?? false) || start.cell.x !== x || start.cell.y !== y
      setCarry({ map: saved, from: start.cell, to: { x, y }, moved })
      return
    }
    const from = boxFrom.current?.cell
    if (from) {
      // Released outside the window, where the release isn't seen: the box ended there.
      if ((event.buttons & 1) === 0) {
        if (endBox.current) return endBox.current(false)
        boxFrom.current = null
        return
      }
      if (dragBox || from.x !== x || from.y !== y)
        setDragBox(boxOf(from, { x, y }))
      return
    }
    if (!stroking.current || !live) return
    // Released outside the window, where the release isn't seen: the drag ended there.
    if ((event.buttons & 1) === 0) return endStroke.current?.()
    // Grow and Shrink go over the box from where the drag began, so it can shrink back.
    const corner = reshapeFrom.current
    if (corner && isReshapeTool(tool)) {
      const box = stretchBox(saved, corner, { x, y }, tool, sizes, twoRow)
      setNotice(null)
      refuse(saved, x, y, box)
      stroking.current = reshape(saved, box, tool, sizes, twoRow).map
      setStroke(stroking.current)
      return
    }
    // Back on the map after leaving it, the drag goes on from here.
    stroking.current = brush(
      stroking.current,
      line(last.current ?? { x, y }, { x, y }),
    )
    last.current = { x, y }
    setStroke(stroking.current)
  }

  // Released anywhere, even off the map, the drag ends.
  useEffect(() => {
    if (!stroke) return
    const end = () => {
      const done = stroking.current
      stroking.current = null
      stroked.current = true
      last.current = null
      reshapeFrom.current = null
      setStroke(null)
      if (!done || !live || done === saved) return
      if (waiting) say(saved, WAITING)
      else onChange(done)
    }
    endStroke.current = end
    window.addEventListener('mouseup', end)
    return () => {
      endStroke.current = null
      window.removeEventListener('mouseup', end)
    }
  }, [stroke, live, saved, onChange, waiting])

  // What is selected before a Shift, Ctrl, or Cmd click or box adds to it.
  const picked = (): Pieces =>
    held?.pieces ??
    (selected ? pieceAt(map, selected.x, selected.y, sizes) : NONE)

  // A box drag selects everything in the box, or adds it to the selection.
  useEffect(() => {
    if (!dragBox) return
    // A release seen in the window is followed by a click, which the box takes.
    const end = (clicks: boolean) => {
      const add = boxFrom.current?.add ?? false
      const from = boxFrom.current?.cell ?? null
      boxFrom.current = null
      stroked.current = clicks
      setDragBox(null)
      const inside = piecesIn(map, dragBox, sizes)
      const pieces = add ? union(picked(), inside) : inside
      setSelected(null)
      setGroup(
        isEmpty(pieces)
          ? null
          : {
              map,
              pieces,
              // Moves are measured from where the box began, unless it adds to a group
              // that has a grab point already.
              grab: (add ? (held?.grab ?? selected) : null) ?? from,
            },
      )
    }
    const release = () => end(true)
    endBox.current = end
    window.addEventListener('mouseup', release)
    return () => {
      endBox.current = null
      window.removeEventListener('mouseup', release)
    }
  })

  const groupCells = useMemo(
    () =>
      held ? cellsOfPieces(held.map, held.pieces, sizes) : new Set<string>(),
    [held, sizes],
  )

  // Shift, Ctrl, or Cmd with a click adds the thing on the cell to the selection, or takes it
  // out if it is in.
  function toggle(x: number, y: number) {
    const piece = pieceAt(map, x, y, sizes)
    if (isEmpty(piece)) return
    const was = picked()
    const out = holds(was, piece)
    const pieces = out ? without(was, piece) : union(was, piece)
    const grab = held?.grab ?? selected
    const keepGrab =
      grab &&
      !(out && cellsOfPieces(map, piece, sizes).has(cellKey(grab.x, grab.y)))
    setSelected(null)
    setGroup(
      isEmpty(pieces)
        ? null
        : { map, pieces, grab: out ? (keepGrab ? grab : null) : { x, y } },
    )
  }

  // With things selected together, a click on one of them makes it the grab point (a box
  // starts with it where the box began), and a click on a free cell moves them all by its
  // offset from there. Returns false when the
  // click is left to the single selection, which drops the group.
  function moveGroup(x: number, y: number): boolean {
    if (!held) return false
    if (groupCells.has(cellKey(x, y))) {
      setGroup({ ...held, grab: { x, y } })
      return true
    }
    const piece = pieceAt(map, x, y, sizes)
    // A click on a pen's yard moves the group there, as a drag does, if it fits.
    const pen =
      piece.buildings.length === 1 ? map.buildings[piece.buildings[0]] : null
    const intoYard = !!pen && inYard(pen, x, y)
    const target = isEmpty(piece) || intoYard
    if (held.grab && target) {
      if (held.grab.x === x && held.grab.y === y) return true
      const moved = movePieces(
        map,
        held.pieces,
        x - held.grab.x,
        y - held.grab.y,
        sizes,
      )
      if (moved !== map) edit(moved)
      else blockedMove(held.pieces, x - held.grab.x, y - held.grab.y)
      return true
    }
    setGroup(null)
    return false
  }

  // The animal the selection holds: one clicked on away from any object.
  const here = selected ? pieceAt(map, selected.x, selected.y, sizes) : NONE
  const selectedAnimal = here.animals[0] ?? -1

  // The building the selection holds: one clicked on away from any object or animal.
  const selectedHouse = here.buildings[0] ?? -1

  // The prop the selection holds, with the other props of its set: one clicked on away from any
  // object or building.
  const selectedProps = here.props
  const selectedProp = selectedProps[0] ?? -1

  // The decor the selection holds: one clicked on away from any object, building, or prop, or
  // every decor inside a selected zone.
  const selectedDecorIds = here.decor
  const selectedDecor = selectedDecorIds[0] ?? -1

  // The selected animal moved by (dx, dy), or the same map if it can't go there.
  const moveAnimal = (dx: number, dy: number) =>
    selectedAnimal !== -1
      ? movePieces(map, { ...NONE, animals: [selectedAnimal] }, dx, dy, sizes)
      : map

  // The zone the selection holds, with everything in it: one clicked on, or a cell it covers.
  const selectedZone = here.zones.length > 0
  const selectedCrop = here.crops.length > 0
  const moveZone = (dx: number, dy: number) =>
    movePieces(map, here, dx, dy, sizes)

  // The selected prop moved by (dx, dy), as a whole, or the same map if it can't go there.
  const moveProp = (dx: number, dy: number) =>
    movePieces(map, { ...NONE, props: selectedProps }, dx, dy, sizes)

  // Select: click an object, a building, a prop, or a piece of decor, then an empty cell to
  // move it there. A building or prop moves as a whole, with the clicked cell landing on the
  // target.
  function select(x: number, y: number) {
    const house = buildingOn(x, y)
    const decor = decorAt(map, x, y, sizes)
    // Anything but a building can move into a pen's yard, where the player walks.
    const intoYard =
      selected !== null &&
      selectedHouse === -1 &&
      house !== -1 &&
      inYard(map.buildings[house], x, y)
    const here =
      objectOn(x, y) !== -1 ||
      animalAt(map, x, y) !== -1 ||
      (house !== -1 && house !== selectedHouse && !intoYard) ||
      (propOn(x, y) !== -1 && !selectedProps.includes(propOn(x, y))) ||
      (decor !== -1 && !selectedDecorIds.includes(decor)) ||
      (selected === null && zoneAt(map, x, y) !== -1)
    const same = selected?.x === x && selected.y === y
    if (selected && !here && !same) {
      const moved =
        selectedZone || selectedCrop
          ? moveZone(x - selected.x, y - selected.y)
          : selectedAnimal !== -1
            ? moveAnimal(x - selected.x, y - selected.y)
            : selectedHouse !== -1
              ? moveBuilding(map, selected, x, y, sizes)
              : selectedProp !== -1
                ? moveProp(x - selected.x, y - selected.y)
                : selectedDecor !== -1
                  ? moveDecor(map, selected, x, y, sizes)
                  : moveObject(map, selected, x, y, sizes)
      if (moved === map) {
        // A blocked move keeps the selection, to try another cell.
        blockedMove(
          pieceAt(map, selected.x, selected.y, sizes),
          x - selected.x,
          y - selected.y,
        )
        return
      }
      edit(moved)
    } else if (here && !same) {
      setSelected({ x, y })
    } else {
      setSelected(null)
    }
  }

  function click(event: MouseEvent, x: number, y: number) {
    boxFrom.current = null
    carryFrom.current = null
    if (stroked.current) {
      stroked.current = false
      return
    }
    setNotice(null)
    if (tool === 'select') {
      if (adds(event)) toggle(x, y)
      else if (!moveGroup(x, y)) select(x, y)
    } else if (tool === 'erase') edit(eraseObject(map, x, y, sizes))
    else if (tool === 'place') place(x, y)
    else if (refuse(map, x, y)) return
    else if (isTileTool(tool))
      edit(paintTile(map, x, y, TILE_TOOLS[tool], twoRow))
    else if (isReshapeTool(tool))
      edit(reshape(map, boxOf({ x, y }, { x, y }), tool, sizes, twoRow).map)
    else if (isGroundTool(tool))
      edit(paintGround(map, x, y, GROUND_TOOLS[tool]))
  }

  // A cell's color while the kit's tiles aren't drawn there, minus the hidden layers.
  function fill(x: number, y: number): string | undefined {
    const tile = map.tiles[y][x]
    const b = buildingOn(x, y)
    const house = map.buildings?.[b]
    const open = !house || inYard(house, x, y)
    const floor = () =>
      hidden.has('ground')
        ? undefined
        : map.ground
          ? GROUND_COLORS[map.ground[y][x]]
          : TILE_COLORS[TILES.floor]
    if (open && tile === TILES.floor)
      return propOn(x, y) !== -1 && !hidden.has('decor') ? PROP_COLOR : floor()
    if (open && tile === VOID) return TILE_COLORS[VOID]
    if (hidden.has('structures')) return floor()
    if (open) return TILE_COLORS[tile]
    return isDoor(house, x, y) ? TILE_COLORS[TILE_TOOLS.door] : HOUSE_COLOR
  }

  function describe({ x, y }: Cell): string {
    const i = objectOn(x, y)
    const o = i === -1 ? null : map.objects[i]
    const obj = o ? ` · ${objectLabel(o.kind, o.variant)}` : ''
    const b = map.buildings?.[buildingOn(x, y)]
    const house = b
      ? ` · ${plain(b.kind)}${isDoor(b, x, y) ? ' door' : ''}`
      : ''
    const a = map.animals?.[animalAt(map, x, y)]
    const animal = a ? ` · ${plain(a.kind)}` : ''
    const p = map.props?.[propOn(x, y)]
    const prop = p ? ` · ${plain(p.kind)}` : ''
    const z = map.zones?.[zoneAt(map, x, y)]
    const zone = z ? ` · in ${plain(z.kind)}` : ''
    const g = map.ground?.[y]?.[x] ?? 0
    const ground = g && map.tiles[y][x] !== VOID ? ` · ${GROUND_NAMES[g]}` : ''
    return `(${x}, ${y}) · ${TILE_NAMES[map.tiles[y][x]]}${ground}${obj}${house}${animal}${prop}${zone}`
  }

  // Says why moving the pieces by (dx, dy) did nothing.
  const blockedMove = (p: Pieces, dx: number, dy: number) =>
    blockedAt('move', blockedCell(map, p, dx, dy, sizes))

  // Says why a move or placement did nothing: `at` is in the way, if known.
  function blockedAt(verb: string, at: Cell | null, on: GameMap = map) {
    if (!at) return say(on, `Can't ${verb} there.`)
    const onMap =
      at.x >= 0 && at.y >= 0 && at.x < map.width && at.y < map.height
    const crop = map.crops?.find((c) => c.x === at.x && c.y === at.y)
    const decor = map.decor?.[decorAt(map, at.x, at.y, sizes)]
    const what = onMap
      ? `${describe(at)}${crop ? ` · ${plain(crop.plant)}` : ''}${decor ? ` · ${plain(decor.kind)}` : ''} is in the way.`
      : 'it would go off the map.'
    say(on, `Can't ${verb} there: ${what}`)
  }

  // The place tool: places the chosen piece with its top-left cell here, a building at `size`
  // or its default. A zone at a size other than its own is laid out at that size first, where
  // its box would fit.
  function place(x: number, y: number, size?: [number, number]) {
    if (!toPlace) return
    const [w, h] = size ?? toPlace.size
    if (
      toPlace.layer === 'zone' &&
      (w !== toPlace.size[0] || h !== toPlace.size[1])
    ) {
      const box = placing(map, zoneBox(toPlace, [w, h]), x, y, sizes)
      const at = box.cells.find((c) => c.blocked)
      if (at) return blockedAt('place', at)
      const on = map
      const kind = toPlace.kind as ZoneKind
      layoutZone(kit, kind, w, h).then(
        (laid) => {
          // Another edit came first: this one would undo it.
          if (current.current !== on) return
          if (!laid)
            return say(
              on,
              `Can't place there: no ${plain(kind)} fits in ${w}×${h}.`,
            )
          const next = placePiece(on, laid, x, y, sizes)
          if (next !== on) return edit(next)
          blockedAt(
            'place',
            placing(on, laid, x, y, sizes).cells.find((c) => c.blocked) ?? null,
            on,
          )
        },
        () =>
          say(
            on,
            `Can't place there: the ${plain(kind)} couldn't be laid out.`,
          ),
      )
      return
    }
    const next = placePiece(map, toPlace, x, y, sizes, size)
    if (next !== map) return edit(next)
    const { cells } = placing(map, toPlace, x, y, sizes, size)
    blockedAt('place', cells.find((c) => c.blocked) ?? null)
  }
  // Why painting, Grow, or Shrink would do nothing on a cell: a notice, or the cell in the way.
  // Null where it does something, or does nothing as the cell is already so.
  function refusal(
    on: GameMap,
    x: number,
    y: number,
    box: Box = boxOf({ x, y }, { x, y }),
  ): string | Cell | null {
    const tile = on.tiles[y][x]
    if (tool === 'door') {
      if (tile === TILES.door) return DOOR_ALREADY
      if (!atEdge(on, x, y)) return DOOR_INSIDE
      if (!doorFits(on, x, y, twoRow)) return DOOR_CORNER
      if (!doorReachable(on, x, y, sizes, blocking)) return DOOR_BLOCKED
      return null
    }
    const opens = isGroundTool(tool) && tile !== TILES.door
    if (opens && tile !== TILES.floor && !inOutline(on, x, y)) return EDGE_PAINT
    if (!isReshapeTool(tool)) return null
    const { blocked } = reshape(on, box, tool, sizes, twoRow)
    if (!blocked) return null
    if (blocked.why === 'piece') return blocked.at
    if (blocked.why === 'door')
      return `Can't ${tool} there: the door at (${blocked.at.x}, ${blocked.at.y}) can't move with the edge.`
    if (blocked.why === 'split') return SPLIT
    if (blocked.why === 'narrow') return NARROW
    return tool === 'grow' ? GROW_SPOT : SHRINK_SPOT
  }

  // Says why painting, Grow, or Shrink does nothing on a cell, if it does nothing; true if so.
  function refuse(on: GameMap, x: number, y: number, box?: Box): boolean {
    const why = refusal(on, x, y, box)
    if (why === null) return false
    if (typeof why === 'string') say(on, why)
    else blockedAt(tool, why, on)
    return true
  }

  // A tile tool or brush paints the hovered cell, with the kit's tiles for it.
  const painting = isTileTool(tool) || isGroundTool(tool) ? tool : null
  const tools = drawn?.drawing.tools
  const paintTiles = (painting && tools?.[painting]) || NO_TILES
  // What painting the cell shows. A door takes the tiles of the side it's on, its opening
  // centered on the cell, down a side wall.
  function paintSprite(at: Cell): Ghost {
    if (tool !== 'door') return { ...at, tiles: paintTiles }
    const side = doorSide(map, at.x, at.y)
    const tiles =
      (side && side !== 'top' && tools?.[`door_${side}`]) || paintTiles
    const half = Math.floor(tiles.length / 2)
    return side === 'left' || side === 'right'
      ? { x: at.x, y: at.y - half, tiles, width: 1 }
      : { x: at.x - half, y: at.y, tiles }
  }
  const placingWith = tool === 'place' && toPlace ? toPlace : null
  // Grow or Shrink with the pointer at `at`, over the box from where a drag began: the map it
  // starts from, the box, and what it would do.
  function reshapeAt(at: Cell) {
    const corner = reshapeFrom.current
    const on = corner ? (base ?? map) : map
    const box = corner
      ? stretchBox(on, corner, at, tool as Reshape, sizes, twoRow)
      : boxOf(at, at)
    return { on, ...reshape(on, box, tool as Reshape, sizes, twoRow) }
  }
  // The cells Grow or Shrink would change, `out` where they'd leave the room; or, red, the
  // pointer's cell and what's in the way.
  function reshaping(at: Cell): PreviewCell[] {
    const { on, map: next, blocked } = reshapeAt(at)
    if (blocked) {
      const { x, y } = blocked.at
      const also = blocked.why === 'piece' || blocked.why === 'door'
      const cells = [{ ...at, blocked: true }]
      if (also && (x !== at.x || y !== at.y))
        cells.push({ x, y, blocked: true })
      return cells
    }
    const cells: PreviewCell[] = []
    next.tiles.forEach((row, y) =>
      row.forEach((tile, x) => {
        if (tile === on.tiles[y][x]) return
        const was = on.tiles[y][x]
        const out =
          tile === TILES.void || (tile === TILES.wall && was !== TILES.void)
        cells.push({ x, y, blocked: false, out })
      }),
    )
    return cells
  }
  // What the status line says while placing a piece, including live size during a drag.
  function placeAction(at: Cell): string {
    if (!placingWith) return ''
    if (!sizeRange(placingWith)) return `place ${about(placingWith)}`
    const from = sizeFrom.current
    if (from && (from.x !== at.x || from.y !== at.y)) {
      const [w, h] = sizedBox(placingWith, from, at).size
      return `place ${placeableLabel(placingWith)} · ${w}×${h} · Esc to cancel`
    }
    return `place ${placeableLabel(placingWith)} · drag to resize`
  }

  // Why Grow or Shrink would do nothing with the pointer at `at`, said in the status line.
  function reshapeWhy(at: Cell): string | null {
    const corner = reshapeFrom.current
    const on = corner ? (base ?? map) : map
    const box = corner
      ? stretchBox(on, corner, at, tool as Reshape, sizes, twoRow)
      : boxOf(at, at)
    const why = refusal(on, at.x, at.y, box)
    if (why === null) return null
    if (typeof why !== 'string')
      return why.x === at.x && why.y === at.y
        ? 'in the way'
        : `${describe(why)} is in the way`
    return why.replace(/^Can't \w+ there: /, '').replace(/\.$/, '')
  }
  // Where the chosen piece would go with the pointer at `at`: a building being dragged spans
  // the drag, at a size it allows. Its sprite shows only at its default size, the one drawn.
  function aimed(at: Cell) {
    if (tool === 'erase') return { cells: erased(at), sprite: null }
    if (!placingWith) {
      if (isReshapeTool(tool)) return { cells: reshaping(at), sprite: null }
      const blocked = refusal(map, at.x, at.y) !== null
      if (!painting) return { cells: [], sprite: null }
      return { cells: [{ ...at, blocked }], sprite: paintSprite(at) }
    }
    const from = sizable(placingWith) ? sizeFrom.current : null
    const box = from
      ? sizedBox(placingWith, from, at)
      : { ...at, size: placingWith.size }
    const drawn =
      box.size[0] === placingWith.size[0] && box.size[1] === placingWith.size[1]
    const shown =
      placingWith.layer === 'zone' && !drawn
        ? zoneBox(placingWith, box.size)
        : placingWith
    const { cells } = placing(map, shown, box.x, box.y, sizes, box.size)
    const sprite = { ...box, tiles: placingWith.tiles, width: box.size[0] }
    return { cells, sprite: drawn ? sprite : null }
  }
  // Ends a drag that sizes a building. A release on the cell it began on is a click, which
  // places it at its default size.
  const endSize = useRef(() => {})
  useLayoutEffect(() => {
    endSize.current = () => {
      const from = sizeFrom.current
      const to = pointed.current
      sizeFrom.current = null
      if (!from || !to || (from.x === to.x && from.y === to.y)) return
      stroked.current = true
      if (!placingWith) return
      const box = sizedBox(placingWith, from, to)
      place(box.x, box.y, box.size)
    }
  })

  // What is selected, together or alone, and its cells, which a drag can carry.
  const chosen =
    held?.pieces ??
    (selected ? pieceAt(map, selected.x, selected.y, sizes) : NONE)
  const chosenCells = held ? groupCells : cellsOfPieces(map, chosen, sizes)

  // The map with the selection moved by (dx, dy), or the same map if it can't go there.
  function moveBy(dx: number, dy: number): GameMap {
    if (held) return movePieces(map, held.pieces, dx, dy, sizes)
    if (!selected) return map
    const x = selected.x + dx
    const y = selected.y + dy
    if (selectedZone || selectedCrop) return moveZone(dx, dy)
    if (selectedAnimal !== -1) return moveAnimal(dx, dy)
    if (selectedHouse !== -1) return moveBuilding(map, selected, x, y, sizes)
    if (selectedProp !== -1) return moveProp(dx, dy)
    if (selectedDecor !== -1) return moveDecor(map, selected, x, y, sizes)
    return moveObject(map, selected, x, y, sizes)
  }

  // Dropping a dragged selection moves it, by where the drag ended from where it began. Esc,
  // or a release off the map or where it began, leaves it.
  useEffect(() => {
    if (!carried) return
    const end = (drops: boolean, clicks: boolean) => {
      const { from, to, moved: left } = carried
      carryFrom.current = null
      setCarry(null)
      // A release seen in the window may be followed by a click, which the drag takes, unless
      // the press never left its cell: then it is a click.
      stroked.current = clicks && (left || !drops)
      if (!drops || !to || (to.x === from.x && to.y === from.y)) return
      const moved = moveBy(to.x - from.x, to.y - from.y)
      if (moved === map)
        return blockedMove(chosen, to.x - from.x, to.y - from.y)
      edit(moved)
    }
    const release = () => end(true, true)
    const key = (e: KeyboardEvent) => e.key === 'Escape' && end(false, true)
    endCarry.current = end
    window.addEventListener('mouseup', release)
    window.addEventListener('keydown', key)
    return () => {
      endCarry.current = null
      window.removeEventListener('mouseup', release)
      window.removeEventListener('keydown', key)
    }
  })

  // What a click with Erase on `at` would remove, over every cell it covers. Nothing on a cell
  // the drag already went over, which the drag doesn't erase again.
  function erasedAt(at: Cell) {
    if (stroking.current && painted.current.has(cellKey(at.x, at.y)))
      return null
    return erasing(map, at.x, at.y, sizes)
  }
  function erased(at: Cell): PreviewCell[] {
    const cells = erasedAt(at)?.cells ?? []
    return cells.map((c) => ({ ...c, blocked: false, erase: true }))
  }
  function eraseAction(at: Cell): string {
    const what = erasedAt(at)
    if (!what) return 'nothing to erase'
    const xs = what.cells.map((c) => c.x)
    const ys = what.cells.map((c) => c.y)
    const w = Math.max(...xs) - Math.min(...xs) + 1
    const h = Math.max(...ys) - Math.min(...ys) + 1
    return `erase ${plain(what.kind)}${w * h > 1 ? ` ${w}×${h}` : ''}`
  }

  // Where a dragged selection would land, outlined red where it can't if it can't move there.
  const ghost = (() => {
    if (!carried?.to) return []
    const dx = carried.to.x - carried.from.x
    const dy = carried.to.y - carried.from.y
    if (dx === 0 && dy === 0) return []
    const fits = moveBy(dx, dy) !== map
    const cells = landing(map, chosen, dx, dy, sizes)
    const anyBlocked = cells.some((c) => c.blocked)
    return cells
      .filter(
        (c) => c.x >= 0 && c.y >= 0 && c.x < map.width && c.y < map.height,
      )
      .map((c) => ({ ...c, blocked: !fits && (c.blocked || !anyBlocked) }))
  })()

  const toolButton = (
    name: Tool,
    content: ReactNode,
    label: string = plain(name),
  ) => (
    <button
      key={name}
      type="button"
      aria-label={label}
      title={TOOL_TIPS[name] ?? label}
      aria-pressed={tool === name}
      onClick={() => chooseTool(name)}
    >
      {content}
    </button>
  )
  // The kit's tiles for a tool, once a drawing has said what they are.
  const kitIcon = (name: string, fallback: ReactNode) => {
    // `?.` too, so a backend from before `tools` existed still gets the fallback.
    const tiles = drawn?.drawing.tools?.[name]
    if (!drawn || !tiles) return fallback
    return (
      <ToolIcon tiles={tiles} drawing={drawn.drawing} fallback={fallback} />
    )
  }

  return (
    <div className="map-editor" ref={root}>
      <div role="toolbar" aria-label="Tools" className="tool-strip">
        {toolButton('select', <PointerIcon />)}
        {toolButton('erase', <EraserIcon />)}
        <button
          type="button"
          aria-label="Undo"
          title={`Undo (${UNDO_KEYS})`}
          aria-keyshortcuts={MAC ? 'Meta+Z' : 'Control+Z'}
          disabled={!canUndo}
          onClick={onUndo}
        >
          <UndoIcon />
        </button>
        <button
          type="button"
          aria-label="Redo"
          title={`Redo (${REDO_KEYS})`}
          aria-keyshortcuts={MAC ? 'Meta+Shift+Z' : 'Control+Shift+Z Control+Y'}
          disabled={!canRedo}
          onClick={onRedo}
        >
          <RedoIcon />
        </button>
        <button
          type="button"
          aria-label="ungroup"
          title="ungroup: will break the zone"
          disabled={!holdsZone(chosen)}
          onClick={() => edit(ungroup(map, chosen))}
        >
          <UngroupIcon />
        </button>
        {toolButton('grow', <GrowIcon />)}
        {toolButton('shrink', <ShrinkIcon />)}
        <span className="tool-gap" aria-hidden />
        {(Object.keys(TILE_TOOLS) as TileTool[]).map((name) =>
          toolButton(
            name,
            kitIcon(
              name,
              <span
                className={`swatch swatch-${name}`}
                style={{ background: TILE_COLORS[TILE_TOOLS[name]] }}
              />,
            ),
          ),
        )}
        {(Object.keys(GROUND_TOOLS) as GroundTool[])
          .filter((name) => drawn?.drawing.tools?.[name])
          .map((name) =>
            toolButton(
              name,
              kitIcon(
                name,
                <span
                  className="swatch"
                  style={{ background: GROUND_COLORS[GROUND_TOOLS[name]] }}
                />,
              ),
            ),
          )}
        <span className="tool-gap" aria-hidden />
        {drawn && placeables.length > 0 && (
          <PlacePicker
            placeables={placeables}
            chosen={toPlace}
            pressed={tool === 'place'}
            drawing={drawn.drawing}
            onChoose={(next) => {
              setToPlace(next)
              chooseTool('place')
            }}
          />
        )}
        <span className="tool-gap" aria-hidden />
        <fieldset className="layer-toggles">
          <legend>Show</legend>
          {TOGGLES.map((toggle) => (
            <label key={toggle}>
              <input
                type="checkbox"
                checked={!hidden.has(toggle)}
                onChange={() =>
                  setHidden((was) => {
                    const next = new Set(was)
                    if (!next.delete(toggle)) next.add(toggle)
                    return next
                  })
                }
              />
              {toggle}
            </label>
          ))}
        </fieldset>
      </div>
      <div className="map-area" ref={area}>
        <div
          ref={frame}
          className="map-frame"
          onMouseDown={(event) => {
            if (event.button === 2 && tool !== 'select') backToSelect(true)
          }}
          onContextMenu={(event) => {
            const ended = menuEnded.current
            menuEnded.current = false
            if (ended || tool !== 'select') {
              event.preventDefault()
              if (!ended) backToSelect(false)
            }
          }}
          style={{
            // A two-row top wall adds rows above the map, so the cells sit `shift` rows down.
            paddingTop: shift * cell,
            // Nor can it be edited, while it can't be seen.
            opacity: ready ? undefined : 0,
            pointerEvents: ready ? undefined : 'none',
          }}
        >
          {shown && (
            <TileCanvas
              drawn={shown}
              hide={hide}
              cell={cell}
              onPainted={showArt}
            />
          )}
          <div
            ref={grid}
            role="grid"
            onMouseLeave={() => {
              setHover.current?.(null)
              setAim.current?.(null)
              pointed.current = null
              last.current = null
              if (carried) setCarry({ ...carried, to: null, moved: true })
            }}
            style={{
              position: 'relative',
              display: 'grid',
              gridTemplateColumns: `repeat(${map.width}, ${cell}px)`,
            }}
          >
            {map.tiles.flatMap((row, y) =>
              row.map((_, x) => {
                const i = objectOn(x, y)
                const isGrab = held?.grab?.x === x && held.grab.y === y
                const isSelected =
                  (selected?.x === x && selected.y === y) ||
                  (selectedHouse !== -1 &&
                    buildingOn(x, y) === selectedHouse) ||
                  (propOn(x, y) !== -1 &&
                    selectedProps.includes(propOn(x, y))) ||
                  groupCells.has(cellKey(x, y)) ||
                  (selectedZone && chosenCells.has(cellKey(x, y)))
                const isShown = highlight?.x === x && highlight.y === y
                const color = needsColor(x, y)
                return (
                  <div
                    key={`${x},${y}`}
                    role="gridcell"
                    aria-label={describe({ x, y })}
                    aria-selected={isSelected}
                    onClick={(event) => click(event, x, y)}
                    onContextMenu={(event) => {
                      if (menuEnded.current || tool !== 'select') return
                      // On a Mac, Control-click opens this menu instead of clicking.
                      if (!event.ctrlKey) return
                      event.preventDefault()
                      click(event, x, y)
                    }}
                    onMouseDown={(event) => press(event, x, y)}
                    onMouseEnter={(event) => {
                      pointed.current = { x, y }
                      setHover.current?.({ x, y })
                      setAim.current?.({ x, y })
                      cross(event, x, y)
                    }}
                    style={{
                      width: cell,
                      height: cell,
                      display: 'grid',
                      placeItems: 'center',
                      background: color ? fill(x, y) : undefined,
                      outline: isSelected
                        ? `${isGrab ? 4 : 2}px solid #2f7de1`
                        : undefined,
                      outlineOffset: isGrab ? -4 : -2,
                      // Inside the cell, so it shows next to a selection outline. A small
                      // cell would be covered by it, so there it goes around the cell.
                      boxShadow: isShown
                        ? cell < SMALL_CELL
                          ? '0 0 0 2px #d64545'
                          : 'inset 0 0 0 3px #d64545'
                        : undefined,
                      // Above its neighbors, so an outline around the cell shows.
                      position: isShown ? 'relative' : undefined,
                      zIndex: isShown ? 1 : undefined,
                    }}
                  >
                    {i !== -1 &&
                      // The kit has a tile for every kind the editor knows.
                      (color || !(map.objects[i].kind in MARKERS)) && (
                        <Marker
                          kind={map.objects[i].kind}
                          size={Math.max(cell - 6, 2)}
                        />
                      )}
                  </div>
                )
              }),
            )}
            {dragBox && (
              <div
                aria-hidden
                className="select-box"
                style={{
                  left: dragBox.x0 * cell,
                  top: dragBox.y0 * cell,
                  width: (dragBox.x1 - dragBox.x0 + 1) * cell,
                  height: (dragBox.y1 - dragBox.y0 + 1) * cell,
                }}
              />
            )}
            {(((placingWith || painting) && drawn) ||
              isReshapeTool(tool) ||
              tool === 'erase') && (
              <PlacePreview
                setAimRef={setAim}
                drawing={drawn?.drawing}
                cell={cell}
                aimed={aimed}
              />
            )}
            {ghost.map(({ x, y, blocked }, i) => (
              <div
                // A crop and its tilled cell land on the same cell.
                key={i}
                aria-hidden
                className={blocked ? 'drag-ghost blocked' : 'drag-ghost'}
                style={{
                  left: x * cell,
                  top: y * cell,
                  width: cell,
                  height: cell,
                }}
              />
            ))}
          </div>
        </div>
      </div>
      <StatusLine
        setHoverRef={setHover}
        describe={describe}
        action={(at) => {
          if (tool === 'erase') return eraseAction(at)
          if (placingWith) return placeAction(at)
          if (tool === 'door') {
            const why = refusal(map, at.x, at.y)
            return typeof why === 'string'
              ? `paint door · ${why.replace(/^Can't put a door there: /, '').replace(/\.$/, '')}`
              : 'paint door'
          }
          if (!isReshapeTool(tool)) return painting && `paint ${painting}`
          const why = reshapeWhy(at)
          return why ? `${tool} · ${why}` : tool
        }}
        size={`${map.width} × ${map.height}`}
      >
        {shownNotice && (
          <p
            key={shownNotice.id}
            role="alert"
            className="editor-notice fades"
            style={{ animationDelay: `${NOTICE_MS - FADE_MS}ms` }}
          >
            {shownNotice.text}
          </p>
        )}
        <div role="group" aria-label="Zoom" className="zoom">
          <button
            type="button"
            aria-label="Zoom out"
            title="Zoom out (Ctrl or Cmd + scroll)"
            onClick={zoomOut}
            disabled={cell <= MIN_CELL}
          >
            −
          </button>
          <label className="zoom-level">
            <input
              ref={zoomField}
              aria-label="Zoom level"
              inputMode="numeric"
              value={zoomDraft ?? String(percent)}
              onFocus={(e) => e.currentTarget.select()}
              onChange={(e) => setZoomDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') zoomToPercent(e.currentTarget.value)
                if (e.key === 'Escape') setZoomDraft(null)
              }}
              onBlur={(e) => {
                if (zoomDraft !== null) zoomToPercent(e.currentTarget.value)
              }}
            />
            %
          </label>
          <button
            type="button"
            aria-label="Zoom in"
            title="Zoom in (Ctrl or Cmd + scroll)"
            onClick={zoomIn}
            disabled={cell >= MAX_CELL}
          >
            +
          </button>
          <button type="button" title="Show the whole map" onClick={fit}>
            Fit
          </button>
        </div>
      </StatusLine>
    </div>
  )
}

// A load that takes longer than this counts as failed, so a stalled request is tried again.
const SHEET_TIMEOUT_MS = 10_000

// One load of the sheet, shared by every redraw, even while it is still loading. A load that
// fails or times out is dropped, so the next redraw tries again.
let sheet: Promise<HTMLImageElement> | null = null
let sheetImage: HTMLImageElement | null = null
function loadSheet(): Promise<HTMLImageElement> {
  sheet ??= new Promise<HTMLImageElement>((resolve, reject) => {
    const image = new Image()
    const fail = () => reject(new Error('The tile sheet did not load.'))
    const timer = setTimeout(fail, SHEET_TIMEOUT_MS)
    image.onload = () => {
      clearTimeout(timer)
      sheetImage = image
      resolve(image)
    }
    image.onerror = () => {
      clearTimeout(timer)
      fail()
    }
    image.src = TILESHEET_URL
  }).catch((error: unknown) => {
    sheet = null
    sheetImage = null
    throw error
  })
  return sheet
}

// The kit's tiles, drawn at the sheet's own size and scaled up without smoothing. Tells the
// editor which drawing it painted, or null if it couldn't, so the editor can color the cells
// that changed since then. Pieces drawn beside a changed cell, like a door's ends, still show
// the old tiles until the next paint.
function TileCanvas({
  drawn,
  hide,
  cell,
  onPainted,
}: {
  drawn: Drawn
  hide: Layers
  cell: number
  onPainted: (shown: Drawn | null) => void
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const { drawing } = drawn
  useLayoutEffect(() => {
    const paint = (image: HTMLImageElement) => {
      const context = canvas.current?.getContext('2d')
      if (!context) return onPainted(null)
      const size = drawing.tile_size
      context.imageSmoothingEnabled = false
      context.clearRect(0, 0, drawing.width * size, drawing.height * size)
      for (const { sx, sy, dx, dy } of sprites(drawing, hide))
        context.drawImage(image, sx, sy, size, size, dx, dy, size, size)
      onPainted(drawn)
    }
    if (sheetImage) {
      paint(sheetImage)
      return
    }
    let current = true
    loadSheet().then(
      (image) => current && paint(image),
      () => current && onPainted(null),
    )
    return () => {
      current = false
    }
  }, [drawn, drawing, hide, onPainted])
  return (
    <canvas
      ref={canvas}
      aria-hidden
      width={drawing.width * drawing.tile_size}
      height={drawing.height * drawing.tile_size}
      style={{
        position: 'absolute',
        top: 0,
        left: 0,
        width: drawing.width * cell,
        height: drawing.height * cell,
        imageRendering: 'pixelated',
      }}
    />
  )
}

// A tool's look in the kit: its tiles side by side, at the sheet's size scaled up. Shows
// `fallback` until they are drawn, or if they can't be.
function ToolIcon({
  tiles,
  drawing,
  fallback,
  width = tiles.length,
  tile = ICON,
}: {
  tiles: number[]
  drawing: Drawing
  fallback: ReactNode
  // Tiles per row, left to right and then top to bottom. One row unless given.
  width?: number
  // On-screen size of each tile.
  tile?: number
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [painted, setPainted] = useState(false)
  const size = drawing.tile_size
  const { columns } = drawing
  const height = Math.ceil(tiles.length / width)
  useEffect(() => {
    let current = true
    loadSheet().then(
      (image) => {
        const context = canvas.current?.getContext('2d')
        if (!current || !context) return
        context.imageSmoothingEnabled = false
        context.clearRect(0, 0, width * size, height * size)
        tiles.forEach((id, i) =>
          context.drawImage(
            image,
            (id % columns) * size,
            Math.floor(id / columns) * size,
            size,
            size,
            (i % width) * size,
            Math.floor(i / width) * size,
            size,
            size,
          ),
        )
        setPainted(true)
      },
      () => {},
    )
    return () => {
      current = false
    }
  }, [tiles, size, columns, width, height])
  return (
    <>
      <canvas
        ref={canvas}
        aria-hidden
        width={width * size}
        height={height * size}
        style={{
          display: painted ? 'block' : 'none',
          width: width * tile,
          height: height * tile,
          imageRendering: 'pixelated',
        }}
      />
      {!painted && fallback}
    </>
  )
}

const TOOL_TIPS: Partial<Record<Tool, string>> = {
  grow: 'Grow - drag to expand map',
  shrink: 'Shrink - drag to shrink map',
  door: 'Door - install on wall',
}

// A piece's name and its size if it covers more than one cell.
function about(d: Placeable): string {
  const [w, h] = d.size
  const size = w * h > 1 ? ` · ${w}×${h}` : ''
  return `${placeableLabel(d)}${size}`
}

function sizeRange(d: Placeable): string | null {
  if (!sizable(d)) return null
  const [minW, minH] = d.smallest ?? d.size
  const [maxW, maxH] = d.largest ?? d.size
  if (minW === maxW && minH === maxH) return null
  return `${minW}×${minH}-${maxW}×${maxH}`
}

function placeTip(d: Placeable): string {
  const range = sizeRange(d)
  return range ? `${placeableLabel(d)} · drag to resize (${range})` : about(d)
}

// A piece's tiles as it stands on the map, scaled to fit a `box` pixels square.
function PieceIcon({
  piece: d,
  drawing,
  box,
}: {
  piece: Placeable
  drawing: Drawing
  box: number
}) {
  const [w, h] = d.size
  const tile = Math.floor(box / Math.max(w, h))
  return (
    <ToolIcon
      tiles={d.tiles}
      drawing={drawing}
      width={w}
      tile={tile}
      fallback={
        d.kind in MARKERS ? (
          <Marker kind={d.kind} size={box - 2} />
        ) : (
          <ArmchairIcon />
        )
      }
    />
  )
}

// The place tool's button, showing the chosen piece, and its panel of everything the kit can
// place, in sections (see section) and searchable by name. Choosing one picks the tool.
function PlacePicker({
  placeables,
  chosen,
  pressed,
  drawing,
  onChoose,
}: {
  placeables: Placeable[]
  chosen: Placeable | null
  pressed: boolean
  drawing: Drawing
  onChoose: (d: Placeable) => void
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const root = useRef<HTMLSpanElement>(null)
  // A press outside, or Esc, closes it. A press on the map only closes it: the map doesn't see
  // that press or its click, so it doesn't place what was chosen before.
  useEffect(() => {
    if (!open) return
    const swallow = (e: Event) => e.stopPropagation()
    const release = () =>
      setTimeout(() => window.removeEventListener('click', swallow, true))
    const away = (e: globalThis.MouseEvent) => {
      const target = e.target as Element
      if (root.current?.contains(target)) return
      setOpen(false)
      if (!target.closest?.('[role="grid"]')) return
      e.stopPropagation()
      window.addEventListener('click', swallow, true)
      window.addEventListener('mouseup', release, { capture: true, once: true })
    }
    const key = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    window.addEventListener('mousedown', away, true)
    window.addEventListener('keydown', key)
    return () => {
      window.removeEventListener('mousedown', away, true)
      window.removeEventListener('keydown', key)
    }
  }, [open])
  // The panel is fixed to the window, so the editor's columns can't clip it. It hangs below the
  // button, right-aligned to it, and is kept on screen as the window resizes or scrolls: on a
  // narrow screen, where the button is near the left, it moves right to fit.
  const panel = useRef<HTMLDivElement>(null)
  const [place, setPlace] = useState<CSSProperties>({})
  useLayoutEffect(() => {
    if (!open) return
    const follow = () => {
      const at = root.current?.getBoundingClientRect()
      if (!at) return
      const top = at.bottom + 6
      const width = panel.current?.offsetWidth ?? 0
      setPlace({
        top,
        right: Math.max(
          8,
          Math.min(window.innerWidth - at.right, window.innerWidth - width - 8),
        ),
        maxHeight: Math.max(160, window.innerHeight - top - 8),
      })
    }
    follow()
    window.addEventListener('resize', follow)
    window.addEventListener('scroll', follow, true)
    return () => {
      window.removeEventListener('resize', follow)
      window.removeEventListener('scroll', follow, true)
    }
  }, [open])
  const words = query.trim().toLowerCase()
  const groups = new Map<string, Placeable[]>()
  for (const d of placeables)
    if (placeableLabel(d).toLowerCase().includes(words))
      groups.set(section(d), [...(groups.get(section(d)) ?? []), d])
  return (
    <span className="decoration-picker" ref={root}>
      <button
        type="button"
        aria-label="place"
        title={chosen ? `Place: ${placeTip(chosen)}` : 'Place'}
        aria-pressed={pressed}
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen(!open)}
      >
        <span className="decoration-button">
          {chosen ? (
            <PieceIcon piece={chosen} drawing={drawing} box={ICON} />
          ) : (
            <ArmchairIcon />
          )}
          <span aria-hidden className="caret">
            ▾
          </span>
        </span>
      </button>
      {open && (
        <div
          ref={panel}
          role="dialog"
          aria-label="Place"
          className="decoration-panel"
          style={place}
        >
          <input
            type="search"
            aria-label="Search"
            placeholder="Search…"
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {groups.size === 0 && <p className="decoration-none">No matches.</p>}
          {[...groups].map(([title, list]) => {
            return (
              <section key={title} aria-label={title}>
                <h4>
                  {title} · {list.length}
                </h4>
                <div className="decoration-grid">
                  {list.map((d) => (
                    <button
                      key={`${d.layer}:${d.kind}:${d.variant ?? ''}`}
                      type="button"
                      aria-label={placeableLabel(d)}
                      title={placeTip(d)}
                      aria-pressed={samePiece(d, chosen)}
                      onClick={() => {
                        onChoose(d)
                        setOpen(false)
                      }}
                    >
                      <span className="decoration-sprite">
                        <PieceIcon
                          piece={d}
                          drawing={drawing}
                          box={PICKER_ICON}
                        />
                      </span>
                      <span>{placeableLabel(d)}</span>
                      {d.size[0] * d.size[1] > 1 && (
                        <span className="decoration-size">
                          {d.size[0]}×{d.size[1]}
                        </span>
                      )}
                    </button>
                  ))}
                </div>
              </section>
            )
          })}
        </div>
      )}
    </span>
  )
}

// What a click on the hovered cell would place or paint: its tiles, see-through, over the
// cells it would cover, outlined red if it can't go there. It owns the hovered cell, as the
// status line does, so hovering doesn't redraw the grid.
function PlacePreview({
  setAimRef,
  drawing,
  cell,
  aimed,
}: {
  setAimRef: Ref<SetHover>
  drawing: Drawing | undefined
  cell: number
  aimed: (at: Cell) => {
    cells: PreviewCell[]
    sprite: Ghost | null
  }
}) {
  const [aim, setAim] = useState<Cell | null>(null)
  useImperativeHandle(setAimRef, () => setAim, [])
  if (!aim) return null
  const { cells: all, sprite } = aimed(aim)
  const blocked = all.some((c) => c.blocked)
  // A zone's cells and the things on them can cover the same cell: each shows once.
  const covered = [
    ...new Map(all.map((c) => [cellKey(c.x, c.y), c] as const)).values(),
  ]
  return (
    <>
      {sprite && drawing && (
        <div
          aria-hidden
          className="place-sprite"
          style={{ left: sprite.x * cell, top: sprite.y * cell }}
        >
          <ToolIcon
            tiles={sprite.tiles}
            drawing={drawing}
            width={sprite.width}
            tile={cell}
            fallback={null}
          />
        </div>
      )}
      {covered.map(({ x, y, out, erase }) => (
        <div
          key={cellKey(x, y)}
          aria-hidden
          className={
            blocked
              ? 'drag-ghost blocked'
              : erase
                ? 'drag-ghost erase'
                : out
                  ? 'drag-ghost out'
                  : 'drag-ghost'
          }
          style={{ left: x * cell, top: y * cell, width: cell, height: cell }}
        />
      ))}
    </>
  )
}

const NO_TILES: number[] = []
// A cell a preview covers: red if what it previews can't go there, dark if it goes outside,
// and dimmed if Erase would clear it.
type PreviewCell = Cell & { blocked: boolean; out?: boolean; erase?: boolean }
// Tiles a preview shows, from its top-left cell, `width` to a row, or one row.
type Ghost = Cell & { tiles: number[]; width?: number }
const DOOR_INSIDE =
  "Can't put a door there: a door goes on the map's edge, where it leads out."
const DOOR_CORNER =
  "Can't put a door there: a door goes on a straight run of wall, away from corners and other doors."
const DOOR_ALREADY = "Can't put a door there: there's already a door here."
const DOOR_BLOCKED = "Can't put a door there: the player can't reach it."
const EDGE_PAINT =
  "Can't paint there: the map's edge stays wall. Grow or Shrink moves it."
const GROW_SPOT =
  "Can't grow there: Grow takes in cells next to the room, inside the map's rectangle."
const SHRINK_SPOT = "Can't shrink there: Shrink takes floor out of the room."
const NARROW =
  "Can't shrink there: Shrink cuts a straight edge 3 cells wide or more, so the wall stays one cell thick."
const SPLIT = "Can't shrink there: the room would be cut in two, or gone."

// The hovered cell's position and contents, the map size, and the zoom controls.
function StatusLine({
  setHoverRef,
  describe,
  action,
  size,
  children,
}: {
  setHoverRef: Ref<SetHover>
  describe: (cell: Cell) => string
  // What a click on the hovered cell would do, said after it.
  action: (cell: Cell) => string | null
  size: string
  children: ReactNode
}) {
  const [hover, setHover] = useState<Cell | null>(null)
  useImperativeHandle(setHoverRef, () => setHover, [])
  const text = hover
    ? [describe(hover), action(hover)].filter(Boolean).join(' · ')
    : 'Hover a cell'
  return (
    <div className="status-strip">
      <p role="status">
        <span title={text}>{text}</span>
        <span>{size}</span>
      </p>
      {children}
    </div>
  )
}

// A round marker with a short label. Kinds the editor doesn't know show as "?".
function Marker({ kind, size }: { kind: string; size: number }) {
  const marker = MARKERS[kind as ObjectKind] ?? { label: '?', color: '#000' }
  return (
    <span
      aria-hidden
      style={{
        width: size,
        height: size,
        borderRadius: '50%',
        background: marker.color,
        color: '#fff',
        fontSize: size / 2,
        display: 'grid',
        placeItems: 'center',
        pointerEvents: 'none',
      }}
    >
      {size >= 14 && marker.label}
    </span>
  )
}
