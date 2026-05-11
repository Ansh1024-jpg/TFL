import { create } from 'zustand'

/**
 * Stores live score and status per application ID after officer overrides this session.
 * ReviewPage writes here after each successful override; DashboardPage reads from here.
 * On next full page load the API already returns correct values, so this store only
 * bridges within-session updates without a full refresh.
 */
const useOverrideStore = create((set) => ({
  /** @type {Record<number, number>} Maps application ID → latest computed score */
  scores: {},

  /** @type {Record<number, string>} Maps application ID → derived decision (Approved/Review/Rejected) */
  statuses: {},

  /** Push a freshly computed score for an application into the store. */
  setScore: (appId, score) =>
    set((state) => ({ scores: { ...state.scores, [appId]: score } })),

  /** Push a re-derived decision/status for an application into the store. */
  setStatus: (appId, status) =>
    set((state) => ({ statuses: { ...state.statuses, [appId]: status } })),
}))

export default useOverrideStore
