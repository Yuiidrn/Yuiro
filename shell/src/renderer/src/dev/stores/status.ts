import { defineStore } from 'pinia'
import { api } from '../api'
import type { StatusResponse } from '@shared'

export const useStatusStore = defineStore('devStatus', {
  state: () => ({
    status: null as StatusResponse | null,
    loading: false,
    requestId: 0,
    error: '',
  }),
  actions: {
    async refresh() {
      const id = ++this.requestId
      this.loading = true
      this.error = ''
      try {
        const status = await api.getStatus()
        if (id === this.requestId) this.status = status
      } catch (e) {
        if (id === this.requestId) this.error = e instanceof Error ? e.message : String(e)
      } finally {
        if (id === this.requestId) this.loading = false
      }
    },
  },
})
