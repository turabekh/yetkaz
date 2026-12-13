import { defineStore } from 'pinia'
import { operationsApi, type Board, type BoardColumn, type BoardStatus, type OperationsApi } from '../api/operations'
import { clockOffsetMs, firstBusyStatus, liveCard, newConfirmedIds, storeDate } from '../domain/operations'
import { errorCodeOf } from '../i18n/errors'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'

export const useOperationsStore = defineStore('operations', {
  state: () => ({
    board: null as Board | null,
    state: 'idle' as LoadState,
    errorCode: null as string | null,
    refreshFailed: false,
    seq: 0,
    versionSeq: 0,
    freshIds: [] as string[],
    selected: 'confirmed' as BoardStatus,
    selectedByUser: false,
    offsetMs: 0,
    nowMs: 0,
    loadedDate: null as string | null
  }),
  getters: {
    columns(state): BoardColumn[] {
      const board = state.board
      if (board === null) return []
      return board.columns.map((column) => ({ ...column, cards: column.cards.map((card) => liveCard(card, state.nowMs, board.thresholds)) }))
    }
  },
  actions: {
    tick(client: OperationsApi = operationsApi()) {
      if (this.board === null) return
      this.nowMs = Date.now() + this.offsetMs
      if (this.loadedDate !== null && storeDate(this.nowMs) !== this.loadedDate) void this.load(client)
    },
    resetForSession() {
      const seq = this.seq + 1
      const versionSeq = this.versionSeq + 1
      this.$reset()
      this.seq = seq
      this.versionSeq = versionSeq
    },
    select(status: BoardStatus) {
      this.selectedByUser = true
      this.selected = status
    },
    async load(client: OperationsApi = operationsApi()) {
      const seq = this.seq + 1
      this.seq = seq
      if (this.state !== 'ready') this.state = 'loading'
      this.errorCode = null
      try {
        const board = await client.board()
        if (seq !== this.seq) return
        const previous = this.board ? this.board.columns.flatMap((column) => column.cards.map((card) => card.id)) : null
        this.freshIds = newConfirmedIds(previous, board.columns.flatMap((column) => column.cards))
        this.offsetMs = clockOffsetMs(board.generated_at, Date.now())
        this.nowMs = Date.now() + this.offsetMs
        this.loadedDate = storeDate(this.nowMs)
        this.board = board
        if (this.state !== 'ready' && !this.selectedByUser) this.selected = firstBusyStatus(board.columns, this.selected)
        this.state = 'ready'
        this.refreshFailed = false
      } catch (error) {
        if (seq !== this.seq) return
        this.errorCode = errorCodeOf(error)
        if (this.state === 'ready') this.refreshFailed = true
        else this.state = 'error'
      }
    },
    async checkVersion(client: OperationsApi = operationsApi()) {
      const seq = this.versionSeq + 1
      this.versionSeq = seq
      try {
        const { version } = await client.version()
        if (seq !== this.versionSeq) return
        if (this.board === null || version !== this.board.version) await this.load(client)
        else this.refreshFailed = false
      } catch {
        if (seq === this.versionSeq) this.refreshFailed = true
      }
    }
  }
})
