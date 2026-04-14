import { useState, useEffect, useRef, useCallback, useMemo } from "react"
import JarvisParticles from "./JarvisParticles"

const WS_URL   = `ws://${window.location.host}/ws`
const IS_MOBILE = /iPhone|iPad|Android/i.test(navigator.userAgent) || window.innerWidth < 768

// ══════════════════════════════════════════════════════════════════════════════
//  SPEECH OUTPUT — uses backend /api/speak which calls macOS `say`
// ══════════════════════════════════════════════════════════════════════════════
function speak(text) {
  const clean = (text || "")
    .replace(/```[\s\S]*?```/g, "")
    .replace(/[#*`_~>\-\u2022]/g, "")
    .replace(/\n+/g, " ")
    .trim()
  if (!clean) return
  // Fire and forget — backend handles the speaking via macOS `say`
  fetch("/api/speak", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: clean }),
  }).catch(() => {})
}

// ══════════════════════════════════════════════════════════════════════════════
//  SPEECH INPUT — continuous mode with silence detection
//  Listens continuously, collects words, sends when user pauses for 1.5s.
//  Heartbeat restarts if Chrome kills the session.
// ══════════════════════════════════════════════════════════════════════════════
function useVoiceInput({ onFinal, onSleep, onWake }) {
  const aliveRef     = useRef(true)
  const sleepingRef  = useRef(false)
  const activeRef    = useRef(false)
  const recRef       = useRef(null)
  const bufferRef    = useRef("")      // accumulates words across chunks
  const silenceTimer = useRef(null)    // fires after 1.5s of silence
  const onFinalRef   = useRef(onFinal)
  const onSleepRef   = useRef(onSleep)
  const onWakeRef    = useRef(onWake)
  const [active, setActive]    = useState(false)
  const [interim, setInterim]  = useState("")
  const [sleeping, setSleeping] = useState(false)
  const supported = !!(window.SpeechRecognition || window.webkitSpeechRecognition)

  useEffect(() => { onFinalRef.current = onFinal }, [onFinal])
  useEffect(() => { onSleepRef.current = onSleep }, [onSleep])
  useEffect(() => { onWakeRef.current = onWake }, [onWake])

  // Send whatever is in the buffer
  const flushBuffer = useCallback(() => {
    const text = bufferRef.current.trim()
    bufferRef.current = ""
    setInterim("")
    clearTimeout(silenceTimer.current)
    if (!text) return
    const lower = text.toLowerCase()
    if (/^(stop|jarvis stop|go to sleep|sleep|shut up|quiet)$/.test(lower)) {
      goToSleep()
      return
    }
    onFinalRef.current(text)
  }, [])

  const startListening = useCallback(() => {
    if (!aliveRef.current || sleepingRef.current) return
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SR) return

    if (recRef.current) {
      try { recRef.current.onend = null; recRef.current.onerror = null; recRef.current.abort() } catch(e) {}
    }

    const r = new SR()
    r.lang = "en-IN"
    r.continuous = true          // continuous — captures full sentences
    r.interimResults = true
    r.maxAlternatives = 1

    r.onstart = () => { activeRef.current = true; setActive(true) }

    r.onend = () => {
      activeRef.current = false
      recRef.current = null
      setActive(false)
      // Flush any remaining buffer
      if (bufferRef.current.trim()) flushBuffer()
      // Restart
      if (aliveRef.current && !sleepingRef.current) {
        setTimeout(startListening, 150)
      }
    }

    r.onerror = () => { activeRef.current = false }

    r.onresult = (e) => {
      let finalText = ""
      let interimText = ""
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const transcript = e.results[i][0].transcript
        if (e.results[i].isFinal) {
          finalText += transcript
        } else {
          interimText += transcript
        }
      }

      // Show interim words as they come
      if (interimText) {
        setInterim(bufferRef.current + interimText)
      }

      // Accumulate final chunks into buffer
      if (finalText.trim()) {
        bufferRef.current += " " + finalText.trim()
        setInterim(bufferRef.current.trim())

        // Reset silence timer — wait 1.5s of no new words before sending
        clearTimeout(silenceTimer.current)
        silenceTimer.current = setTimeout(flushBuffer, 1500)
      }
    }

    recRef.current = r
    try { r.start() } catch(e) {
      recRef.current = null
      if (aliveRef.current && !sleepingRef.current) setTimeout(startListening, 300)
    }
  }, [flushBuffer])

  const goToSleep = useCallback(() => {
    sleepingRef.current = true
    setSleeping(true)
    activeRef.current = false
    clearTimeout(silenceTimer.current)
    bufferRef.current = ""
    if (recRef.current) {
      try { recRef.current.onend = null; recRef.current.onerror = null; recRef.current.abort() } catch(e) {}
      recRef.current = null
    }
    setActive(false)
    setInterim("")
    speak("Going to sleep, Boss. Clap twice or click wake up.")
    onSleepRef.current?.()
  }, [])

  const wakeUp = useCallback(() => {
    if (!sleepingRef.current) return
    sleepingRef.current = false
    setSleeping(false)
    speak("I'm awake, Boss. What do you need?")
    onWakeRef.current?.()
    startListening()
  }, [startListening])

  useEffect(() => {
    if (!supported) return
    aliveRef.current = true
    sleepingRef.current = false
    const t = setTimeout(startListening, 500)

    // Heartbeat: every 2s, restart if dead
    const hb = setInterval(() => {
      if (!aliveRef.current || sleepingRef.current) return
      if (!activeRef.current && !recRef.current) startListening()
    }, 2000)

    return () => {
      aliveRef.current = false
      clearTimeout(t)
      clearInterval(hb)
      clearTimeout(silenceTimer.current)
      if (recRef.current) { try { recRef.current.onend = null; recRef.current.abort() } catch(e) {} }
    }
  }, [startListening, supported])

  return { active, interim, supported, sleeping, goToSleep, wakeUp }
}

