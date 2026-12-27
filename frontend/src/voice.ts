import { useEffect, useRef, useState } from 'react'

interface RecognitionResult {
  isFinal: boolean
  [index: number]: { transcript: string }
}

interface RecognitionEvent {
  resultIndex: number
  results: ArrayLike<RecognitionResult>
}

interface BrowserRecognition {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((event: RecognitionEvent) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}

type RecognitionConstructor = new () => BrowserRecognition

function recognitionConstructor() {
  const browser = window as Window & {
    SpeechRecognition?: RecognitionConstructor
    webkitSpeechRecognition?: RecognitionConstructor
  }

  return browser.SpeechRecognition ?? browser.webkitSpeechRecognition
}

export function useVoice(
  scope: string,
  onTranscript: (text: string) => void,
) {
  const recognitionRef = useRef<BrowserRecognition | null>(null)
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null)

  const [listeningScope, setListeningScope] = useState<string | null>(null)
  const [speaking, setSpeaking] =
    useState<{ scope: string; id: string } | null>(null)

  const [failure, setFailure] =
    useState<{ scope: string; message: string } | null>(null)

  const [language, setLanguage] = useState('en-IN')

  const canListen = Boolean(recognitionConstructor())
  const canSpeak = 'speechSynthesis' in window &&
    'SpeechSynthesisUtterance' in window

  const listening = listeningScope === scope
  const speakingId = speaking?.scope === scope ? speaking.id : null
  const error = failure?.scope === scope ? failure.message : ''

  useEffect(() => {
    return () => {
      const recognition = recognitionRef.current
      recognitionRef.current = null

      if (recognition) {
        recognition.onresult = null
        recognition.onerror = null
        recognition.onend = null

        try {
          recognition.abort()
        } catch {
          // Recognition may have already ended.
        }
      }

      if (utteranceRef.current) {
        utteranceRef.current = null
        window.speechSynthesis.cancel()
      }
    }
  }, [scope])

  function stopSpeaking() {
    if (utteranceRef.current) {
      utteranceRef.current = null
      window.speechSynthesis.cancel()
    }
    setSpeaking(null)
  }

  function toggleListening() {
    if (recognitionRef.current) {
      recognitionRef.current.stop()
      return
    }

    const Recognition = recognitionConstructor()
    if (!Recognition) return

    stopSpeaking()
    setFailure(null)

    const recognition = new Recognition()
    recognitionRef.current = recognition

    recognition.lang = language
    recognition.continuous = false
    recognition.interimResults = false

    recognition.onresult = event => {
      if (recognitionRef.current !== recognition) return

      const words: string[] = []

      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i]
        if (result.isFinal) words.push(result[0].transcript)
      }

      const transcript = words.join(' ').trim()

      if (transcript) onTranscript(transcript)
    }

    recognition.onerror = event => {
      if (recognitionRef.current !== recognition) return

      recognitionRef.current = null
      setListeningScope(null)

      setFailure({
        scope,
        message: event.error === 'not-allowed'
          ? 'Please allow microphone access.'
          : 'Voice recognition unavailable. Try again or type instead.',
      })
    }

    recognition.onend = () => {
      if (recognitionRef.current !== recognition) return
      recognitionRef.current = null
      setListeningScope(null)
    }

    try {
      recognition.start()
      setListeningScope(scope)
    } catch {
      recognitionRef.current = null
      setListeningScope(null)
      setFailure({ scope, message: 'Could not start microphone.' })
    }
  }

  function toggleSpeaking(id: string, text: string) {
    if (!canSpeak || listening) return

    if (speakingId === id) {
      stopSpeaking()
      return
    }

    stopSpeaking()
    setFailure(null)

    const readable = text
      .replace(/[*`#]/g, '')
      .replace(/\|/g, ', ')
      .trim()

    if (!readable) return

    const utterance = new SpeechSynthesisUtterance(readable)

    utterance.lang = language
    utterance.rate = 0.95

    utteranceRef.current = utterance

    function finish() {
      if (utteranceRef.current !== utterance) return
      utteranceRef.current = null
      setSpeaking(null)
    }

    utterance.onend = finish
    utterance.onerror = () => {
      if (utteranceRef.current !== utterance) return
      finish()
      setFailure({ scope, message: 'Voice playback unavailable.' })
    }

    setSpeaking({ scope, id })
    window.speechSynthesis.speak(utterance)
  }

  return {
    canListen, canSpeak, listening, speakingId, error,
    language, setLanguage, toggleListening, toggleSpeaking,
    stopSpeaking,
  }
}
