import type { ResultCardItem } from '../composables/useResultCardPref'

export function songCandidates(items: ResultCardItem[]): ResultCardItem[] {
  const seen = new Set<string>()
  return items.filter(item => {
    const id = String(item?.song_id ?? '')
    if (!/^[1-9]\d{0,19}$/.test(id) || seen.has(id)) return false
    seen.add(id)
    return true
  })
}

export function queueTarget(items: ResultCardItem[], current: string | undefined,
  action: 'previous' | 'next' | 'shuffle'): ResultCardItem | undefined {
  const songs = songCandidates(items)
  const index = songs.findIndex(item => String(item.song_id) === current)
  if (action === 'shuffle') {
    const options = songs.filter((_, i) => i !== index)
    return options[Math.floor(Math.random() * options.length)]
  }
  return songs[action === 'next' ? index + 1 : index - 1]
}

export function autoplayCandidate(items: ResultCardItem[], keyword: string, mode: string): ResultCardItem | undefined {
  if (mode !== 'exact' && mode !== 'ranked') return
  const normalize = (value: string) => value.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '')
  const query = normalize(keyword)
  if (!query) return
  const songs = songCandidates(items).filter(item => item.source === 'netease_client_ui')
  const matches = songs.filter(item => {
    const title = normalize(String(item.name ?? ''))
    if (!title) return false
    const artists = String(item.artist ?? '').split('/').map(normalize).filter(Boolean)
    return title === query || artists.some(artist => title + artist === query || artist + title === query)
  })
  if (matches.length === 1) return matches[0]
  if (mode === 'ranked') return matches[0] ?? songs[0]
}