// ══════════════════════════════════════════════════════════════════════════════
//  CLAP DETECTOR — listens for 2 claps to wake Jarvis
// ══════════════════════════════════════════════════════════════════════════════
function useClapDetector(sleeping, onDoubleclap) {
  const onRef = useRef(onDoubleclap)
  useEffect(() => { onRef.current = onDoubleclap }, [onDoubleclap])

  useEffect(() => {
    if (!sleeping) return
    let audioCtx, analyser, source, animId
    let lastClap = 0, clapCount = 0
    let cancelled = false

    // Delay 3 seconds so Jarvis's own "going to sleep" voice doesn't trigger wake
    const delayTimer = setTimeout(() => {
      if (cancelled) return
      startDetection()
    }, 3000)

    async function startDetection() {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
        audioCtx = new AudioContext()
        analyser = audioCtx.createAnalyser()
        analyser.fftSize = 512
        source = audioCtx.createMediaStreamSource(stream)
        source.connect(analyser)
        const data = new Uint8Array(analyser.fftSize)

        function tick() {
          analyser.getByteTimeDomainData(data)
          let peak = 0
          for (let i = 0; i < data.length; i++) {
            const v = Math.abs(data[i] - 128)
            if (v > peak) peak = v
          }
          // Clap = sharp loud sound > threshold
          if (peak > 60) {
            const now = Date.now()
            if (now - lastClap > 200) { // debounce individual claps
              clapCount++
              lastClap = now
              if (clapCount >= 2) {
                clapCount = 0
                onRef.current?.()
                return // stop detecting
              }
              // Reset clap count after 800ms if second clap doesn't come
              setTimeout(() => { if (clapCount < 2) clapCount = 0 }, 800)
            }
          }
          animId = requestAnimationFrame(tick)
        }
        tick()
      } catch(e) {}
    }
    return () => {
      cancelled = true
      clearTimeout(delayTimer)
      cancelAnimationFrame(animId)
      try { audioCtx?.close() } catch(e) {}
    }
  }, [sleeping])
}

