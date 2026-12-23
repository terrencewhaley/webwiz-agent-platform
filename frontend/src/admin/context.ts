import { createContext, useContext } from 'react'
import type { AdminApi } from './api'

export interface AdminContextValue {
  api: AdminApi
  signOut(): void
}

export const AdminContext = createContext<AdminContextValue | null>(null)

export function useAdmin(): AdminContextValue {
  const value = useContext(AdminContext)
  if (!value) throw new Error('useAdmin must be used inside <App>')
  return value
}
