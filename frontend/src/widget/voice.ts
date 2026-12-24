/**
 * What the widget needs from a microphone. The mic buttons appear only when App passes one of
 * these to ChatWidget, so a browser without speech support simply shows the typed version.
 */
export interface VoiceController {
  status: 'idle' | 'listening'
  /** The words heard so far, updated while the visitor talks. */
  transcript: string
  /** Ready to show, for example when the visitor blocked the microphone. */
  error: string | null
  start(): void
  /** Stop listening and return everything heard (an empty string if nothing was). */
  stop(): Promise<string>
  /** Stop listening, throw away what was heard, and clear any error. */
  cancel(): void
}