// ══════════════════════════════════════════════════════════════════════════════
//  WEBSOCKET
// ══════════════════════════════════════════════════════════════════════════════
function useJarvis() {
  const [messages,  setMessages]  = useState([])
  const [terminal,  setTerminal]  = useState("")
  const [connected, setConnected] = useState(false)
  const [busy,      setBusy]      = useState(false)
  const [taskType,  setTaskType]  = useState(null)
  const wsRef = useRef(null)

  useEffect(() => {
    const connect = () => {
      const ws = new WebSocket(WS_URL)
      wsRef.current = ws
      ws.onopen  = () => setConnected(true)
      ws.onclose = () => { setConnected(false); setTimeout(connect, 2000) }
      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data)
        if (msg.type === "start") {
          setBusy(true); setTaskType(msg.task_type); setTerminal("")
          setMessages(p => [...p, { role:"jarvis", kind:"thinking", content:msg.text, id:Date.now() }])
          // Don't speak "Right away Boss" for start — wait for final answer
        }
        if (msg.type === "stream") setTerminal(p => p + msg.text)
        if (msg.type === "done") {
          setBusy(false)
          setMessages(p => {
            const n = [...p]
            const i = n.findLastIndex(m => m.kind === "thinking")
            if (i !== -1) n.splice(i, 1)
            return [...n, { role:"jarvis", kind:msg.task_type, content:msg.text, id:Date.now() }]
          })
          // Speak the final answer
          if (msg.speak_text) speak(msg.speak_text)
        }
        if (msg.type === "error") {
          setBusy(false)
          if (msg.speak_text) speak(msg.speak_text)
          setMessages(p => [...p, { role:"jarvis", kind:"error", content:msg.text, id:Date.now() }])
        }
      }
    }
    connect()
    return () => wsRef.current?.close()
  }, [])

  const send = useCallback((text) => {
    if (!connected || busy || !text.trim()) return
    setMessages(p => [...p, { role:"user", content:text, id:Date.now() }])
    wsRef.current.send(JSON.stringify({ message: text }))
  }, [connected, busy])

  return { messages, terminal, connected, busy, taskType, send }
}

// ══════════════════════════════════════════════════════════════════════════════
//  UI COMPONENTS
// ══════════════════════════════════════════════════════════════════════════════
function Waveform({ active }) {
  return (
    <div style={{ display:"flex", alignItems:"center", justifyContent:"center", gap:3, height:32, padding:"0 4px" }}>
      {[0,1,2,3,4,5,6].map(i => (
        <div key={i} style={{
          width:3, borderRadius:2, background:active?"#22d3a5":"#374151",
          height:active?undefined:6, animation:active?`wave 0.9s ${i*0.1}s ease-in-out infinite`:"none",
        }}/>
      ))}
    </div>
  )
}

function Bubble({ msg }) {
  const isUser = msg.role === "user"
  return (
    <div style={{ display:"flex", justifyContent:isUser?"flex-end":"flex-start", alignItems:"flex-end", gap:8, margin:"3px 0" }}>
      {!isUser && <div style={s.avatar}>J</div>}
      <div style={{
        ...s.bubble,
        background: isUser ? "#1a3a5ccc" : msg.kind==="error" ? "#3b1010cc" : msg.kind==="build" ? "#0a1f10cc" : "#111827cc",
        borderColor: isUser ? "#2563eb44" : msg.kind==="build" ? "#22d3a533" : "#ffffff11",
        maxWidth: isUser ? "72%" : "86%",
      }}>
        {msg.kind === "thinking" ? (
          <div style={{ display:"flex", gap:5, alignItems:"center" }}>
            {[0,.2,.4].map((d,i) => <div key={i} style={{ width:6, height:6, borderRadius:"50%", background:"#6b7280", animation:`bounce 1.2s ${d}s infinite` }}/>)}
            <span style={{ color:"#6b7280", fontSize:11, marginLeft:6 }}>{msg.content}</span>
          </div>
        ) : <pre style={s.pre}>{msg.content}</pre>}
      </div>
      {isUser && <div style={{ ...s.avatar, background:"#2563eb" }}>O</div>}
    </div>
  )
}

function Terminal({ text, onClose }) {
  const endRef = useRef(null)
  useEffect(() => { endRef.current?.scrollIntoView({ behavior:"smooth" }) }, [text])
  return (
    <div style={s.term}>
      <div style={s.termHead}>
        <span style={{ color:"#22d3a5", fontSize:11 }}>{"\u25cf"} claude code cli</span>
        <span style={{ color:"#374151", fontSize:11 }}>~/jarvis-projects</span>
        {onClose && <button onClick={onClose} style={s.closeBtn}>{"\u2715"}</button>}
      </div>
      <div style={{ flex:1, overflowY:"auto", padding:12 }}>
        <pre style={s.termText}>{text || "Waiting for Claude CLI..."}</pre>
        <div ref={endRef}/>
      </div>
    </div>
  )
}

