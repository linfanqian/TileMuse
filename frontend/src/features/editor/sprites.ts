// Where each tile of a drawing comes from on the sheet, and where it goes, in sheet pixels.
import type { Drawing, GameMap, Placeable, Prop } from '../../api/client'

export type Sprite = { sx: number; sy: number; dx: number; dy: number }
// Layers to leave out. Objects are always drawn.
export type Layers = Partial<
  Record<'floor' | 'decor' | 'scenery' | 'walls', boolean>
>

// Floor first, then decor, scenery, walls, and objects, so later layers draw on top.
export function sprites(drawing: Drawing, hide: Layers = {}): Sprite[] {
  const { tile_size: size, columns } = drawing
  const at = (tile: number, x: number, y: number): Sprite => ({
    sx: (tile % columns) * size,
    sy: Math.floor(tile / columns) * size,
    dx: x * size,
    dy: y * size,
  })
  const layer = (rows: (number | null)[][], name: keyof Layers) =>
    hide[name]
      ? []
      : rows.flatMap((row, y) =>
          row.flatMap((tile, x) => (tile === null ? [] : [at(tile, x, y)])),
        )
  return [
    ...layer(drawing.floor, 'floor'),
    ...layer(drawing.decor, 'decor'),
    ...layer(drawing.scenery, 'scenery'),
    ...layer(drawing.walls, 'walls'),
    ...drawing.objects.flatMap((o) =>
      o.tile === null ? [] : [at(o.tile, o.x, o.y)],
    ),
  ]
}

