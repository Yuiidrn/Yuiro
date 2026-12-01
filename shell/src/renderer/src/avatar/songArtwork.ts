export const SONG_ALBUM_COVERS = 'yuiro-song-album-covers-v1'
export const SONG_LIST_X = 'yuiro-song-list-x'
export const SONG_LIST_Y = 'yuiro-song-list-y'

export function safeSongCover(value: unknown): string {
  return typeof value === 'string' && value.length <= 22_000 &&
    /^data:image\/jpeg;base64,[A-Za-z0-9+/]+={0,2}$/.test(value) ? value : ''
}

export async function encodeSongCover(file: File): Promise<string> {
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 8 * 1024 * 1024)
    throw new Error('请选择 8 MiB 以内的 PNG、JPEG 或 WebP 图片')
  const bitmap = await createImageBitmap(file)
  try {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 144
    const context = canvas.getContext('2d')!
    const side = Math.min(bitmap.width, bitmap.height)
    context.fillStyle = '#f6f2e7'
    context.fillRect(0, 0, 144, 144)
    context.drawImage(bitmap, (bitmap.width-side)/2, (bitmap.height-side)/2, side, side, 0, 0, 144, 144)
    for (const quality of [.8, .65, .45]) {
      const cover = safeSongCover(canvas.toDataURL('image/jpeg', quality))
      if (cover) return cover
    }
    throw new Error('封面图片压缩失败')
  } finally {
    bitmap.close()
  }
}
