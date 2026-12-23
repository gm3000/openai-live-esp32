const picker = document.querySelector<HTMLSelectElement>('#route')!
const detail = document.querySelector<HTMLElement>('#route-detail')!
const badge = document.querySelector<HTMLElement>('#route-badge')!
try { if (localStorage.getItem('mobile-route') === 'relay') picker.value = 'relay' } catch {}
export const relayMode = () => picker.value === 'relay'

export function routeStatus(active = false, message = '') {
  picker.disabled = active
  badge.textContent = relayMode() ? '中继' : '直连'
  detail.textContent = message || (relayMode() ?
    '仅通过家中的 Mac mini 转发。连接失败时不会自动直连。' :
    '浏览器直接连接 OpenAI，使用这台设备的网络。')
}
picker.onchange = () => {
  try { localStorage.setItem('mobile-route', picker.value) } catch {}
  routeStatus()
}
routeStatus()

export async function selectedRoute(pc: RTCPeerConnection) {
  const stats = await pc.getStats()
  let pair: RTCIceCandidatePairStats | undefined
  stats.forEach(item => {
    if (item.type === 'transport' && item.selectedCandidatePairId)
      pair = stats.get(item.selectedCandidatePairId)
  })
  if (!pair) stats.forEach(item => {
    if (item.type === 'candidate-pair' && item.state === 'succeeded' && item.nominated) pair = item
  })
  return pair ? stats.get(pair.localCandidateId)?.candidateType : undefined
}

export async function reportRoute(pc: RTCPeerConnection, signal: AbortSignal) {
  try {
    const type = await selectedRoute(pc)
    if (signal.aborted) return
    // A NAT mapping discovered during ICE checks can be reported as prflx even with relay-only ICE.
    const onlyRelay = pc.getConfiguration().iceTransportPolicy === 'relay'
    const viaTurn = type === 'relay' || (type === 'prflx' && onlyRelay && hasRelay(pc.localDescription?.sdp ?? ''))
    const path = viaTurn ? 'Mac mini 中继' : type && !onlyRelay ? '浏览器直连' : '浏览器未报告路径'
    routeStatus(true, '实际连接 · ' + path + '。挂断后可切换。')
  } catch { /* Older Safari versions may omit ICE statistics. */ }
}

export function hasRelay(sdp: string) {
  return sdp.split(/\r?\n/).some(line => /^a=candidate:.*\styp relay(\s|$)/.test(line))
}

export async function waitForCandidates(pc: RTCPeerConnection, relay: boolean, signal: AbortSignal) {
  if (signal.aborted || pc.iceGatheringState === 'complete') return
  await new Promise<void>(resolve => {
    let grace: number | undefined
    const deadline = window.setTimeout(done, relay ? 6500 : 2000)
    function done() {
      clearTimeout(deadline)
      clearTimeout(grace)
      signal.removeEventListener('abort', done)
      pc.removeEventListener('icecandidate', check)
      pc.removeEventListener('icegatheringstatechange', check)
      resolve()
    }
    function check() {
      if (pc.iceGatheringState === 'complete') return done()
      // Allow the bundled data channel to gather alongside audio without waiting for unrelated interfaces.
      if (relay && grace === undefined && hasRelay(pc.localDescription?.sdp ?? ''))
        grace = window.setTimeout(done, 350)
    }
    signal.addEventListener('abort', done)
    pc.addEventListener('icecandidate', check)
    pc.addEventListener('icegatheringstatechange', check)
    check()
  })
}

// Keep only the current page's latest snapshot. Do not transmit stats or candidate addresses.
export function monitorAudio(pc: RTCPeerConnection, signal: AbortSignal) {
  const panel = document.querySelector<HTMLElement>('#quality')!
  const mode = relayMode() ? '中继' : '直连'
  let timer: number | undefined
  let peak = 0
  let snapshot = ''
  function render() {
    panel.hidden = !snapshot
    panel.textContent = (signal.aborted ? '上次通话' : '本次通话') + ' · ' + mode + ' · ' + snapshot
  }
  render()
  signal.addEventListener('abort', () => { clearTimeout(timer); render() }, {once:true})
  async function read() {
    try {
      const stats = await pc.getStats()
      if (signal.aborted) return
      const fields: string[] = []
      stats.forEach(r => {
        if (r.type !== 'inbound-rtp' || (r.kind ?? r.mediaType) !== 'audio') return
        const lost = Math.max(0, r.packetsLost)
        const total = r.packetsReceived + lost
        if (total > 0) fields.push('下行丢包 ' + (100 * lost / total).toFixed(1) + '%')
        if (Number.isFinite(r.jitter)) {
          peak = Math.max(peak, Math.round(r.jitter * 1000))
          fields.push('采样最高抖动 ' + peak + ' ms')
        }
        if (Number.isFinite(r.concealmentEvents)) fields.push('音频补偿 ' + r.concealmentEvents + ' 次')
      })
      snapshot = fields.join(' · ') || '暂无音频统计'
      render()
    } catch { /* WebRTC statistics are optional on older browsers. */ }
    if (!signal.aborted) timer = window.setTimeout(read, 2000)
  }
  void read()
}
