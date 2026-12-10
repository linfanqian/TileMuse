import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  interview,
  type MapSpec,
  type Question,
  type SpecDraft,
} from '../../api/client'
import { MAX_MESSAGE, trimHistory } from './fields'
import SpecPanel from './SpecPanel'
import type { Turn } from './Transcript'
import './Interview.css'

// What the interview has so far, without a turn still waiting for its reply.
export type InterviewState = {
  turns: Turn[]
  draft: SpecDraft
  spec: MapSpec | null
}

type Props = {
  // Where to pick up, like a chat saved before a reload. Read only when the interview mounts.
  initial?: InterviewState
  // Called when the interview changes, so App can save it. `pending` is true while a message
  // waits for its reply. The state leaves that message out until the reply comes.
  onChange?: (state: InterviewState, pending: boolean) => void
  // Gets the chat too, so the editor can show what the map was made from.
  onGenerate: (spec: MapSpec, turns: Turn[]) => void
  // True while App is making a map from the spec.
  generating: boolean
  // A spec applied in the editor, which becomes the draft the next turn continues from.
  applied?: MapSpec | null
}

// The interview screen: the chat on the left, the design spec it fills in on the right.
export default function Interview({
  initial,
  onChange,
  onGenerate,
  generating,
  applied = null,
}: Props) {
  const [turns, setTurns] = useState<Turn[]>(initial?.turns ?? [])
  const [draft, setDraft] = useState<SpecDraft>(initial?.draft ?? {})
  const [spec, setSpec] = useState<MapSpec | null>(initial?.spec ?? null)
  const [seenApplied, setSeenApplied] = useState(applied)
  if (applied !== seenApplied) {
    setSeenApplied(applied)
    if (applied) {
      setDraft(applied)
      setSpec(applied)
    }
  }
  // Claude's message so far while a turn is running, and null otherwise.
  const [streaming, setStreaming] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [input, setInput] = useState('')
  const composer = useRef<HTMLTextAreaElement>(null)
  const end = useRef<HTMLLIElement>(null)
  const running = useRef<AbortController | null>(null)

  // Leaving the screen for good (Start over) stops the turn in flight.
  useEffect(() => () => running.current?.abort(), [])

  // Keep the newest message in view as turns arrive and text streams in.
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: 'end' })
  }, [turns, streaming])

  const pending = streaming !== null

  // A saved message with no reply would leave the chat stuck after a reload, so the state
  // leaves out a message still waiting for one.
  useEffect(() => {
    onChange?.(
      { turns: pending ? turns.slice(0, -1) : turns, draft, spec },
      pending,
    )
  }, [onChange, pending, turns, draft, spec])
  const last = turns.at(-1)
  const question = last?.role === 'assistant' ? last.question : null

  async function send(text: string) {
    const content = text.trim()
    if (!content || pending) return
    const before = turns
    const asked: Turn[] = [...turns, { role: 'user', content }]
    const controller = new AbortController()
    running.current = controller
    setTurns(asked)
    setInput('')
    setError(null)
    setStreaming('')
    try {
      const history = asked.map(({ role, content }) => ({ role, content }))
      const done = await interview(
        trimHistory(history),
        draft,
        (piece) => setStreaming((s) => (s ?? '') + piece),
        controller.signal,
      )
      setTurns([
        ...asked,
        { role: 'assistant', content: done.message, question: done.question },
      ])
      setDraft(done.draft)
      setSpec(done.spec)
    } catch (e) {
      if (controller.signal.aborted) return
      // The turn didn't happen: take the answer back so it can be sent again.
      setTurns(before)
      setInput(content)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      if (!controller.signal.aborted) setStreaming(null)
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    void send(input)
  }

  return (
    <div className="interview">
      <section className="chat" aria-label="Interview">
        <ol className="chat-log" role="log" aria-live="polite">
          {turns.length === 0 && (
            <li className="chat-intro">
              Describe the map you have in mind, even roughly. I'll ask a few
              questions to turn it into a design spec.
            </li>
          )}
          {turns.map((turn, i) =>
            turn.role === 'user' ? (
              <li key={i} className="bubble user">
                {turn.content}
              </li>
            ) : (
              <li key={i} className="bubble assistant">
                <p>{turn.content}</p>
                {turn.question && (
                  <QuestionChips
                    question={turn.question}
                    // The reply after this question, if any, to mark the chip that was chosen.
                    answer={turns[i + 1]?.content}
                    open={i === turns.length - 1 && !pending}
                    onPick={send}
                    onOther={() => composer.current?.focus()}
                  />
                )}
              </li>
            ),
          )}
          {pending && (
            <li className="bubble assistant pending">
              <p>{streaming || 'Thinking…'}</p>
            </li>
          )}
          <li ref={end} aria-hidden className="chat-end" />
        </ol>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <form className="composer" onSubmit={handleSubmit}>
          <textarea
            ref={composer}
            aria-label="Message"
            rows={1}
            maxLength={MAX_MESSAGE}
            placeholder={
              turns.length === 0
                ? 'e.g. A creepy abandoned library where the player sneaks past enemies'
                : 'Pick an option or type your own answer…'
            }
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              // Enter sends; Shift+Enter adds a line.
              if (
                e.key === 'Enter' &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault()
                void send(input)
              }
            }}
          />
          <button
            type="submit"
            className="primary"
            disabled={pending || !input.trim()}
          >
            Send
          </button>
        </form>
      </section>
      <SpecPanel
        draft={draft}
        question={question}
        spec={spec}
        generating={generating}
        // A message still waiting for its reply hasn't changed the spec, so it stays out.
        onGenerate={(ready) =>
          onGenerate(ready, pending ? turns.slice(0, -1) : turns)
        }
      />
    </div>
  )
}

type ChipsProps = {
  question: Question
  answer: string | undefined
  // Only the latest question takes an answer, and not while a turn runs.
  open: boolean
  onPick: (answer: string) => void
  onOther: () => void
}

function QuestionChips({
  question,
  answer,
  open,
  onPick,
  onOther,
}: ChipsProps) {
  return (
    <>
      <p className="reason">{question.reason}</p>
      <div className="chips" role="group" aria-label="Suggested answers">
        {question.suggestions.map((s, i) => (
          <button
            // Claude may repeat a suggestion, so the text alone isn't a unique key.
            key={`${i}-${s}`}
            type="button"
            className="chip"
            aria-pressed={answer === s}
            disabled={!open}
            onClick={() => onPick(s)}
          >
            {s}
          </button>
        ))}
        {open && (
          <button type="button" className="chip other" onClick={onOther}>
            Something else…
          </button>
        )}
      </div>
    </>
  )
}