// Projects object and prop edits onto the last authoritative drawing while `/api/draw` is in
// flight, using the kit's placeables and already-drawn tiles so moves/placements don't flash
// solid fallback cells or circle markers.
export function projectDrawing<T extends { map: GameMap; drawing: Drawing }>(
  drawn: T,
  map: GameMap,
): T {
  if (drawn.map === map) return drawn
  if (drawn.map.width !== map.width || drawn.map.height !== map.height)
    return drawn

  const { drawing } = drawn
  const shift = drawing.shift ?? 0
  const placeables = drawing.placeables ?? []
  let nextMap = drawn.map
  let nextDrawing = drawing
  let changed = false

  if (map.objects !== drawn.map.objects) {
    const prevByPos = new Map<string, number>()
    const prevNullKinds = new Set<string>()
    for (const o of drawing.objects) {
      if (o.tile === null) prevNullKinds.add(o.kind)
      else prevByPos.set(`${o.kind}:${o.x}:${o.y - shift}`, o.tile)
    }
    const resolveObjectTile = (
      obj: GameMap['objects'][number],
      index: number,
    ): number | undefined => {
      if (obj.variant) {
        const exact = placeables.find(
          (p) =>
            p.layer === 'object' &&
            p.kind === obj.kind &&
            p.variant === obj.variant,
        )
        if (exact?.tiles[0] != null) return exact.tiles[0]
      } else {
        const single = placeables.find(
          (p) => p.layer === 'object' && p.kind === obj.kind && !p.variant,
        )
        if (single?.tiles[0] != null) return single.tiles[0]
      }
      const prevAtIndex = drawn.map.objects[index]
      const prevDrawn = drawing.objects[index]
      if (
        prevAtIndex?.kind === obj.kind &&
        (prevAtIndex.variant ?? null) === (obj.variant ?? null) &&
        prevDrawn?.tile != null
      ) {
        return prevDrawn.tile
      }
      const byPos = prevByPos.get(`${obj.kind}:${obj.x}:${obj.y}`)
      if (byPos !== undefined) return byPos
      const fallback = placeables.find(
        (p) => p.layer === 'object' && p.kind === obj.kind,
      )
      return fallback?.tiles[0]
    }

    let allResolved = true
    const projectedObjects = map.objects.map((obj, index) => {
      const tile = resolveObjectTile(obj, index)
      if (tile === undefined) {
        if (!prevNullKinds.has(obj.kind)) allResolved = false
        return { kind: obj.kind, x: obj.x, y: obj.y + shift, tile: null }
      }
      return { kind: obj.kind, x: obj.x, y: obj.y + shift, tile }
    })
    if (allResolved) {
      nextMap = { ...nextMap, objects: map.objects }
      nextDrawing = { ...nextDrawing, objects: projectedObjects }
      changed = true

      // Keep decor visibility in `scenery` aligned with `shown_decor` when objects cover or
      // uncover decor cells.
      const decorList = map.decor ?? []
      if (decorList.length > 0) {
        const oldObjCells = new Set(
          drawn.map.objects.map((o) => `${o.x},${o.y}`),
        )
        const newObjCells = new Set(map.objects.map((o) => `${o.x},${o.y}`))
        const affected = decorList.filter(
          (d) =>
            oldObjCells.has(`${d.x},${d.y}`) !==
            newObjCells.has(`${d.x},${d.y}`),
        )
        if (affected.length > 0) {
          const scenery = nextDrawing.scenery.map((row) => [...row])
          for (const d of affected) {
            const row = scenery[d.y + shift]
            if (!row || d.x < 0 || d.x >= row.length) continue
            if (newObjCells.has(`${d.x},${d.y}`)) {
              row[d.x] = null
            } else {
              const pl = placeables.find(
                (p) => p.layer === 'decor' && p.kind === d.kind,
              )
              if (pl?.tiles[0] != null) row[d.x] = pl.tiles[0]
            }
          }
          nextDrawing = { ...nextDrawing, scenery }
        }
      }
    }
  }

  const oldProps = drawn.map.props ?? []
  const newProps = map.props ?? []
  const propsDiffer =
    oldProps.length !== newProps.length ||
    oldProps.some(
      (p, i) =>
        p.kind !== newProps[i].kind ||
        p.x !== newProps[i].x ||
        p.y !== newProps[i].y,
    )
  if (propsDiffer) {
    const propKey = (p: Prop) => `${p.kind}:${p.x}:${p.y}`
    const oldKeys = new Set(oldProps.map(propKey))
    const newKeys = new Set(newProps.map(propKey))
    const removed = oldProps.filter((p) => !newKeys.has(propKey(p)))
    const added = newProps.filter((p) => !oldKeys.has(propKey(p)))
    const propPlaceables = new Map<string, Placeable>()
    for (const p of placeables) {
      if (p.layer === 'prop' && !propPlaceables.has(p.kind)) {
        propPlaceables.set(p.kind, p)
      }
    }
    const canPlaceAll = added.every((p) => {
      const pl = propPlaceables.get(p.kind)
      return pl != null && pl.tiles.length === pl.size[0] * pl.size[1]
    })
    if (canPlaceAll) {
      const propSizes = drawing.prop_sizes ?? {}
      const scenery = nextDrawing.scenery.map((row) => [...row])
      for (const p of removed) {
        const [w, h] = propSizes[p.kind] ?? [1, 1]
        for (let dy = 0; dy < h; dy += 1) {
          const row = scenery[p.y + shift + dy]
          if (!row) continue
          for (let dx = 0; dx < w; dx += 1) {
            if (p.x + dx >= 0 && p.x + dx < row.length) row[p.x + dx] = null
          }
        }
      }
      for (const p of added) {
        const pl = propPlaceables.get(p.kind)!
        const [w, h] = pl.size
        for (let dy = 0; dy < h; dy += 1) {
          const row = scenery[p.y + shift + dy]
          if (!row) continue
          for (let dx = 0; dx < w; dx += 1) {
            if (p.x + dx >= 0 && p.x + dx < row.length)
              row[p.x + dx] = pl.tiles[dy * w + dx]
          }
        }
      }
      nextMap = { ...nextMap, props: map.props }
      nextDrawing = { ...nextDrawing, scenery }
      changed = true
    }
  }

  return changed ? { ...drawn, map: nextMap, drawing: nextDrawing } : drawn
}