// ══════════════════════════════════════════════════════════════════════════════
//  MAIN APP
// ══════════════════════════════════════════════════════════════════════════════
export default function App() {
  const { messages, terminal, connected, busy, taskType, send } = useJarvis()
  const [showTerm, setShowTerm]   = useState(false)
  const [typeInput, setTypeInput] = useState("")
  const [showType, setShowType]   = useState(false)
  const msgEnd = useRef(null)
  const inpRef = useRef(null)

  useEffect(() => { msgEnd.current?.scrollIntoView({ behavior:"smooth" }) }, [messages])
  useEffect(() => { if (taskType === "build") setShowTerm(true) }, [taskType])

  const onFinal = useCallback((text) => { if (!busy) send(text) }, [send, busy])

  const { active, interim, supported, sleeping, goToSleep, wakeUp } = useVoiceInput({
    onFinal,
    onSleep: () => {},
    onWake: () => {},
  })

  // Double-clap detector — only active while sleeping
  useClapDetector(sleeping, wakeUp)

  const handleType = () => {
    if (!typeInput.trim()) return
    send(typeInput.trim())
    setTypeInput("")
  }

  // Derive voice state for particles
  const voiceState = useMemo(() => {
    if (sleeping) return "sleeping"
    if (busy) return "speaking"       // Jarvis is responding = expand
    if (active && interim) return "listening"  // User actively speaking = contract
    return "idle"
  }, [sleeping, busy, active, interim])

  const statusText = sleeping        ? "sleeping... clap twice to wake"
    : !connected                     ? "connecting..."
    : busy && taskType === "build"   ? "building on laptop..."
    : busy                           ? "thinking..."
    : active                         ? "listening..."
    : "mic ready"

  return (
    <div style={s.root}>
      <style>{css}</style>

      {/* Particle Background */}
      <JarvisParticles voiceState={voiceState} />

      {/* Header */}
      <div style={s.header}>
        <div style={{ display:"flex", alignItems:"center", gap:10 }}>
          <div style={{
            width:8, height:8, borderRadius:"50%",
            background: sleeping ? "#f59e0b" : connected ? (active ? "#22d3a5" : "#22d3a588") : "#ef4444",
            boxShadow: active && !sleeping ? "0 0 12px #22d3a5" : "none",
            transition:"all .3s", animation: sleeping ? "pulse 2s infinite" : "none",
          }}/>
          <span style={s.logo}>JARVIS</span>
          <span style={s.statusText}>{statusText}</span>
        </div>
        <div style={{ display:"flex", gap:6 }}>
          <button style={{ ...s.pill, color:"#22d3a5", borderColor:"#22d3a5" }}
            onClick={() => speak("Jarvis online, Boss. Voice is working.")}>
            test voice
          </button>
          {sleeping ? (
            <button style={{ ...s.pill, color:"#f59e0b", borderColor:"#f59e0b" }} onClick={wakeUp}>
              wake up
            </button>
          ) : (
            <button style={{ ...s.pill, color:"#6b7280", borderColor:"#374151" }} onClick={goToSleep}>
              sleep
            </button>
          )}
          <button style={{ ...s.pill, color:"#6b7280", borderColor:"#374151" }}
            onClick={() => { setShowType(v=>!v); setTimeout(()=>inpRef.current?.focus(), 50) }}>
            {"\u2328"}
          </button>
          <button style={{
            ...s.pill,
            color: showTerm ? "#22d3a5" : "#6b7280",
            borderColor: showTerm ? "#22d3a5" : "#374151",
            background: showTerm ? "#22d3a511" : "transparent"
          }} onClick={() => setShowTerm(v=>!v)}>
            {"\u2328"} term
          </button>
          <a href="/connect" target="_blank" rel="noreferrer" style={{
            ...s.pill, textDecoration:"none", color:"#6b7280", borderColor:"#374151"
          }}>{"\U0001f4f1"}</a>
        </div>
      </div>

      {/* Body */}
      <div style={s.body}>
        <div style={{
          ...s.chatCol,
          flex: (!IS_MOBILE && showTerm) ? "0 0 52%" : "1",
          borderRight: (!IS_MOBILE && showTerm) ? "1px solid #1f2937" : "none",
        }}>
          <div style={s.chatScroll}>
            {messages.length === 0 && (
              <div style={s.empty}>
                <div style={s.emptyLogo}>JARVIS</div>
                <div style={s.emptyTag}>
                  {sleeping ? 'Sleeping... clap twice or click "wake up"' : "Just speak, Boss. I'm always listening."}
                </div>
                {!sleeping && <Waveform active={active}/>}
                {!sleeping && (
                  <div style={s.examples}>
                    {["Build me a weather app","What's the tech news today?","Weather in Bengaluru","Create a todo API in FastAPI","Latest IPL scores","Build a Pomodoro timer"].map((ex, i) => (
                      <button key={i} style={s.exBtn} onClick={() => send(ex)}>{ex}</button>
                    ))}
                  </div>
                )}
              </div>
            )}
            {messages.map(m => <Bubble key={m.id} msg={m}/>)}
            <div ref={msgEnd}/>
          </div>

          {interim && (
            <div style={s.interim}>
              <span style={{ color:"#22d3a5", fontSize:11, marginRight:6 }}>{"\u25cf"}</span>
              {interim}
            </div>
          )}

          {showType && (
            <div style={s.typeBar}>
              <input ref={inpRef} value={typeInput} onChange={e => setTypeInput(e.target.value)}
                onKeyDown={e => e.key === "Enter" && handleType()} placeholder="Type a command..."
                style={s.typeInput} disabled={busy}/>
              <button onClick={handleType} disabled={busy || !typeInput.trim()}
                style={{ ...s.sendBtn, opacity:(busy||!typeInput.trim())?.3:1 }}>
                {"\u2191"}
              </button>
            </div>
          )}
        </div>

        {showTerm && !IS_MOBILE && (
          <div style={{ flex:"1", display:"flex", flexDirection:"column", overflow:"hidden" }}>
            <Terminal text={terminal}/>
          </div>
        )}
        {showTerm && IS_MOBILE && (
          <div style={s.bottomSheet}>
            <Terminal text={terminal} onClose={() => setShowTerm(false)}/>
          </div>
        )}
      </div>

      {/* Bottom bar */}
      <div style={{ ...s.bottomBar, background: sleeping ? "#1a150099" : "#0d111799" }}>
        {sleeping ? (
          <>
            <span style={{ color:"#f59e0b", fontSize:20, animation:"pulse 2s infinite" }}>{"\U0001f4a4"}</span>
            <span style={{ color:"#f59e0b", fontSize:11, marginLeft:8 }}>sleeping... clap twice to wake</span>
          </>
        ) : (
          <>
            <Waveform active={active && !busy}/>
            <span style={{ color: active ? "#22d3a5" : "#374151", fontSize:11, marginLeft:8 }}>
              {active ? "listening..." : busy ? "processing..." : "mic ready"}
            </span>
            {interim && (
              <span style={{ color:"#6b7280", fontSize:11, marginLeft:12, fontStyle:"italic", maxWidth:"60%", overflow:"hidden", textOverflow:"ellipsis", whiteSpace:"nowrap" }}>
                {interim}
              </span>
            )}
            {!supported && <span style={{ color:"#ef4444", fontSize:11, marginLeft:8 }}>Voice not supported — use Chrome</span>}
            <span style={{ color:"#374151", fontSize:10, marginLeft:"auto" }}>say "stop" to sleep</span>
          </>
        )}
      </div>
    </div>
  )
}

