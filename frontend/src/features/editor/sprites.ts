// Where each tile of a drawing comes from on the sheet, and where it goes, in sheet pixels.
import type { Drawing } from '../../api/client'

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
