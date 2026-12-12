export interface VisionObservation {
  id:string
  kind:'camera'|'window'
}

export function stopObservationLabel(kind:VisionObservation['kind']):string {
  return kind==='camera' ? '停止摄像头采集' : '停止窗口采集'
}