// ══════════════════════════════════════════════════════════════════════════════
//  STYLES
// ══════════════════════════════════════════════════════════════════════════════
const s = {
  root:       { display:"flex", flexDirection:"column", height:"100vh", background:"transparent", color:"#e5e7eb", fontFamily:"ui-monospace, 'Courier New', monospace", overflow:"hidden", position:"relative" },
  header:     { display:"flex", alignItems:"center", justifyContent:"space-between", padding:"10px 16px", borderBottom:"1px solid #1f293766", background:"#0d111799", flexShrink:0, position:"relative", zIndex:10, backdropFilter:"blur(12px)" },
  logo:       { fontSize:16, fontWeight:700, letterSpacing:5, color:"#22d3a5" },
  statusText: { fontSize:11, color:"#4b5563" },
  pill:       { fontSize:11, padding:"4px 10px", borderRadius:20, border:"1px solid", cursor:"pointer", background:"transparent", transition:"all .2s", whiteSpace:"nowrap", color:"inherit" },
  body:       { display:"flex", flex:1, overflow:"hidden", position:"relative", zIndex:10 },
  chatCol:    { display:"flex", flexDirection:"column", overflow:"hidden" },
  chatScroll: { flex:1, overflowY:"auto", padding:"14px 12px", display:"flex", flexDirection:"column", gap:4 },
  empty:      { margin:"auto", textAlign:"center", padding:"20px 16px" },
  emptyLogo:  { fontSize:36, fontWeight:700, color:"#22d3a5", letterSpacing:8, marginBottom:10 },
  emptyTag:   { color:"#4b5563", fontSize:13, marginBottom:16 },
  examples:   { display:"flex", flexWrap:"wrap", gap:8, justifyContent:"center", marginTop:16 },
  exBtn:      { fontSize:12, padding:"6px 12px", borderRadius:20, background:"#111827", border:"1px solid #1f2937", color:"#9ca3af", cursor:"pointer" },
  avatar:     { width:26, height:26, borderRadius:"50%", background:"#22d3a5", color:"#080F1A", display:"flex", alignItems:"center", justifyContent:"center", fontWeight:700, fontSize:11, flexShrink:0 },
  bubble:     { padding:"9px 13px", borderRadius:14, border:"1px solid", fontSize:13, lineHeight:1.65, wordBreak:"break-word", backdropFilter:"blur(10px)" },
  pre:        { margin:0, whiteSpace:"pre-wrap", fontFamily:"inherit", fontSize:13 },
  interim:    { padding:"6px 16px", color:"#6b7280", fontSize:13, borderTop:"1px solid #1f293766", background:"#0d111799", fontStyle:"italic", flexShrink:0, backdropFilter:"blur(8px)" },
  typeBar:    { display:"flex", gap:8, padding:"8px 12px", borderTop:"1px solid #1f293766", background:"#0d111799", flexShrink:0, backdropFilter:"blur(8px)" },
  typeInput:  { flex:1, background:"#111827", border:"1px solid #374151", borderRadius:10, padding:"8px 12px", color:"#e5e7eb", fontSize:13, fontFamily:"inherit", outline:"none" },
  sendBtn:    { width:38, height:38, borderRadius:"50%", background:"#22d3a5", color:"#080F1A", border:"none", fontWeight:700, fontSize:18, cursor:"pointer", flexShrink:0 },
  term:       { display:"flex", flexDirection:"column", background:"#020810cc", height:"100%", overflow:"hidden", backdropFilter:"blur(10px)" },
  termHead:   { display:"flex", justifyContent:"space-between", alignItems:"center", padding:"7px 14px", borderBottom:"1px solid #1f293766", background:"#0a0f1acc", flexShrink:0 },
  termText:   { margin:0, fontSize:11, lineHeight:1.75, color:"#86efac", fontFamily:"ui-monospace, monospace", whiteSpace:"pre-wrap", wordBreak:"break-word" },
  closeBtn:   { background:"transparent", border:"none", color:"#6b7280", cursor:"pointer", fontSize:14, padding:"0 4px" },
  bottomSheet:{ position:"absolute", bottom:0, left:0, right:0, height:"52%", zIndex:10, display:"flex", flexDirection:"column", borderTop:"1px solid #22d3a533" },
  bottomBar:  { display:"flex", alignItems:"center", justifyContent:"center", padding:"8px 16px", background:"#0d111799", borderTop:"1px solid #1f293766", flexShrink:0, gap:4, position:"relative", zIndex:10, backdropFilter:"blur(12px)" },
}

const css = `
  @keyframes bounce { 0%,80%,100%{transform:translateY(0)} 40%{transform:translateY(-5px)} }
  @keyframes pulse  { 0%,100%{opacity:1;transform:scale(1)} 50%{opacity:.4;transform:scale(1.2)} }
  @keyframes wave   { 0%,100%{height:6px} 50%{height:22px} }
  *, :before, :after { box-sizing: border-box; }
  ::-webkit-scrollbar { width: 3px; }
  ::-webkit-scrollbar-thumb { background: #1f2937; border-radius: 2px; }
  input:focus { border-color: #22d3a544 !important; outline: none; }
  button:active { filter: brightness(.85); }
  @media (max-width: 767px) { pre { font-size: 12px !important; } }
`
