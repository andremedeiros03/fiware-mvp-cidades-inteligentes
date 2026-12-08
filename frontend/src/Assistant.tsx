import { useMutation } from '@tanstack/react-query'
import { Bot, Send } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { post } from './services/api'
import { Heading, Status } from './components'
import { button, field, panel, secondary } from './presentation'

interface Answer { answer: string; provider: string; model: string; finish_reason: string }
type Message = { role: 'question'; text: string } | { role: 'answer'; text: string; details: Answer }
const suggestions = [
  'Como estão os corredores no último snapshot simulado?',
  'Qual foi o melhor horário entre 27/11/2026 e 03/12/2026, inclusive?',
  'Compare o congestionamento em dias úteis e fins de semana de 27/11/2026 a 03/12/2026.',
]

export default function Assistant({ csrf }: { csrf: string }) {
  const [messages, setMessages] = useState<Message[]>([])
  const [question, setQuestion] = useState('')
  const [copyStatus, setCopyStatus] = useState('')
  const latest = useRef<HTMLDivElement>(null)
  const chat = useMutation({
    mutationFn: (text: string) => post<Answer>('/agent/chat', csrf, { question: text }),
    onSuccess: result => setMessages(previous => [...previous, { role: 'answer', text: result.answer, details: result }]),
  })
  const lastQuestion = chat.variables
  useEffect(() => {
    if (messages.length) latest.current?.scrollIntoView({ block: 'nearest' })
  }, [messages.length, chat.isPending])
  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text)
      setCopyStatus('Resposta copiada.')
    } catch {
      setCopyStatus('Falha ao copiar. Selecione o texto da resposta para copiá-lo.')
    }
  }
  function ask(event: FormEvent) {
    event.preventDefault()
    const text = question.trim()
    if (!text || chat.isPending) return
    setMessages(previous => [...previous, { role: 'question', text }])
    setQuestion('')
    chat.mutate(text)
  }
  return <section className="mx-auto max-w-4xl space-y-5">
    <Heading title="Assistente de IA" description="Consulte os dados da simulação em linguagem natural. Inclua datas e corredores quando forem relevantes, pois cada pergunta é processada separadamente." />
    <div className={`${panel} space-y-4`}>
      {messages.length === 0 && <div>
        <h2 className="mb-3 flex items-center gap-2 font-semibold"><Bot className="text-teal-300" size={20} /> Perguntas sugeridas</h2>
        <div className="flex flex-wrap gap-2">{suggestions.map(text => <button type="button" className={secondary} key={text} onClick={() => setQuestion(text)}>{text}</button>)}</div>
      </div>}
      <div role="log" aria-label="Conversa" className="space-y-4">
        {messages.map((message, index) => <article key={index} className={`rounded-2xl border p-4 ${message.role === 'question' ?
          'ml-auto max-w-[90%] border-teal-700/60 bg-teal-950/60' : 'mr-auto w-full border-slate-700 bg-slate-950/70'}`}>
          <h2 className="mb-2 text-sm font-semibold text-teal-200">{message.role === 'question' ? 'Você' : 'Assistente'}</h2>
          {message.role === 'question' ? <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">{message.text}</p> :
            <div className="assistant-markdown break-words text-sm leading-relaxed">
              <Markdown skipHtml disallowedElements={['img']} remarkPlugins={[remarkGfm]}>
                {message.text || 'O provedor retornou uma resposta vazia.'}
              </Markdown>
            </div>}
          {message.role === 'answer' && <p className="mt-3 text-xs text-slate-400">{message.details.provider} · {message.details.model}
            {message.details.finish_reason === 'length' && ' · Resposta possivelmente truncada'}</p>}
          {message.role === 'answer' && message.text &&
            <button type="button" className={`${secondary} mt-3`} onClick={() => void copy(message.text)}>Copiar resposta</button>}
        </article>)}
      </div>
      {chat.isPending && <p role="status" className="text-sm text-teal-200">Consultando o assistente e as fontes de dados…</p>}
      <p role="status" className="sr-only">{copyStatus}</p>
      <div ref={latest} />
      {chat.error && <Status message={chat.error.message} error retry={lastQuestion ? () => chat.mutate(lastQuestion) : undefined} />}
      <form onSubmit={ask} className="space-y-2">
        <label htmlFor="question" className="text-sm font-medium">Sua pergunta</label>
        <textarea id="question" className={`${field} block w-full resize-y`} required rows={3} maxLength={4000} value={question}
          onChange={event => setQuestion(event.target.value)} />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-slate-400">{question.length.toLocaleString('pt-BR')} / 4.000 caracteres</p>
          <button className={button} disabled={chat.isPending || !question.trim()}><Send size={16} /> Enviar pergunta</button>
        </div>
      </form>
    </div>
  </section>
}
