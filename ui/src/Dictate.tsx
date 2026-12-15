import { useEffect, useRef, useState } from 'react';
import { Button } from '@sit-canvas/react';
import { api } from './api';

const RATE = 16000; // what Whisper expects
const MAX_MS = 5 * 60 * 1000;

type Phase = 'idle' | 'starting' | 'recording' | 'transcribing';

/** Decodes whatever the browser recorded and re-encodes it as 16 kHz mono 16-bit WAV, so the server needs no ffmpeg. */
async function toWav(recording: Blob): Promise<Blob> {
  const audio = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await recording.arrayBuffer());
  const channels = Array.from({ length: audio.numberOfChannels }, (_, c) => audio.getChannelData(c));
  const view = new DataView(new ArrayBuffer(44 + audio.length * 2));
  const ascii = (at: number, s: string) => [...s].forEach((ch, i) => view.setUint8(at + i, ch.charCodeAt(0)));
  ascii(0, 'RIFF');
  view.setUint32(4, 36 + audio.length * 2, true);
  ascii(8, 'WAVEfmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, RATE, true);
  view.setUint32(28, RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  ascii(36, 'data');
  view.setUint32(40, audio.length * 2, true);
  for (let i = 0; i < audio.length; i++) {
    const sample = channels.reduce((sum, ch) => sum + ch[i], 0) / channels.length;
    view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sample)) * 32767, true);
  }
  return new Blob([view.buffer], { type: 'audio/wav' });
}

function micProblem(e: unknown): string {
  const name = (e as DOMException).name;
  if (name === 'NotAllowedError') return 'Allow the microphone in your browser to dictate.';
  if (name === 'NotFoundError') return 'No microphone was found.';
  return 'The microphone could not be started. Another app may be using it.';
}

/**
 * Records speech and adds the words to a text field. The server turns the audio into text with whisper.cpp,
 * so the person installs nothing. Hidden when the server or browser cannot do it.
 * onActive tells the form when words are still on their way, so it is not sent without them.
 */
export function Dictate({ onText, label, onActive }: { onText: (text: string) => void; label: string; onActive: (active: boolean) => void }) {
  const [available, setAvailable] = useState(false);
  const [phase, setPhase] = useState<Phase>('idle');
  const [problem, setProblem] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    // Browsers only offer the microphone on https:// and on localhost.
    if (navigator.mediaDevices && typeof MediaRecorder !== 'undefined') {
      api.health().then((h) => mounted.current && setAvailable(h.dictation), () => undefined);
    }
    return () => {
      mounted.current = false;
      if (recorder.current?.state === 'recording') recorder.current.stop();
    };
  }, []);

  useEffect(() => {
    onActive(phase !== 'idle');
    return () => onActive(false);
  }, [phase, onActive]);

  if (!available) return null;

  const finish = async (recording: Blob) => {
    if (!mounted.current) return;
    setPhase('transcribing');
    try {
      const { text } = await api.transcribe(await toWav(recording));
      if (mounted.current) onText(text);
    } catch (e) {
      if (mounted.current) setProblem(e instanceof DOMException ? 'No speech was heard. Try again.' : (e as Error).message);
    } finally {
      if (mounted.current) setPhase('idle');
    }
  };

  const start = async () => {
    setProblem(null);
    setPhase('starting');
    let stream: MediaStream | null = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mic = stream;
      const release = () => mic.getTracks().forEach((t) => t.stop());
      if (!mounted.current) return release();
      const r = new MediaRecorder(mic);
      const chunks: Blob[] = [];
      const limit = window.setTimeout(() => r.state === 'recording' && r.stop(), MAX_MS);
      r.ondataavailable = (e) => chunks.push(e.data);
      r.onstop = () => {
        window.clearTimeout(limit);
        release();
        void finish(new Blob(chunks, { type: r.mimeType }));
      };
      recorder.current = r;
      r.start();
      setPhase('recording');
    } catch (e) {
      stream?.getTracks().forEach((t) => t.stop());
      if (mounted.current) {
        setProblem(micProblem(e));
        setPhase('idle');
      }
    }
  };

  const toggle = () => {
    if (phase === 'recording') recorder.current?.stop();
    else if (phase === 'idle') void start();
  };

  const status = {
    idle: problem ?? 'Your recording is turned into text on this app’s server and is not kept.',
    starting: 'Waiting for the microphone.',
    recording: 'Listening. Select Stop when you finish speaking.',
    transcribing: 'Turning your speech into text.',
  }[phase];

  return (
    <span className="intake-dictate">
      {/* aria-disabled, not disabled, so keyboard focus stays on the button while the text is prepared */}
      <Button size="sm" variant={phase === 'recording' ? 'primary' : 'secondary'} aria-disabled={phase === 'starting' || phase === 'transcribing'} onClick={toggle}>
        {phase === 'recording' ? 'Stop' : label}
      </Button>
      <span role="status" className="intake-dictate__status">{status}</span>
    </span>
  );
}
