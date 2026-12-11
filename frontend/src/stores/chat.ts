import { defineStore } from 'pinia'
import {
  api,
  apiStream,
  readNdjson,
  type ChatMessage,
  type Conversation,
  type KnowledgeBase,
  type Source,
} from '../api'

export type LiveState = {
  steps: { text: string; done: boolean }[]
  sources: Source[]
  draft: string
}

type StreamJob = {
  conversationId: string
  libraryId: string
  tempUserId: string
  messages: ChatMessage[]
  live: LiveState
  error: string
  controller: AbortController
  stopped: boolean
}

export const useChatStore = defineStore('chat', {
  state: () => ({
    libraries: [] as KnowledgeBase[],
    librariesLoaded: false,
    libraryId: '',
    conversations: [] as Conversation[],
    conversationId: '',
    messages: [] as ChatMessage[],
    draft: '',
    error: '',
    managing: false,
    selectedIds: [] as string[],
    confirmDelete: false,
    deleting: false,
    /** Background generation job; survives route changes. */
    stream: null as StreamJob | null,
    bootstrapped: false,
  }),
  getters: {
    pending: (state) => Boolean(state.stream),
    activeLibrary: (state) => state.libraries.find((item) => item.id === state.libraryId) ?? null,
    viewingStream: (state) =>
      Boolean(state.stream && state.stream.conversationId === state.conversationId),
    displayMessages: (state): ChatMessage[] => {
      if (state.stream && state.stream.conversationId === state.conversationId) {
        return state.stream.messages
      }
      return state.messages
    },
    displayLive: (state): LiveState | null => {
      if (state.stream && state.stream.conversationId === state.conversationId) {
        return state.stream.live
      }
      return null
    },
    displayError: (state) => {
      if (state.stream && state.stream.conversationId === state.conversationId && state.stream.error) {
        return state.stream.error
      }
      return state.error
    },
  },
  actions: {
    async loadLibraries(preferredId = '') {
      try {
        this.libraries = await api<KnowledgeBase[]>('/api/knowledge-bases')
        this.libraryId = preferredId || this.libraryId || this.libraries[0]?.id || ''
      } finally {
        this.librariesLoaded = true
      }
    },

    async loadConversations() {
      if (!this.libraryId) {
        this.conversations = []
        return
      }
      this.conversations = await api<Conversation[]>(
        `/api/conversations?knowledgeBaseId=${this.libraryId}`,
      )
    },

    async openConversation(id: string) {
      this.conversationId = id
      this.error = ''
      if (this.stream?.conversationId === id) {
        // Keep in-flight local transcript; do not clobber with stale server snapshot.
        return
      }
      const conversation = await api<Conversation & { messages: ChatMessage[] }>(
        `/api/conversations/${id}`,
      )
      this.messages = conversation.messages
      if (conversation.knowledgeBaseId && conversation.knowledgeBaseId !== this.libraryId) {
        this.libraryId = conversation.knowledgeBaseId
        await this.loadConversations()
      }
    },

    clearView() {
      this.conversationId = ''
      this.messages = []
      this.error = ''
      this.managing = false
      this.selectedIds = []
      this.confirmDelete = false
    },

    async ensureConversation() {
      if (this.conversationId) return this.conversationId
      const created = await api<Conversation>('/api/conversations', {
        method: 'POST',
        body: JSON.stringify({ knowledgeBaseId: this.libraryId }),
      })
      this.conversationId = created.id
      await this.loadConversations()
      return created.id
    },

    noteStep(text: string) {
      if (!this.stream) return
      const live = this.stream.live
      const last = live.steps.at(-1)
      if (last?.text === text) return
      for (const step of live.steps) step.done = true
      live.steps.push({ text, done: false })
    },

    async send() {
      const content = this.draft.trim()
      if (!content || this.stream || !this.libraryId) return

      this.error = ''
      this.draft = ''
      const tempUserId = `local-${crypto.randomUUID()}`
      const starterMessages: ChatMessage[] = [
        ...this.messages,
        {
          id: tempUserId,
          role: 'user',
          content,
          sources: [],
          createdAt: new Date().toISOString(),
        },
      ]

      let conversationId = this.conversationId
      try {
        conversationId = await this.ensureConversation()
      } catch (cause) {
        this.draft = content
        this.error = cause instanceof Error ? cause.message : '无法创建对话'
        return
      }

      const controller = new AbortController()
      this.stream = {
        conversationId,
        libraryId: this.libraryId,
        tempUserId,
        messages: starterMessages,
        live: { steps: [{ text: '理解问题', done: false }], sources: [], draft: '' },
        error: '',
        controller,
        stopped: false,
      }
      // Keep viewed transcript in sync when sending from current view.
      this.messages = starterMessages

      // Fire-and-forget: must not be tied to ChatView lifecycle.
      void this.runStream(content)
    },

    stop() {
      const job = this.stream
      if (!job || job.stopped) return
      job.stopped = true
      this.noteStep('正在停止…')
      job.controller.abort()
    },

    async runStream(content: string) {
      const job = this.stream
      if (!job) return
      const { conversationId, tempUserId, controller } = job

      try {
        const response = await apiStream(`/api/conversations/${conversationId}/messages`, {
          method: 'POST',
          body: JSON.stringify({ content }),
          signal: controller.signal,
        })
        const sink: { assistant: ChatMessage | null; failed: string; stoppedByServer: boolean } = {
          assistant: null,
          failed: '',
          stoppedByServer: false,
        }

        await readNdjson<{
          type: string
          text?: string
          sources?: Source[]
          citation?: ChatMessage['citation']
          message?: ChatMessage | string
          stopped?: boolean
        }>(
          response,
          (event) => {
            // Job may have been cleared only on completion; ignore if replaced (shouldn't happen: single stream).
            if (!this.stream || this.stream.conversationId !== conversationId) return
            if (event.type === 'step' && event.text) this.noteStep(event.text)
            if (event.type === 'sources' && this.stream.live) {
              this.stream.live.sources = event.sources ?? []
            }
            if (event.type === 'delta' && event.text && this.stream.live) {
              this.stream.live.draft += event.text
            }
            if (event.type === 'message' && event.message && typeof event.message === 'object') {
              const incoming = event.message
              if (incoming.role === 'user') {
                const index = this.stream.messages.findIndex(
                  (item) => item.id === tempUserId || item.id === incoming.id,
                )
                if (index >= 0) this.stream.messages.splice(index, 1, incoming)
                if (this.conversationId === conversationId) {
                  this.messages = [...this.stream.messages]
                }
              }
            }
            if (event.type === 'done' && event.message && typeof event.message === 'object') {
              sink.assistant = event.message
              sink.stoppedByServer = Boolean(event.stopped)
            }
            if (event.type === 'error' && typeof event.message === 'string') {
              sink.failed = event.message
            }
          },
          controller.signal,
        )

        if (!this.stream || this.stream.conversationId !== conversationId) return
        if (sink.failed && !this.stream.stopped && !sink.stoppedByServer) throw new Error(sink.failed)

        const draftAnswer = this.stream.live.draft.trim()
        if (!sink.assistant && !draftAnswer) {
          if (this.stream.stopped) {
            this.stream = null
            return
          }
          throw new Error('回答没有生成')
        }
        const finished: ChatMessage = sink.assistant
          ? {
              ...sink.assistant,
              content: sink.assistant.content.trim() || draftAnswer,
            }
          : {
              id: `local-${crypto.randomUUID()}`,
              role: 'assistant',
              content: draftAnswer,
              sources: this.stream.live.sources,
              createdAt: new Date().toISOString(),
            }

        this.stream.messages.push(finished)
        if (this.conversationId === conversationId) {
          this.messages = [...this.stream.messages]
          if (this.stream.stopped || sink.stoppedByServer) {
            this.error = ''
          }
        }
        this.stream = null
        if (this.libraryId) await this.loadConversations()
      } catch (cause) {
        if (!this.stream || this.stream.conversationId !== conversationId) return
        const aborted =
          this.stream.stopped ||
          (cause instanceof DOMException && cause.name === 'AbortError') ||
          (cause instanceof Error && cause.name === 'AbortError')
        const draftAnswer = this.stream.live.draft.trim()
        if (draftAnswer) {
          this.stream.messages.push({
            id: `local-${crypto.randomUUID()}`,
            role: 'assistant',
            content: draftAnswer,
            sources: this.stream.live.sources,
            createdAt: new Date().toISOString(),
          })
          if (this.conversationId === conversationId) {
            this.messages = [...this.stream.messages]
            this.error = aborted ? '' : cause instanceof Error ? `${cause.message}（已保留已生成内容）` : '生成中断，已保留已生成内容'
          }
        } else if (aborted) {
          // User cancelled before any tokens; keep the local user turn.
          if (this.conversationId === conversationId) {
            this.messages = [...this.stream.messages]
            this.error = ''
          }
        } else {
          this.stream.messages = this.stream.messages.filter((item) => item.id !== tempUserId)
          if (this.conversationId === conversationId) {
            this.messages = [...this.stream.messages]
            this.draft = content
            this.error = cause instanceof Error ? cause.message : '回答没有生成'
          }
        }
        this.stream = null
        if (aborted && this.libraryId) await this.loadConversations()
      }
    },

    async removeSelected() {
      if (this.selectedIds.length === 0 || this.deleting) return
      if (!this.confirmDelete) {
        this.confirmDelete = true
        return
      }
      this.deleting = true
      this.error = ''
      const ids = [...this.selectedIds]
      try {
        await api<{ deleted: number; ids: string[] }>('/api/conversations/batch-delete', {
          method: 'POST',
          body: JSON.stringify({ ids }),
        })
        const removedCurrent = ids.includes(this.conversationId)
        const removedStreaming = this.stream && ids.includes(this.stream.conversationId)
        this.selectedIds = []
        this.confirmDelete = false
        this.managing = false
        if (removedStreaming) {
          this.stream?.controller.abort()
          this.stream = null
        }
        await this.loadConversations()
        if (removedCurrent) this.clearView()
      } catch (cause) {
        this.error = cause instanceof Error ? cause.message : '删除失败'
        this.confirmDelete = false
      } finally {
        this.deleting = false
      }
    },

    setLibraryId(id: string) {
      if (id === this.libraryId) return
      this.libraryId = id
      // Do not tear down an in-flight generation when only the filter library changes.
      if (this.stream) {
        void this.loadConversations()
        return
      }
      this.clearView()
      void this.loadConversations()
    },
  },
})
